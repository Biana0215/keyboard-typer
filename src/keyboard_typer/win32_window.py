"""Win32 窗口 / 进程查询与提权重启 —— 不含任何按键注入。

``SendInput`` 只允许出现在 :mod:`keyboard_typer.win32_input`。这里的函数要么
只读（窗口句柄、进程 ID、标题、完整性级别），要么只在用户明确确认后启动一个
新的提权进程（:func:`restart_as_admin`）。

在 Windows 上查询类函数不抛异常：句柄无效、进程已退出、拿不到令牌等情况一律
返回 ``0`` / 空串 / ``None``，由调用方决定怎么提示。非 Windows 平台调用会抛
``OSError``。
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
from collections.abc import Sequence
from ctypes import wintypes

from .constants import WINDOW_TITLE_MAX_CHARS

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_INTEGRITY_LEVEL = 25
SW_SHOWNORMAL = 1
#: ShellExecuteW 返回值大于 32 才算成功
_SHELL_EXECUTE_MIN_SUCCESS = 32

#: 重启时允许带入新进程的参数。GUI 目前没有启动参数，白名单为空——
#: 绝不能把任意命令行原样带进一个提权进程。
RESTART_ARG_WHITELIST: tuple[str, ...] = ()


# ------------------------------------------------------------------ 结构体
class _SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = (
        ("Sid", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD),
    )


class _TOKEN_MANDATORY_LABEL(ctypes.Structure):
    _fields_ = (("Label", _SID_AND_ATTRIBUTES),)


# ------------------------------------------------------------------ DLL 绑定
_user32: ctypes.WinDLL | None = None
_kernel32: ctypes.WinDLL | None = None
_advapi32: ctypes.WinDLL | None = None
_shell32: ctypes.WinDLL | None = None


def _load(name: str) -> ctypes.WinDLL:
    if sys.platform != "win32":
        raise OSError(f"{name} 仅在 Windows 上可用")
    return ctypes.WinDLL(name, use_last_error=True)


def _user32_lib() -> ctypes.WinDLL:
    """惰性加载并绑定 user32，避免在非 Windows 平台导入即报错。"""
    global _user32
    if _user32 is None:
        lib = _load("user32")
        lib.GetForegroundWindow.argtypes = ()
        lib.GetForegroundWindow.restype = wintypes.HWND
        lib.GetWindowThreadProcessId.argtypes = (
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        )
        lib.GetWindowThreadProcessId.restype = wintypes.DWORD
        lib.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        lib.GetWindowTextW.restype = ctypes.c_int
        _user32 = lib
    return _user32


def _kernel32_lib() -> ctypes.WinDLL:
    global _kernel32
    if _kernel32 is None:
        lib = _load("kernel32")
        lib.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        lib.OpenProcess.restype = wintypes.HANDLE
        lib.CloseHandle.argtypes = (wintypes.HANDLE,)
        lib.CloseHandle.restype = wintypes.BOOL
        _kernel32 = lib
    return _kernel32


def _advapi32_lib() -> ctypes.WinDLL:
    global _advapi32
    if _advapi32 is None:
        lib = _load("advapi32")
        lib.OpenProcessToken.argtypes = (
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        )
        lib.OpenProcessToken.restype = wintypes.BOOL
        lib.GetTokenInformation.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        )
        lib.GetTokenInformation.restype = wintypes.BOOL
        lib.GetSidSubAuthorityCount.argtypes = (ctypes.c_void_p,)
        lib.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
        lib.GetSidSubAuthority.argtypes = (ctypes.c_void_p, wintypes.DWORD)
        lib.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
        _advapi32 = lib
    return _advapi32


def _shell32_lib() -> ctypes.WinDLL:
    global _shell32
    if _shell32 is None:
        lib = _load("shell32")
        lib.ShellExecuteW.argtypes = (
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        )
        lib.ShellExecuteW.restype = wintypes.HINSTANCE
        _shell32 = lib
    return _shell32


# ------------------------------------------------------------------ 窗口查询
def foreground_window() -> int:
    """返回当前前台窗口句柄；没有前台窗口时返回 ``0``。"""
    return int(_user32_lib().GetForegroundWindow() or 0)


def window_process_id(hwnd: int) -> int:
    """返回窗口所属进程 ID；句柄无效或已销毁时返回 ``0``。"""
    if not hwnd:
        return 0
    pid = wintypes.DWORD()
    _user32_lib().GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value)


def window_title(hwnd: int, *, limit: int = WINDOW_TITLE_MAX_CHARS) -> str:
    """返回窗口标题栏文本；失败或没有标题时返回空串。

    只保证拿到顶层窗口的标题（``GetWindowTextW`` 读不到别的进程里控件的文本），
    对「提示用户焦点切到哪了」这个用途已经足够。
    """
    if not hwnd:
        return ""
    buffer = ctypes.create_unicode_buffer(limit)
    if _user32_lib().GetWindowTextW(wintypes.HWND(hwnd), buffer, limit) <= 0:
        return ""
    return buffer.value


# ------------------------------------------------------------------ 完整性级别
def integrity_level(pid: int) -> int | None:
    """返回进程的完整性级别 RID（中完整性 = ``0x2000``）；任一步失败返回 ``None``。

    路径：``OpenProcess`` → ``OpenProcessToken`` → ``GetTokenInformation`` →
    ``GetSidSubAuthority``。注意取的是**最后一个**子权威：索引 0 是强制级别本身
    （固定为 16），拿它比较会把所有进程判成同一级。
    """
    if pid <= 0:
        return None

    kernel32 = _kernel32_lib()
    advapi32 = _advapi32_lib()
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return None

    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return None
        try:
            size = wintypes.DWORD(0)
            advapi32.GetTokenInformation(token, TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(size))
            if not size.value:
                return None
            buffer = ctypes.create_string_buffer(size.value)
            if not advapi32.GetTokenInformation(
                token, TOKEN_INTEGRITY_LEVEL, buffer, size, ctypes.byref(size)
            ):
                return None

            label = ctypes.cast(buffer, ctypes.POINTER(_TOKEN_MANDATORY_LABEL)).contents
            sid = label.Label.Sid
            if not sid:
                return None
            count = advapi32.GetSidSubAuthorityCount(sid)
            if not count or count.contents.value == 0:
                return None
            rid = advapi32.GetSidSubAuthority(sid, count.contents.value - 1)
            if not rid:
                return None
            return int(rid.contents.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(process)


# ------------------------------------------------------------------ 提权重启
def restart_as_admin(argv: Sequence[str] = ()) -> bool:
    """以管理员身份重新启动本程序，只带白名单内的参数。

    返回 ``True`` 只表示提权请求已经成功发出；用户在 UAC 弹窗里点「否」会返回
    ``False``。不等待新进程，也不改变当前进程的权限。
    """
    if sys.platform != "win32":
        return False

    safe_args = [arg for arg in argv if arg in RESTART_ARG_WHITELIST]
    target = sys.executable
    if getattr(sys, "frozen", False):
        parameters = subprocess.list2cmdline(safe_args)
    else:
        parameters = subprocess.list2cmdline(["-m", "keyboard_typer", *safe_args])

    result = _shell32_lib().ShellExecuteW(None, "runas", target, parameters, None, SW_SHOWNORMAL)
    return int(result or 0) > _SHELL_EXECUTE_MIN_SUCCESS

"""Win32 ``SendInput`` 封装 —— 本项目唯一注入按键的模块。

两种注入模式：

``bypass_ime=True``（默认）
    用 ``KEYEVENTF_UNICODE`` 直接投递字符，绕过输入法，中英文混排都能原样输出。
``bypass_ime=False``
    先用 ``VkKeyScanW`` 把字符翻译成「虚拟键 + Shift 状态」，再发真实按键序列。
    少数只认真实按键的窗口（游戏、部分远程桌面）需要这种模式。

所有函数都不抛异常给调用方（除非参数非法），统一用返回值表示是否成功：
``SendInput`` 返回 0 通常意味着目标窗口权限更高（例如管理员窗口），
调用方据此统计失败数量并在界面上提示。
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Sequence
from ctypes import wintypes

from . import win32_window
from .backend import PartialInjectionError
from .constants import VK_MODIFIER_ORDER, VK_RETURN, VK_SHIFT

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

_SHIFT_STATE_MASK = 0x07  # VkKeyScanW 高字节低 3 位：1=Shift 2=Ctrl 4=Alt


# ------------------------------------------------------------------ 结构体
# 必须完整声明 INPUT 联合体的所有成员：即使只用键盘，结构体大小算错也会让
# SendInput 直接失败（这是早期版本最隐蔽的坑之一）。


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    )


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    )


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = (
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    )


class _INPUTUNION(ctypes.Union):
    _fields_ = (
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    )


class _INPUT(ctypes.Structure):
    _anonymous_ = ("_input",)
    _fields_ = (
        ("type", wintypes.DWORD),
        ("_input", _INPUTUNION),
    )


# ------------------------------------------------------------------ DLL 绑定
_user32: ctypes.WinDLL | None = None


def _user32_lib() -> ctypes.WinDLL:
    """惰性加载并绑定 user32，避免在非 Windows 平台导入即报错。"""
    global _user32
    if _user32 is None:
        if sys.platform != "win32":
            raise OSError("user32 仅在 Windows 上可用")
        lib = ctypes.WinDLL("user32", use_last_error=True)
        lib.SendInput.argtypes = (
            ctypes.c_uint,
            ctypes.POINTER(_INPUT),
            ctypes.c_int,
        )
        lib.SendInput.restype = ctypes.c_uint
        lib.VkKeyScanW.argtypes = (wintypes.WCHAR,)
        lib.VkKeyScanW.restype = ctypes.c_short
        lib.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        lib.GetAsyncKeyState.restype = ctypes.c_short
        _user32 = lib
    return _user32


def _key_event(vk: int, flags: int) -> _INPUT:
    event = _INPUT()
    event.type = INPUT_KEYBOARD
    event.ki.wVk = vk
    event.ki.dwFlags = flags
    return event


def _unicode_event(scan_code: int, flags: int) -> _INPUT:
    event = _INPUT()
    event.type = INPUT_KEYBOARD
    event.ki.wVk = 0
    event.ki.wScan = scan_code
    event.ki.dwFlags = KEYEVENTF_UNICODE | flags
    return event


def _send(events: list[_INPUT]) -> int:
    """一次性投递按键序列，返回实际插入的事件数。"""
    if not events:
        return 0
    buffer = (_INPUT * len(events))(*events)
    inserted = _user32_lib().SendInput(
        len(events),
        ctypes.cast(buffer, ctypes.POINTER(_INPUT)),
        ctypes.sizeof(_INPUT),
    )
    return int(inserted)


def _dispatch(events: list[_INPUT]) -> bool:
    """投递一批事件：一个都没进返回 ``False``，部分进则抛异常。

    部分成功时不能重试——前一半事件已经在系统输入队列里，重发会重复输入，
    还可能留下按住的修饰键。
    """
    inserted = _send(events)
    if inserted == 0:
        return False
    if inserted < len(events):
        raise PartialInjectionError(inserted, len(events))
    return True


def _ordered_modifiers(mods: Sequence[int]) -> list[int]:
    """把修饰键按 Ctrl → Alt → Shift → Win 排好，不认识的键保持传入顺序。

    固定顺序是为了让目标窗口看到的按键流与真人操作一致；松开时整体逆序，
    否则先松 Ctrl 会把 ``Ctrl+A`` 变成两次单独的按键。
    """
    given = list(mods)
    ordered = [vk for vk in VK_MODIFIER_ORDER if vk in given]
    ordered.extend(vk for vk in given if vk not in VK_MODIFIER_ORDER)
    return ordered


# ------------------------------------------------------------------ 后端实现
class Win32KeyboardBackend:
    """基于 ``SendInput`` 的 :class:`~keyboard_typer.backend.KeyboardBackend` 实现。"""

    name = "win32"

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        if len(char) != 1:
            raise ValueError(f"send_char 只接受单个字符，收到 {char!r}")
        if bypass_ime:
            return self._send_unicode(char)
        return self._send_physical(char)

    def send_enter(self) -> bool:
        return _dispatch([_key_event(VK_RETURN, 0), _key_event(VK_RETURN, KEYEVENTF_KEYUP)])

    def send_key(self, vk: int, mods: Sequence[int] = ()) -> bool:
        """按下并松开一个虚拟键（可带修饰键），整批一次投递。

        修饰键先按固定顺序按下，主键按下再松开，最后逆序松开修饰键——整组
        事件一次 ``SendInput``，目标窗口不会看到「修饰键已按、主键还没到」
        的中间态。
        """
        modifiers = _ordered_modifiers(mods)
        events = [_key_event(mod, 0) for mod in modifiers]
        events.append(_key_event(vk, 0))
        events.append(_key_event(vk, KEYEVENTF_KEYUP))
        events.extend(_key_event(mod, KEYEVENTF_KEYUP) for mod in reversed(modifiers))
        return _dispatch(events)

    def is_key_down(self, vk: int) -> bool:
        return bool(_user32_lib().GetAsyncKeyState(vk) & 0x8000)

    # -------------------------------------------------- WindowProbe（只读查询）
    def foreground_window(self) -> int:
        return win32_window.foreground_window()

    def window_process_id(self, hwnd: int) -> int:
        return win32_window.window_process_id(hwnd)

    def window_title(self, hwnd: int) -> str:
        return win32_window.window_title(hwnd)

    def integrity_level(self, pid: int) -> int | None:
        return win32_window.integrity_level(pid)

    # -------------------------------------------------------------- 内部实现
    def _send_unicode(self, char: str) -> bool:
        code = ord(char)
        units: list[int]
        if code > 0xFFFF:  # 辅助平面字符（emoji 等）需要拆成代理对
            code -= 0x10000
            units = [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]
        else:
            units = [code]
        events: list[_INPUT] = []
        for unit in units:
            events.append(_unicode_event(unit, 0))
            events.append(_unicode_event(unit, KEYEVENTF_KEYUP))
        return _dispatch(events)

    def _send_physical(self, char: str) -> bool:
        scan = _user32_lib().VkKeyScanW(char)
        if scan == -1:
            # 当前键盘布局打不出这个字符，退回 Unicode 注入
            return self._send_unicode(char)
        shift_state = (scan >> 8) & _SHIFT_STATE_MASK
        if shift_state & 0b110:
            # 需要 Ctrl / Alt 组合才能打出的字符，走 Unicode 更稳
            return self._send_unicode(char)
        vk = scan & 0xFF
        events: list[_INPUT] = []
        if shift_state & 0b001:
            events.append(_key_event(VK_SHIFT, 0))
        events.append(_key_event(vk, 0))
        events.append(_key_event(vk, KEYEVENTF_KEYUP))
        if shift_state & 0b001:
            events.append(_key_event(VK_SHIFT, KEYEVENTF_KEYUP))
        return _dispatch(events)

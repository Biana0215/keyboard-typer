"""键盘后端协议与工厂函数。

引擎只依赖这里的 :class:`KeyboardBackend` 协议，不直接触碰 ``ctypes``。
这样测试可以注入假后端，未来接入 macOS（CGEvent）或 Linux（uinput）时
也只需新增一个实现。
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class KeyboardBackend(Protocol):
    """向系统注入按键、并读取按键状态的抽象接口。"""

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        """输入单个字符，成功返回 ``True``。

        完全没投递返回 ``False``（可以重试）；只投递了一部分则抛
        :class:`PartialInjectionError`（不能重试）。
        """
        ...

    def send_enter(self) -> bool:
        """输入一次回车键，语义与 :meth:`send_char` 相同。"""
        ...

    def send_key(self, vk: int, mods: Sequence[int] = ()) -> bool:
        """按下并松开一个虚拟键，可附带同时按住的修饰键。

        ``mods`` 是修饰键的虚拟键码集合；按下顺序由实现固定（Ctrl → Alt →
        Shift → Win），松开时逆序，整批一次投递，避免目标窗口看到半个组合键。
        返回值语义与 :meth:`send_char` 相同：完全没投递返回 ``False``，
        只投递了一部分抛 :class:`PartialInjectionError`。
        """
        ...

    def is_key_down(self, vk: int) -> bool:
        """判断某个虚拟键当前是否处于按下状态（用于全局热键）。"""
        ...


class PartialInjectionError(RuntimeError):
    """一次击键只投递了一部分事件。

    继续重试会把前一半按键重复发一遍（甚至留下按住的修饰键），所以这种
    情况必须中止本轮录入，交给用户判断现场怎么收拾。
    """

    def __init__(self, inserted: int, total: int) -> None:
        self.inserted = inserted
        self.total = total
        super().__init__(f"部分按键已投递（{inserted}/{total}），已停止以避免重复")


@runtime_checkable
class WindowProbe(Protocol):
    """读取前台窗口信息的抽象接口，用于录入期间锁定目标窗口。

    只按进程 ID 判断「是不是同一个目标」：同一个程序换窗口（对话框、UWP
    重新挂载）不应被当成切窗，所以不比较窗口句柄。
    """

    def foreground_window(self) -> int:
        """返回当前前台窗口句柄；没有前台窗口时返回 ``0``。"""
        ...

    def window_process_id(self, hwnd: int) -> int:
        """返回窗口所属进程 ID；句柄无效时返回 ``0``。"""
        ...

    def window_title(self, hwnd: int) -> str:
        """返回窗口标题，用于向用户说明焦点切到了哪里。"""
        ...

    def integrity_level(self, pid: int) -> int | None:
        """返回进程的完整性级别 RID；拿不到时返回 ``None``。"""
        ...


class UnsupportedPlatformError(RuntimeError):
    """当前操作系统不支持键盘注入。"""


def create_backend() -> KeyboardBackend:
    """按当前平台创建后端；目前只实现 Windows。"""
    if sys.platform != "win32":
        raise UnsupportedPlatformError(
            "键盘录入模拟器依赖 Windows SendInput API，仅支持 Windows 10 / 11。"
        )
    from .win32_input import Win32KeyboardBackend

    return Win32KeyboardBackend()

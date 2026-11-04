"""键盘后端协议与工厂函数。

引擎只依赖这里的 :class:`KeyboardBackend` 协议，不直接触碰 ``ctypes``。
这样测试可以注入假后端，未来接入 macOS（CGEvent）或 Linux（uinput）时
也只需新增一个实现。
"""

from __future__ import annotations

import sys
from typing import Protocol, runtime_checkable


@runtime_checkable
class KeyboardBackend(Protocol):
    """向系统注入按键、并读取按键状态的抽象接口。"""

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        """输入单个字符，成功返回 ``True``。"""
        ...

    def send_enter(self) -> bool:
        """输入一次回车键，成功返回 ``True``。"""
        ...

    def is_key_down(self, vk: int) -> bool:
        """判断某个虚拟键当前是否处于按下状态（用于全局热键）。"""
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

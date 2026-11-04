"""测试辅助工具：假后端、假窗口探针与轮询等待。"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable, Mapping, Sequence
from typing import Callable

from keyboard_typer.backend import PartialInjectionError
from keyboard_typer.constants import VK_RETURN


class FakeBackend:
    """记录所有击键的假后端。

    ``fail_chars``     始终投递失败的字符
    ``fail_attempts``  字符 → 前 N 次投递失败（用于重试测试）
    ``partial_chars``  投递这些字符时抛 ``PartialInjectionError``（模拟部分成功）

    ``chars`` 只记字符，``keys`` 记 ``(vk, mods)``，``enters`` 是为了兼容既有断言
    单独留的回车计数——``send_key(VK_RETURN)`` 与 ``send_enter()`` 都算一次回车。
    """

    def __init__(
        self,
        fail_chars: Iterable[str] | None = None,
        *,
        fail_attempts: Mapping[str, int] | None = None,
        partial_chars: Iterable[str] | None = None,
    ) -> None:
        self.chars: list[str] = []
        self.keys: list[tuple[int, tuple[int, ...]]] = []
        self.enters = 0
        self.fail_chars = set(fail_chars or ())
        self.fail_attempts = dict(fail_attempts or {})
        self.partial_chars = set(partial_chars or ())
        self.attempts: dict[str, int] = {}

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        self.attempts[char] = self.attempts.get(char, 0) + 1
        if char in self.partial_chars:
            raise PartialInjectionError(1, 2)
        if char in self.fail_chars:
            return False
        if self.attempts[char] <= self.fail_attempts.get(char, 0):
            return False
        self.chars.append(char)
        return True

    def send_enter(self) -> bool:
        self.enters += 1
        return True

    def send_key(self, vk: int, mods: Sequence[int] = ()) -> bool:
        self.keys.append((vk, tuple(mods)))
        if vk == VK_RETURN and not mods:
            # 纯回车与 send_enter 同义：委托过去，既有的「回车失败/抛异常」测试
            # 不必因为引擎改用 send_key 而重写
            return self.send_enter()
        return True

    def is_key_down(self, vk: int) -> bool:
        return False

    @property
    def text(self) -> str:
        return "".join(self.chars)


class FakeProbe:
    """可控的前台窗口探针：登记 ``hwnd → (pid, title)``，可随时切换前台窗口。"""

    def __init__(
        self,
        hwnd: int = 0x1001,
        pid: int = 4242,
        title: str = "目标窗口",
        *,
        integrity: int | None = 0x2000,
        self_integrity: int | None = 0x2000,
    ) -> None:
        self._windows: dict[int, tuple[int, str]] = {}
        self.home = self.add(hwnd, pid, title)
        self.foreground = self.home
        self.integrity = integrity
        self.self_integrity = self_integrity

    def add(self, hwnd: int, pid: int, title: str) -> int:
        """登记一个窗口；同一个 pid 可以登记多个 hwnd，用来模拟对话框。"""
        self._windows[hwnd] = (pid, title)
        return hwnd

    def foreground_window(self) -> int:
        return self.foreground

    def window_process_id(self, hwnd: int) -> int:
        entry = self._windows.get(hwnd)
        return entry[0] if entry else 0

    def window_title(self, hwnd: int) -> str:
        entry = self._windows.get(hwnd)
        return entry[1] if entry else ""

    def integrity_level(self, pid: int) -> int | None:
        return self.self_integrity if pid == os.getpid() else self.integrity

    # ---------------------------------------------------------------- 测试动作
    def switch_to(self, hwnd: int) -> None:
        self.foreground = hwnd

    def switch_away(self, hwnd: int = 0x2002, pid: int = 999, title: str = "聊天窗口") -> int:
        self.foreground = self.add(hwnd, pid, title)
        return self.foreground

    def switch_back(self) -> None:
        self.foreground = self.home


def wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
    """轮询等待条件成立，避免依赖固定 sleep 造成偶发失败。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False

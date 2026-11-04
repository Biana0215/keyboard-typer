"""测试辅助工具：假后端与轮询等待。"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Callable


class FakeBackend:
    """记录所有击键的假后端，可指定哪些字符注入失败。"""

    def __init__(self, fail_chars: Iterable[str] | None = None) -> None:
        self.chars: list[str] = []
        self.enters = 0
        self.fail_chars = set(fail_chars or ())

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        if char in self.fail_chars:
            return False
        self.chars.append(char)
        return True

    def send_enter(self) -> bool:
        self.enters += 1
        return True

    def is_key_down(self, vk: int) -> bool:
        return False

    @property
    def text(self) -> str:
        return "".join(self.chars)


def wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
    """轮询等待条件成立，避免依赖固定 sleep 造成偶发失败。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False

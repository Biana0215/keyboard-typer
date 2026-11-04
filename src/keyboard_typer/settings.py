"""把界面上的输入框字符串解析成强类型的 :class:`TypingJob`。

tkinter 的输入框可能给出空串、``"abc"``、负数等任意内容，解析必须容错：
非法输入一律退回默认值，而不是弹异常。
"""

from __future__ import annotations

from dataclasses import dataclass

from .constants import (
    CHAR_DELAY_RANGE_MS,
    COUNTDOWN_RANGE,
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    ENTER_DELAY_RANGE_MS,
    REPEAT_RANGE,
)
from .engine import TypingJob


def parse_int(value: object, default: int, bounds: tuple[int, int]) -> int:
    """宽松解析整数并夹到 ``bounds`` 区间内。"""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    low, high = bounds
    return max(low, min(high, number))


@dataclass(frozen=True)
class TypingSettings:
    """界面上可调的全部参数。"""

    char_delay_ms: int = DEFAULT_CHAR_DELAY_MS
    enter_delay_ms: int = DEFAULT_ENTER_DELAY_MS
    repeat: int = DEFAULT_REPEAT
    bypass_ime: bool = True
    countdown: int = DEFAULT_COUNTDOWN_SECONDS

    @classmethod
    def from_strings(
        cls,
        char_delay: object,
        enter_delay: object,
        repeat: object,
        *,
        bypass_ime: bool = True,
        countdown: object = DEFAULT_COUNTDOWN_SECONDS,
    ) -> TypingSettings:
        return cls(
            char_delay_ms=parse_int(char_delay, DEFAULT_CHAR_DELAY_MS, CHAR_DELAY_RANGE_MS),
            enter_delay_ms=parse_int(enter_delay, DEFAULT_ENTER_DELAY_MS, ENTER_DELAY_RANGE_MS),
            repeat=parse_int(repeat, DEFAULT_REPEAT, REPEAT_RANGE),
            bypass_ime=bool(bypass_ime),
            countdown=parse_int(countdown, DEFAULT_COUNTDOWN_SECONDS, COUNTDOWN_RANGE),
        )

    def to_job(self, text: str, *, lock_target: bool = True) -> TypingJob:
        return TypingJob(
            text=text,
            char_delay=self.char_delay_ms / 1000.0,
            enter_delay=self.enter_delay_ms / 1000.0,
            repeat=self.repeat,
            countdown=self.countdown,
            bypass_ime=self.bypass_ime,
            lock_target=lock_target,
        )


@dataclass(frozen=True)
class ResumePoint:
    """一次录入的断点快照：正文 + 参数 + 位置。

    只存在于内存里，不落盘、不进日志；进程退出即消失。
    """

    text: str
    settings: TypingSettings
    offset: int
    total: int

    @property
    def can_resume(self) -> bool:
        """``0 < offset < total`` 才值得提供续录；等于 total 说明已经录完。"""
        return 0 < self.offset < self.total

    def matches(self, text: str, settings: TypingSettings) -> bool:
        """正文与参数都没变，才能按这个断点续录。"""
        return text == self.text and settings == self.settings

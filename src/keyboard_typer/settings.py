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
    LINE_WAIT_RANGE_MS,
    REPEAT_RANGE,
)
from .model import LINE_ACTION_NONE, TypingJob

#: 整段模式：把正文当成一段连续内容
MODE_BLOCK = "block"
#: 逐行模式：每行一段内容，可追加行尾动作与行间等待
MODE_LINE = "line"


def parse_int(value: object, default: int, bounds: tuple[int, int]) -> int:
    """宽松解析整数并夹到 ``bounds`` 区间内。"""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    low, high = bounds
    return max(low, min(high, number))


@dataclass(frozen=True)
class LineSettings:
    """逐行模式的参数。"""

    #: 行尾动作：``none`` 或 keymap 认得的键名（``enter`` / ``tab`` / ``F5`` / ``回车``）
    per_line_action: str = LINE_ACTION_NONE
    #: 行与行之间的等待（毫秒）
    wait_ms: int = 0
    #: 最后一行是否也执行行尾动作
    act_on_last: bool = False
    skip_blank: bool = True
    skip_comment: bool = True

    @classmethod
    def from_strings(
        cls,
        action: object,
        wait: object = 0,
        *,
        act_on_last: bool = False,
        skip_blank: bool = True,
        skip_comment: bool = True,
    ) -> LineSettings:
        return cls(
            per_line_action=str(action).strip() or LINE_ACTION_NONE,
            wait_ms=parse_int(wait, 0, LINE_WAIT_RANGE_MS),
            act_on_last=bool(act_on_last),
            skip_blank=bool(skip_blank),
            skip_comment=bool(skip_comment),
        )


@dataclass(frozen=True)
class TypingSettings:
    """界面上可调的全部参数。"""

    char_delay_ms: int = DEFAULT_CHAR_DELAY_MS
    enter_delay_ms: int = DEFAULT_ENTER_DELAY_MS
    repeat: int = DEFAULT_REPEAT
    bypass_ime: bool = True
    countdown: int = DEFAULT_COUNTDOWN_SECONDS
    #: 是否把正文里的 ``{TAB}`` / ``{WAIT 500}`` 解析成按键动作（默认关闭）
    parse_keys: bool = False
    #: 整段（``block``）或逐行（``line``）
    mode: str = MODE_BLOCK
    #: 逐行模式的参数；整段模式下不参与执行，但参与断点匹配
    line: LineSettings = LineSettings()

    @classmethod
    def from_strings(
        cls,
        char_delay: object,
        enter_delay: object,
        repeat: object,
        *,
        bypass_ime: bool = True,
        countdown: object = DEFAULT_COUNTDOWN_SECONDS,
        parse_keys: bool = False,
        mode: str = MODE_BLOCK,
        line: LineSettings | None = None,
    ) -> TypingSettings:
        return cls(
            char_delay_ms=parse_int(char_delay, DEFAULT_CHAR_DELAY_MS, CHAR_DELAY_RANGE_MS),
            enter_delay_ms=parse_int(enter_delay, DEFAULT_ENTER_DELAY_MS, ENTER_DELAY_RANGE_MS),
            repeat=parse_int(repeat, DEFAULT_REPEAT, REPEAT_RANGE),
            bypass_ime=bool(bypass_ime),
            countdown=parse_int(countdown, DEFAULT_COUNTDOWN_SECONDS, COUNTDOWN_RANGE),
            parse_keys=bool(parse_keys),
            mode=mode if mode in (MODE_BLOCK, MODE_LINE) else MODE_BLOCK,
            line=line or LineSettings(),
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

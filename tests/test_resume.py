"""断点续录的行为测试：游标、offset 校验、只补发后缀，以及界面判定用的纯函数。"""

from __future__ import annotations

import pytest

from keyboard_typer.constants import DEFAULT_CHAR_DELAY_MS
from keyboard_typer.engine import EngineCallbacks, TypingEngine, TypingJob, TypingState
from keyboard_typer.settings import MODE_LINE, LineSettings, ResumePoint, TypingSettings
from tests.support import FakeBackend, wait_until


class StopAfterBackend(FakeBackend):
    """在第 N 个字符送出后立即请求停止，用来确定性地制造断点。

    比靠 ``char_delay`` 抢时间可靠：Windows 上 ``time.sleep`` 的最小粒度约 15 ms。
    """

    def __init__(self, after: int) -> None:
        super().__init__()
        self.after = after
        self.engine: TypingEngine | None = None

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        ok = super().send_char(char, bypass_ime=bypass_ime)
        if len(self.chars) == self.after and self.engine is not None:
            self.engine.stop()
        return ok


def make_job(text: str, **overrides: object) -> TypingJob:
    params = {
        "text": text,
        "char_delay": 0.0,
        "enter_delay": 0.0,
        "repeat": 1,
        "countdown": 0,
        "bypass_ime": True,
        "lock_target": True,
    }
    params.update(overrides)
    return TypingJob(**params)  # type: ignore[arg-type]


# ------------------------------------------------------------------ 引擎行为
def test_stop_then_resume_sends_only_suffix() -> None:
    job = make_job("x" * 100)
    backend = StopAfterBackend(after=5)
    engine = TypingEngine(backend)
    backend.engine = engine

    assert engine.start(job) is True
    assert wait_until(lambda: engine.state is TypingState.STOPPED)
    assert engine.sent_count == 5
    assert engine.resume_offset == 5

    resume_backend = FakeBackend()
    resumed = TypingEngine(resume_backend)
    assert resumed.start(job, offset=engine.resume_offset) is True
    assert wait_until(lambda: resumed.state is TypingState.FINISHED)

    assert resume_backend.text == "x" * 95  # 只补发后缀，不重放前 5 个
    assert resumed.sent_count == 95
    assert resumed.resume_offset == 100  # 完成后游标停在总数上


def test_resume_from_separator_does_not_repeat_previous_round() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    # "ab" × 3 = a b ⏎ a b ⏎ a b，共 8 个击键；offset=2 正好落在第一轮后的分隔回车上
    assert engine.start(make_job("ab", repeat=3), offset=2) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.text == "abab"
    assert backend.enters == 2
    assert engine.sent_count == 6


@pytest.mark.parametrize("offset", [-1, 3, 4, 100])
def test_start_rejects_invalid_offset(offset: int) -> None:
    engine = TypingEngine(FakeBackend())

    assert engine.start(make_job("abc"), offset=offset) is False
    assert engine.is_active is False
    assert engine.state is TypingState.IDLE


def test_progress_uses_absolute_index_when_resuming() -> None:
    progress: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_progress=lambda i, t: progress.append((i, t)))
    )

    engine.start(make_job("ab", repeat=3), offset=2)
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert progress[0] == (3, 8)
    assert progress[-1] == (8, 8)
    assert [index for index, _ in progress] == [3, 4, 5, 6, 7, 8]


def test_resume_offset_equals_total_after_finish() -> None:
    engine = TypingEngine(FakeBackend())

    engine.start(make_job("abc"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert engine.resume_offset == 3


def test_resume_offset_is_zero_after_countdown_stop() -> None:
    engine = TypingEngine(FakeBackend())

    engine.start(make_job("abc", countdown=3))
    engine.stop()
    assert wait_until(lambda: engine.state is TypingState.STOPPED)

    assert engine.resume_offset == 0  # 一个字符都没发，没有断点可续


# -------------------------------------------------------------- 界面判定函数
def test_resume_point_can_resume_boundaries() -> None:
    settings = TypingSettings()

    assert ResumePoint("x", settings, 0, 10).can_resume is False
    assert ResumePoint("x", settings, 1, 10).can_resume is True
    assert ResumePoint("x", settings, 9, 10).can_resume is True
    assert ResumePoint("x", settings, 10, 10).can_resume is False


def test_resume_point_matches_only_same_text_and_settings() -> None:
    settings = TypingSettings()
    point = ResumePoint("hello", settings, 3, 5)

    assert point.matches("hello", settings) is True
    assert point.matches("hello!", settings) is False
    assert point.matches("hello", TypingSettings(repeat=2)) is False
    assert point.matches("hello", TypingSettings(bypass_ime=False)) is False
    assert point.matches("hello", TypingSettings(char_delay_ms=DEFAULT_CHAR_DELAY_MS + 10)) is False


def test_resume_point_is_invalidated_by_parse_switch() -> None:
    """解析开关一变，击键序列可能完全不同，断点不能复用。"""
    point = ResumePoint("hello", TypingSettings(), 3, 5)

    assert point.matches("hello", TypingSettings(parse_keys=True)) is False


def test_resume_point_is_invalidated_by_line_settings() -> None:
    """模式或行尾动作一变，动作下标就对不上了。"""
    point = ResumePoint("hello", TypingSettings(), 3, 5)

    assert point.matches("hello", TypingSettings(mode=MODE_LINE)) is False
    assert point.matches("hello", TypingSettings(line=LineSettings(wait_ms=10))) is False
    assert point.matches("hello", TypingSettings(line=LineSettings(act_on_last=True))) is False

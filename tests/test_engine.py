"""录入引擎的行为测试：用假后端在任意平台验证线程调度逻辑。"""

from __future__ import annotations

import time

import pytest

from keyboard_typer.backend import KeyboardBackend
from keyboard_typer.constants import MAX_INPUT_CHARS, MAX_STROKES
from keyboard_typer.engine import (
    EngineCallbacks,
    TypingEngine,
    TypingJob,
    TypingState,
    count_strokes,
)
from tests.support import FakeBackend, wait_until


def make_job(text: str, **overrides: object) -> TypingJob:
    params = {
        "text": text,
        "char_delay": 0.0,
        "enter_delay": 0.0,
        "repeat": 1,
        "countdown": 0,
        "bypass_ime": True,
    }
    params.update(overrides)
    return TypingJob(**params)  # type: ignore[arg-type]


def test_fake_backend_satisfies_protocol() -> None:
    assert isinstance(FakeBackend(), KeyboardBackend)


def test_engine_types_plain_text() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    assert engine.start(make_job("abc")) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == "abc"
    assert backend.enters == 0
    assert engine.sent_count == 3


def test_engine_converts_newline_to_enter() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job("a\nb"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == "ab"
    assert backend.enters == 1


def test_engine_repeats_with_enter_separator() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job("ab", repeat=2))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == "abab"
    assert backend.enters == 1


def test_engine_rejects_empty_text() -> None:
    engine = TypingEngine(FakeBackend())
    assert engine.start(make_job("")) is False
    assert engine.state is TypingState.IDLE


def test_engine_rejects_second_start_while_running() -> None:
    engine = TypingEngine(FakeBackend())
    engine.start(make_job("x" * 500, char_delay=0.01))
    assert engine.start(make_job("y")) is False
    engine.stop()
    assert wait_until(lambda: engine.state is TypingState.STOPPED)


def test_engine_stop_interrupts_midway() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job("x" * 2000, char_delay=0.002))
    assert wait_until(lambda: engine.sent_count >= 3)
    engine.stop()

    assert wait_until(lambda: engine.state is TypingState.STOPPED)
    assert engine.sent_count < 2000
    assert len(backend.chars) == engine.sent_count


def test_engine_pause_freezes_progress_and_resume_continues() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job("x" * 600, char_delay=0.004))
    assert wait_until(lambda: engine.sent_count >= 5)
    engine.pause()
    assert engine.state is TypingState.PAUSED

    frozen = engine.sent_count
    wait_until(lambda: False, timeout=0.15)  # 静置观察是否仍在输入
    assert engine.sent_count - frozen <= 1

    engine.resume()
    assert engine.state is TypingState.TYPING
    assert wait_until(lambda: engine.state is TypingState.FINISHED, timeout=10)
    assert engine.sent_count == 600


def test_engine_toggle_pause_round_trip() -> None:
    engine = TypingEngine(FakeBackend())
    engine.start(make_job("x" * 600, char_delay=0.004))
    assert wait_until(lambda: engine.state is TypingState.TYPING)

    engine.toggle_pause()
    assert engine.state is TypingState.PAUSED
    engine.toggle_pause()
    assert engine.state is TypingState.TYPING

    engine.stop()
    assert wait_until(lambda: engine.state is TypingState.STOPPED)


def test_engine_counts_failed_injections() -> None:
    backend = FakeBackend(fail_chars={"!"})
    engine = TypingEngine(backend)

    engine.start(make_job("!a!"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert engine.sent_count == 1
    assert engine.failed_count == 2


def test_engine_progress_reaches_total() -> None:
    progress: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_progress=lambda i, t: progress.append((i, t)))
    )

    engine.start(make_job("abcd"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert progress[0] == (1, 4)
    assert progress[-1] == (4, 4)
    assert [i for i, _ in progress] == sorted(i for i, _ in progress)


def test_engine_emits_countdown_then_types() -> None:
    states: list[TypingState] = []
    counts: list[int] = []
    engine = TypingEngine(
        FakeBackend(),
        EngineCallbacks(on_state=states.append, on_countdown=counts.append),
    )

    engine.start(make_job("a", countdown=1))
    assert wait_until(lambda: TypingState.COUNTDOWN in states)
    assert wait_until(lambda: engine.state is TypingState.FINISHED, timeout=5)
    assert counts[0] == 1
    assert counts[-1] == 0
    assert states.index(TypingState.COUNTDOWN) < states.index(TypingState.TYPING)


def test_engine_reports_backend_errors() -> None:
    errors: list[str] = []

    class BrokenBackend(FakeBackend):
        def send_enter(self) -> bool:
            raise RuntimeError("boom")

    engine = TypingEngine(BrokenBackend(), EngineCallbacks(on_error=errors.append))

    engine.start(make_job("a\nb"))
    assert wait_until(lambda: engine.state is TypingState.FAILED)
    assert errors and "boom" in errors[0]


def test_engine_survives_callback_exceptions() -> None:
    def explode(*_args: object) -> None:
        raise ValueError("callback bug")

    engine = TypingEngine(FakeBackend(), EngineCallbacks(on_progress=explode))

    engine.start(make_job("ab"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)


@pytest.mark.parametrize("text", ["hello", "中文混排 English", "\t tab", "emoji 😀"])
def test_engine_handles_various_content(text: str) -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job(text))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == text


def test_engine_can_run_again_after_finish() -> None:
    backend = FakeBackend()
    engine = TypingEngine(backend)

    engine.start(make_job("a"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert engine.start(make_job("b")) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == "ab"


def test_progress_total_matches_count_strokes() -> None:
    progress: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_progress=lambda i, t: progress.append((i, t)))
    )

    engine.start(make_job("a\nb", repeat=3))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    total = count_strokes("a\nb", 3)
    assert total == 11  # a b ⏎ ×3，中间再补两个分隔回车
    assert progress[0] == (1, total)
    assert progress[-1] == (total, total)


def test_start_rejects_text_over_input_limit() -> None:
    engine = TypingEngine(FakeBackend())

    assert engine.start(make_job("x" * (MAX_INPUT_CHARS + 1))) is False
    assert engine.state is TypingState.IDLE
    assert engine.is_active is False


def test_start_rejects_strokes_over_limit_without_confirmation() -> None:
    engine = TypingEngine(FakeBackend())

    # 10 字 × 200001 次，用公式构造超限任务，不实际展开列表
    assert engine.start(make_job("x" * 10, repeat=MAX_STROKES // 10 + 1)) is False
    assert engine.state is TypingState.IDLE
    assert engine.is_active is False


def test_start_allows_oversize_job_after_confirmation() -> None:
    engine = TypingEngine(FakeBackend())
    job = make_job("x" * 10, repeat=MAX_STROKES // 10 + 1)

    assert engine.start(job, confirmed=True) is True
    engine.stop()
    assert wait_until(lambda: engine.state is TypingState.STOPPED)


def test_wait_returns_true_before_any_start() -> None:
    assert TypingEngine(FakeBackend()).wait(0.5) is True


def test_wait_returns_after_stop() -> None:
    engine = TypingEngine(FakeBackend())
    engine.start(make_job("x" * 2000, char_delay=0.01))

    engine.stop()
    started = time.monotonic()
    assert engine.wait(0.5) is True
    assert time.monotonic() - started < 0.5


def test_wait_times_out_while_still_running() -> None:
    engine = TypingEngine(FakeBackend())
    engine.start(make_job("x" * 2000, char_delay=0.05))

    assert engine.wait(0.01) is False

    engine.stop()
    assert engine.wait(1.0) is True

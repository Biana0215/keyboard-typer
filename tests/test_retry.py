"""失败重试与部分投递的测试：只重试「完全没投递」，部分投递必须中止。"""

from __future__ import annotations

import sys

import pytest

from keyboard_typer.backend import PartialInjectionError
from keyboard_typer.constants import DEFAULT_RETRIES, DEFAULT_RETRY_DELAY_MS
from keyboard_typer.engine import EngineCallbacks, TypingEngine, TypingJob, TypingState
from tests.support import FakeBackend, wait_until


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


def test_retries_then_succeeds() -> None:
    backend = FakeBackend(fail_attempts={"a": 2})
    engine = TypingEngine(backend, sleep=lambda _s: None)

    engine.start(make_job("a"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.attempts["a"] == DEFAULT_RETRIES + 1  # 首次 + 两次重试
    assert backend.text == "a"  # 最终只成功投递一次
    assert engine.sent_count == 1
    assert engine.failed_count == 0


def test_retries_exhausted_then_continues() -> None:
    backend = FakeBackend(fail_attempts={"a": 99})
    engine = TypingEngine(backend, sleep=lambda _s: None)

    engine.start(make_job("ab"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.attempts["a"] == DEFAULT_RETRIES + 1
    assert backend.text == "b"  # a 彻底失败，后面的字符照常发送
    assert engine.sent_count == 1
    assert engine.failed_count == 1


def test_retries_can_be_disabled() -> None:
    backend = FakeBackend(fail_attempts={"a": 1})
    engine = TypingEngine(backend, sleep=lambda _s: None, retries=0)

    engine.start(make_job("a"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.attempts["a"] == 1
    assert engine.failed_count == 1


def test_retry_waits_between_attempts_with_injected_sleep() -> None:
    delays: list[float] = []
    backend = FakeBackend(fail_attempts={"a": 2})
    engine = TypingEngine(backend, sleep=delays.append)

    engine.start(make_job("a"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert len(delays) == 2  # 两次失败各等一次，成功后不再等
    assert all(delay == pytest.approx(DEFAULT_RETRY_DELAY_MS / 1000) for delay in delays)


def test_partial_injection_fails_without_retry() -> None:
    backend = FakeBackend(partial_chars={"b"})
    errors: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_error=errors.append), sleep=lambda _s: None)

    engine.start(make_job("ab c"))
    assert wait_until(lambda: engine.state is TypingState.FAILED)

    assert backend.text == "a"  # 'b' 没有第二次尝试，后面的字符也没发
    assert backend.attempts["b"] == 1
    assert engine.sent_count == 1
    assert errors and "部分按键已投递" in errors[0]
    assert "1/2" in errors[0]


# ---------------------------------------------- SendInput 返回值到 bool 的映射
@pytest.mark.skipif(sys.platform != "win32", reason="win32_input 只在 Windows 上可导入")
@pytest.mark.parametrize(("inserted", "expected"), [(0, False), (2, True)])
def test_dispatch_maps_insert_count_to_bool(
    monkeypatch: pytest.MonkeyPatch, inserted: int, expected: bool
) -> None:
    import keyboard_typer.win32_input as win32_input

    events = [win32_input._INPUT(), win32_input._INPUT()]
    monkeypatch.setattr(win32_input, "_send", lambda _events: inserted)

    assert win32_input._dispatch(events) is expected


@pytest.mark.skipif(sys.platform != "win32", reason="win32_input 只在 Windows 上可导入")
def test_dispatch_raises_on_partial_insert(monkeypatch: pytest.MonkeyPatch) -> None:
    import keyboard_typer.win32_input as win32_input

    events = [win32_input._INPUT(), win32_input._INPUT()]
    monkeypatch.setattr(win32_input, "_send", lambda _events: 1)

    with pytest.raises(PartialInjectionError) as excinfo:
        win32_input._dispatch(events)

    assert excinfo.value.inserted == 1
    assert excinfo.value.total == 2
    assert "1/2" in str(excinfo.value)

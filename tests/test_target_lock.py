"""目标窗口锁定的行为测试：全部用 FakeProbe，不碰真实窗口、不注入按键。"""

from __future__ import annotations

import os
import sys

import pytest

from keyboard_typer.backend import WindowProbe
from keyboard_typer.constants import TARGET_INTEGRITY_MESSAGE, TARGET_IS_SELF_MESSAGE
from keyboard_typer.engine import (
    EngineCallbacks,
    TypingEngine,
    TypingJob,
    TypingState,
    compare_integrity,
)
from tests.support import FakeBackend, FakeProbe, wait_until


class SwitchingBackend(FakeBackend):
    """在第 N 个字符送出后切换前台窗口，用来确定性地制造「中途切窗」。

    用假后端触发切窗，而不是靠 ``char_delay`` 抢时间：Windows 上
    ``time.sleep`` 的最小粒度约 15 ms，靠延时会让测试既慢又不稳。
    """

    def __init__(self, probe: FakeProbe, after: int, target: int | None = None) -> None:
        super().__init__()
        self.probe = probe
        self.after = after
        self.target = target

    def send_char(self, char: str, *, bypass_ime: bool = True) -> bool:
        ok = super().send_char(char, bypass_ime=bypass_ime)
        if len(self.chars) == self.after:
            if self.target is None:
                self.probe.switch_away()
            else:
                self.probe.switch_to(self.target)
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


def test_same_process_other_window_does_not_pause() -> None:
    """同一个程序换窗口（对话框、UWP 重挂载）句柄会变，但 pid 没变，不应暂停。"""
    probe = FakeProbe(title="主窗口")
    dialog = probe.add(0x1002, probe.window_process_id(probe.home), "同一程序的对话框")
    backend = SwitchingBackend(probe, after=3, target=dialog)
    lost: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_target_lost=lost.append), probe=probe)

    assert engine.start(make_job("x" * 300)) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED, timeout=10)
    assert lost == []
    assert engine.sent_count == 300


def test_switching_to_other_process_pauses_and_notifies_once() -> None:
    probe = FakeProbe()
    backend = SwitchingBackend(probe, after=3)
    lost: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_target_lost=lost.append), probe=probe)

    engine.start(make_job("x" * 800))
    assert wait_until(lambda: engine.state is TypingState.PAUSED)
    assert engine.sent_count == 3
    assert lost == ["聊天窗口"]

    wait_until(lambda: False, timeout=0.15)  # 静置观察是否仍在输入
    assert engine.sent_count == 3
    assert lost == ["聊天窗口"]  # 不会每个字符都提示一次


def test_resume_after_switching_back_finishes() -> None:
    probe = FakeProbe()
    backend = SwitchingBackend(probe, after=3)
    engine = TypingEngine(backend, probe=probe)

    engine.start(make_job("x" * 200))
    assert wait_until(lambda: engine.state is TypingState.PAUSED)

    probe.switch_back()
    engine.resume()

    assert wait_until(lambda: engine.state is TypingState.FINISHED, timeout=10)
    assert backend.text == "x" * 200


def test_resume_while_still_away_keeps_paused_and_notifies_again() -> None:
    probe = FakeProbe()
    backend = SwitchingBackend(probe, after=3)
    lost: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_target_lost=lost.append), probe=probe)

    engine.start(make_job("x" * 800))
    assert wait_until(lambda: engine.state is TypingState.PAUSED)

    engine.resume()

    assert engine.state is TypingState.PAUSED
    assert engine.sent_count == 3
    assert lost == ["聊天窗口", "聊天窗口"]


def test_lock_disabled_ignores_focus_changes() -> None:
    probe = FakeProbe()
    backend = SwitchingBackend(probe, after=3)
    lost: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_target_lost=lost.append), probe=probe)

    engine.start(make_job("x" * 200, lock_target=False))

    assert wait_until(lambda: engine.state is TypingState.FINISHED, timeout=10)
    assert lost == []
    assert engine.sent_count == 200


def test_target_is_self_fails_without_typing() -> None:
    probe = FakeProbe(pid=os.getpid(), title="本程序")
    backend = FakeBackend()
    errors: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_error=errors.append), probe=probe)

    assert engine.start(make_job("abc")) is True
    assert wait_until(lambda: engine.state is TypingState.FAILED)
    assert errors == [TARGET_IS_SELF_MESSAGE]
    assert backend.chars == []
    assert backend.enters == 0
    assert engine.sent_count == 0


def test_engine_without_probe_keeps_old_behavior() -> None:
    backend = FakeBackend()
    lost: list[str] = []
    engine = TypingEngine(backend, EngineCallbacks(on_target_lost=lost.append))

    engine.start(make_job("x" * 100))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)
    assert backend.text == "x" * 100
    assert lost == []


def test_fake_probe_satisfies_window_probe_protocol() -> None:
    assert isinstance(FakeProbe(), WindowProbe)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 后端只在 Windows 上可用")
def test_win32_backend_satisfies_both_protocols() -> None:
    from keyboard_typer.backend import KeyboardBackend
    from keyboard_typer.win32_input import Win32KeyboardBackend

    backend = Win32KeyboardBackend()
    assert isinstance(backend, KeyboardBackend)
    assert isinstance(backend, WindowProbe)


# ---------------------------------------------------------------- 权限预检
@pytest.mark.parametrize(
    ("self_rid", "target_rid", "expected"),
    [
        (None, None, "unknown"),
        (None, 0x2000, "unknown"),
        (0x2000, None, "unknown"),
        (0x2000, 0x3000, "blocked"),
        (0x3000, 0x2000, "ok"),
        (0x2000, 0x2000, "ok"),
    ],
)
def test_compare_integrity(self_rid: int | None, target_rid: int | None, expected: str) -> None:
    assert compare_integrity(self_rid, target_rid) == expected


def test_higher_integrity_target_is_rejected_before_typing() -> None:
    probe = FakeProbe(integrity=0x3000, self_integrity=0x2000)
    backend = FakeBackend()
    blocked: list[str] = []
    engine = TypingEngine(
        backend, EngineCallbacks(on_privilege_blocked=blocked.append), probe=probe
    )

    assert engine.start(make_job("abc")) is True
    assert wait_until(lambda: engine.state is TypingState.FAILED)

    assert blocked == [TARGET_INTEGRITY_MESSAGE]
    assert backend.chars == []
    assert engine.sent_count == 0


def test_privilege_blocked_falls_back_to_error_callback() -> None:
    probe = FakeProbe(integrity=0x3000, self_integrity=0x2000)
    errors: list[str] = []
    engine = TypingEngine(FakeBackend(), EngineCallbacks(on_error=errors.append), probe=probe)

    engine.start(make_job("a"))
    assert wait_until(lambda: engine.state is TypingState.FAILED)

    assert errors == [TARGET_INTEGRITY_MESSAGE]


def test_unknown_integrity_does_not_block_typing() -> None:
    probe = FakeProbe(integrity=None, self_integrity=None)
    backend = FakeBackend()
    engine = TypingEngine(backend, probe=probe)

    engine.start(make_job("abc"))
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.text == "abc"

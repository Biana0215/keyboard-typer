"""``Win32KeyboardBackend.send_key`` 的事件序列与返回值语义。

只检查构造出来的 ``INPUT`` 数组，不调用真实 ``SendInput``（``_send`` 被替换）。
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

from keyboard_typer.backend import PartialInjectionError
from keyboard_typer.constants import VK_CONTROL, VK_LWIN, VK_MENU, VK_RETURN, VK_SHIFT
from keyboard_typer.keymap import VK_A

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="win32_input 只在 Windows 上可导入")


def load() -> Any:
    import keyboard_typer.win32_input as win32_input

    return win32_input


def capture(monkeypatch: pytest.MonkeyPatch, module: Any) -> list:
    """替换 ``_send``：记录事件批次并假装全部投递成功。"""
    events: list = []

    def fake_send(batch: list) -> int:
        events.extend(batch)
        return len(batch)

    monkeypatch.setattr(module, "_send", fake_send)
    return events


def sequence(events: list) -> list[tuple[int, int]]:
    return [(event.ki.wVk, event.ki.dwFlags) for event in events]


def test_modifiers_are_pressed_in_fixed_order_and_released_in_reverse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = load()
    events = capture(monkeypatch, module)
    backend = module.Win32KeyboardBackend()

    # 传入顺序故意打乱：实现必须按 Ctrl → Alt → Shift → Win 按下，松开时逆序
    assert backend.send_key(VK_A, (VK_SHIFT, VK_LWIN, VK_MENU, VK_CONTROL)) is True

    up = module.KEYEVENTF_KEYUP
    assert sequence(events) == [
        (VK_CONTROL, 0),
        (VK_MENU, 0),
        (VK_SHIFT, 0),
        (VK_LWIN, 0),
        (VK_A, 0),
        (VK_A, up),
        (VK_LWIN, up),
        (VK_SHIFT, up),
        (VK_MENU, up),
        (VK_CONTROL, up),
    ]


def test_send_key_without_modifiers_presses_and_releases_only_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = load()
    events = capture(monkeypatch, module)

    assert module.Win32KeyboardBackend().send_key(VK_RETURN) is True

    up = module.KEYEVENTF_KEYUP
    assert sequence(events) == [(VK_RETURN, 0), (VK_RETURN, up)]


def test_send_key_dispatches_once_for_the_whole_combo(monkeypatch: pytest.MonkeyPatch) -> None:
    """整组事件必须一次投递，目标窗口看不到「修饰键已按、主键未到」。"""
    module = load()
    batches: list[list] = []

    def fake_send(batch: list) -> int:
        batches.append(list(batch))
        return len(batch)

    monkeypatch.setattr(module, "_send", fake_send)

    assert module.Win32KeyboardBackend().send_key(VK_A, (VK_CONTROL,)) is True
    assert len(batches) == 1
    assert len(batches[0]) == 4  # 按下 Ctrl + 按下/松开 A + 松开 Ctrl


def test_send_key_maps_zero_inserted_to_false(monkeypatch: pytest.MonkeyPatch) -> None:
    module = load()
    monkeypatch.setattr(module, "_send", lambda _batch: 0)

    assert module.Win32KeyboardBackend().send_key(VK_A, (VK_CONTROL,)) is False


def test_send_key_propagates_partial_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    module = load()
    monkeypatch.setattr(module, "_send", lambda _batch: 1)

    with pytest.raises(PartialInjectionError) as excinfo:
        module.Win32KeyboardBackend().send_key(VK_A, (VK_CONTROL,))

    assert excinfo.value.inserted == 1
    assert excinfo.value.total == 4

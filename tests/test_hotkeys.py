"""热键边沿检测的单元测试，不需要真实的键盘。"""

from __future__ import annotations

from keyboard_typer.hotkeys import HotkeyBinding, HotkeyMonitor


class FakeKeys:
    def __init__(self) -> None:
        self.down: set[int] = set()

    def __call__(self, vk: int) -> bool:
        return vk in self.down

    def press(self, vk: int) -> None:
        self.down.add(vk)

    def release(self, vk: int) -> None:
        self.down.discard(vk)


def build() -> tuple[FakeKeys, HotkeyMonitor, list[str]]:
    keys = FakeKeys()
    fired: list[str] = []
    monitor = HotkeyMonitor(
        keys,
        [
            HotkeyBinding(0x75, "F6", lambda: fired.append("F6")),
            HotkeyBinding(0x76, "F7", lambda: fired.append("F7")),
        ],
    )
    return keys, monitor, fired


def test_press_triggers_once() -> None:
    keys, monitor, fired = build()

    keys.press(0x75)
    assert monitor.poll() == ["F6"]
    assert fired == ["F6"]


def test_holding_key_does_not_repeat() -> None:
    keys, monitor, fired = build()

    keys.press(0x75)
    for _ in range(5):
        monitor.poll()
    assert fired == ["F6"]


def test_release_and_press_again_triggers() -> None:
    keys, monitor, fired = build()

    keys.press(0x75)
    monitor.poll()
    keys.release(0x75)
    assert monitor.poll() == []
    keys.press(0x75)
    assert monitor.poll() == ["F6"]
    assert fired == ["F6", "F6"]


def test_multiple_keys_in_same_poll() -> None:
    keys, monitor, fired = build()

    keys.press(0x75)
    keys.press(0x76)
    assert monitor.poll() == ["F6", "F7"]


def test_reset_clears_pressed_state() -> None:
    keys, monitor, fired = build()

    keys.press(0x75)
    monitor.poll()
    monitor.reset()
    assert monitor.poll() == ["F6"]


def test_bindings_exposed_for_ui() -> None:
    _keys, monitor, _fired = build()
    assert [b.label for b in monitor.bindings] == ["F6", "F7"]

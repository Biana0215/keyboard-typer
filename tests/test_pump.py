"""事件泵的单测：纯队列逻辑，手动 drain 即可，不需要显示器或 tkinter。"""

from __future__ import annotations

from keyboard_typer.pump import EventPump

PROGRESS = "progress"
STATE = "state"
ERROR = "error"


def make_pump() -> tuple[EventPump, list[tuple[object, tuple[object, ...]]]]:
    seen: list[tuple[object, tuple[object, ...]]] = []
    pump = EventPump(lambda key, args: seen.append((key, args)))
    return pump, seen


def test_progress_events_keep_only_the_latest() -> None:
    pump, seen = make_pump()
    for index in (1, 2, 3, 4):
        pump.put(PROGRESS, index, 100, latest_only=True)

    assert pump.drain() == 1
    assert seen == [(PROGRESS, (4, 100))]


def test_last_progress_is_delivered_even_without_a_trailing_event() -> None:
    pump, seen = make_pump()
    pump.put(PROGRESS, 7, 9, latest_only=True)

    assert pump.drain() == 1
    assert seen == [(PROGRESS, (7, 9))]


def test_non_progress_events_keep_their_order() -> None:
    pump, seen = make_pump()
    pump.put(STATE, "typing")
    pump.put(ERROR, "boom")
    pump.put(STATE, "failed")

    assert pump.drain() == 3
    assert seen == [
        (STATE, ("typing",)),
        (ERROR, ("boom",)),
        (STATE, ("failed",)),
    ]


def test_pending_progress_is_flushed_before_a_later_state_event() -> None:
    pump, seen = make_pump()
    pump.put(PROGRESS, 1, 3, latest_only=True)
    pump.put(PROGRESS, 2, 3, latest_only=True)
    pump.put(STATE, "finished")

    pump.drain()
    assert seen == [(PROGRESS, (2, 3)), (STATE, ("finished",))]


def test_progress_after_a_state_event_stays_after_it() -> None:
    pump, seen = make_pump()
    pump.put(STATE, "typing")
    pump.put(PROGRESS, 1, 3, latest_only=True)

    pump.drain()
    assert seen == [(STATE, ("typing",)), (PROGRESS, (1, 3))]


def test_drain_returns_zero_when_nothing_is_queued() -> None:
    pump, seen = make_pump()

    assert pump.drain() == 0
    assert seen == []


def test_close_stops_dispatch_and_ignores_later_puts() -> None:
    pump, seen = make_pump()
    pump.put(STATE, "typing")
    pump.put(PROGRESS, 1, 3, latest_only=True)

    pump.close()

    assert pump.closed is True
    assert pump.drain() == 0
    pump.put(STATE, "late")  # 关闭后的投递必须被丢弃
    assert pump.drain() == 0
    assert seen == []


def test_close_is_idempotent() -> None:
    pump, seen = make_pump()
    pump.close()
    pump.close()

    assert pump.closed is True
    assert pump.drain() == 0
    assert seen == []

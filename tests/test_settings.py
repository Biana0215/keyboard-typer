"""参数解析与夹取。"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from keyboard_typer.constants import (
    CHAR_DELAY_RANGE_MS,
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    ENTER_DELAY_RANGE_MS,
    REPEAT_RANGE,
)
from keyboard_typer.settings import TypingSettings, parse_int


@pytest.mark.parametrize(
    ("raw", "default", "bounds", "expected"),
    [
        ("120", 50, (0, 2000), 120),
        (" 80 ", 50, (0, 2000), 80),
        ("-5", 50, (0, 2000), 0),
        ("99999", 50, (0, 2000), 2000),
        ("", 50, (0, 2000), 50),
        ("abc", 50, (0, 2000), 50),
        (None, 50, (0, 2000), 50),
        # 只接受整数字符串；"3.9" 这类非整数输入按非法值回退默认值
        (3.9, 1, (1, 9999), 1),
        ("3.9", 1, (1, 9999), 1),
    ],
)
def test_parse_int(raw: object, default: int, bounds: tuple, expected: int) -> None:
    assert parse_int(raw, default, bounds) == expected


def test_from_strings_falls_back_to_defaults() -> None:
    settings = TypingSettings.from_strings("", "", "")
    assert settings.char_delay_ms == DEFAULT_CHAR_DELAY_MS
    assert settings.enter_delay_ms == DEFAULT_ENTER_DELAY_MS
    assert settings.repeat == DEFAULT_REPEAT


def test_from_strings_clamps_to_ui_bounds() -> None:
    settings = TypingSettings.from_strings("999999", "-10", "0")
    assert settings.char_delay_ms == CHAR_DELAY_RANGE_MS[1]
    assert settings.enter_delay_ms == ENTER_DELAY_RANGE_MS[0]
    assert settings.repeat == REPEAT_RANGE[0]


def test_to_job_converts_ms_to_seconds() -> None:
    job = TypingSettings.from_strings("50", "150", "2", bypass_ime=False, countdown=3).to_job("hi")
    assert job.text == "hi"
    assert job.char_delay == pytest.approx(0.05)
    assert job.enter_delay == pytest.approx(0.15)
    assert job.repeat == 2
    assert job.countdown == 3
    assert job.bypass_ime is False


def test_to_job_passes_lock_target() -> None:
    settings = TypingSettings()
    assert settings.to_job("x").lock_target is True
    assert settings.to_job("x", lock_target=False).lock_target is False


def test_typing_settings_is_immutable() -> None:
    settings = TypingSettings()
    with pytest.raises(FrozenInstanceError):
        settings.repeat = 5  # type: ignore[misc]

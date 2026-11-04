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
    LINE_WAIT_RANGE_MS,
    REPEAT_RANGE,
)
from keyboard_typer.settings import MODE_BLOCK, MODE_LINE, LineSettings, TypingSettings, parse_int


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


def test_parse_keys_defaults_to_off() -> None:
    assert TypingSettings().parse_keys is False
    assert TypingSettings.from_strings("", "", "").parse_keys is False


def test_parse_keys_flows_through_from_strings() -> None:
    settings = TypingSettings.from_strings("50", "150", "1", parse_keys=True)

    assert settings.parse_keys is True
    assert settings.to_job("x").text == "x"


# ------------------------------------------------------------------ 逐行参数
def test_line_settings_defaults() -> None:
    line = LineSettings()

    assert line.per_line_action == "none"
    assert line.wait_ms == 0
    assert line.act_on_last is False
    assert line.skip_blank is True
    assert line.skip_comment is True


def test_line_settings_from_strings_clamps_wait() -> None:
    line = LineSettings.from_strings(
        "回车",
        "999999",
        act_on_last=True,
        skip_blank=False,
        skip_comment=False,
    )

    assert line.per_line_action == "回车"
    assert line.wait_ms == LINE_WAIT_RANGE_MS[1]
    assert line.act_on_last is True
    assert line.skip_blank is False
    assert line.skip_comment is False


def test_line_settings_invalid_wait_falls_back_to_zero() -> None:
    assert LineSettings.from_strings("none", "abc").wait_ms == 0


def test_typing_settings_mode_defaults_to_block() -> None:
    settings = TypingSettings()

    assert settings.mode == MODE_BLOCK
    assert settings.line == LineSettings()


def test_unknown_mode_falls_back_to_block() -> None:
    assert TypingSettings.from_strings("50", "150", "1", mode="weird").mode == MODE_BLOCK


def test_line_mode_flows_through_from_strings() -> None:
    settings = TypingSettings.from_strings(
        "50", "150", "1", mode=MODE_LINE, line=LineSettings(wait_ms=300)
    )

    assert settings.mode == MODE_LINE
    assert settings.line.wait_ms == 300

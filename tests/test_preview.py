"""预览数据的纯函数测试：行文案、截断、warning 汇总与预计耗时。

这些测试不依赖 tkinter——面板本身只在 :func:`keyboard_typer.preview.show_preview`
里用到 Tk，纯数据层可以在任何平台跑。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from keyboard_typer.model import build_line_program, key_step, text_step
from keyboard_typer.preview import (
    PreviewData,
    build_preview,
    build_preview_for_steps,
    format_duration,
    format_step,
    format_warning,
)
from keyboard_typer.script import ParseWarning, parse_script

SRC = Path(__file__).resolve().parent.parent / "src"


def preview(
    text: str,
    *,
    repeat: int = 1,
    ends_with_newline: bool | None = None,
    char_delay: float = 0.0,
    enter_delay: float = 0.0,
    **kwargs: object,
) -> PreviewData:
    """按默认约定构造预览数据：结尾换行与正文一致。"""
    if ends_with_newline is None:
        ends_with_newline = text.endswith("\n")
    return build_preview(
        parse_script(text),
        repeat=repeat,
        ends_with_newline=ends_with_newline,
        char_delay=char_delay,
        enter_delay=enter_delay,
        **kwargs,  # type: ignore[arg-type]
    )


# ------------------------------------------------------------------ 行文案
def test_plain_text_is_one_row() -> None:
    data = preview("abc")

    assert [row.kind for row in data.rows] == ["text"]
    assert data.rows[0].label == '"abc"'
    assert data.rows[0].actions == 3
    assert data.total_actions == 3
    assert data.truncated is False
    assert data.summary == "共 3 个动作 · 预计 0 秒"


def test_key_rows_show_name_and_modifiers() -> None:
    data = preview("a{TAB}{ctrl+shift+a}")

    assert [row.label for row in data.rows] == ['"a"', "TAB", "CTRL + SHIFT + A"]
    assert [row.actions for row in data.rows] == [1, 1, 1]


def test_repeat_is_visible_in_the_row() -> None:
    data = preview("{TAB 3}")

    assert data.rows[0].label == "TAB × 3"
    assert data.rows[0].actions == 3
    assert data.total_actions == 3


def test_wait_row_is_in_milliseconds() -> None:
    data = preview("{WAIT 500}")

    assert data.rows[0].label == "等待 500 毫秒"
    assert data.rows[0].actions == 1


def test_empty_program_has_no_rows() -> None:
    data = preview("")

    assert data.rows == ()
    assert data.total_actions == 0
    assert data.truncated is False
    assert data.estimated_seconds == 0.0


# ------------------------------------------------------------------ 截断
def test_rows_stop_at_the_action_limit() -> None:
    data = preview("a{TAB}{WAIT 1}b", action_limit=2)

    assert [row.label for row in data.rows] == ['"a"', "TAB"]
    assert data.shown_actions == 2
    assert data.total_actions == 4
    assert data.truncated is True


def test_no_truncation_when_program_fits_exactly() -> None:
    data = preview("ab", action_limit=2)

    assert data.truncated is False
    assert data.shown_actions == 2


def test_limit_zero_shows_nothing_but_keeps_total() -> None:
    data = preview("abc", action_limit=0)

    assert data.rows == ()
    assert data.total_actions == 3
    assert data.truncated is True


def test_repeat_counts_toward_total_and_separators() -> None:
    data = preview("ab", repeat=2, action_limit=3)

    assert data.total_actions == 5  # ab ⏎ ab
    assert [row.label for row in data.rows] == ['"ab"', "ENTER"]
    assert data.shown_actions == 3
    assert data.truncated is True


# ------------------------------------------------------------------ warning 汇总
def test_warnings_are_formatted_with_one_based_position() -> None:
    data = preview("ab{FOO}")

    assert data.warning_count == 1
    assert data.warning_overflow == 0
    assert data.warnings == ("第 3 个字符：未知按键「FOO」，已按原样输入",)


def test_warning_list_is_capped_and_counted() -> None:
    data = preview("{FOO}{BAR}{BAZ}", warning_limit=1)

    assert data.warning_count == 3
    assert len(data.warnings) == 1
    assert data.warning_overflow == 2


# ------------------------------------------------------------------ 预计耗时
def test_estimate_counts_text_keys_and_waits() -> None:
    # 2 个字符 × 0.1 + TAB × 0.1 + WAIT 0.5
    data = preview("ab{TAB}{WAIT 500}", char_delay=0.1, enter_delay=0.2)

    assert data.estimated_seconds == pytest.approx(0.8)


def test_estimate_includes_repeat_separators() -> None:
    # 每轮 0.1，两轮 0.2；轮次之间补一个回车 0.2 → 0.4
    data = preview("a", repeat=2, char_delay=0.1, enter_delay=0.2)

    assert data.estimated_seconds == pytest.approx(0.4)


def test_estimate_does_not_add_separator_after_trailing_newline() -> None:
    data = preview("a\n", repeat=2, char_delay=0.1, enter_delay=0.2)

    assert data.estimated_seconds == pytest.approx(0.6)  # (0.1+0.2) × 2，无分隔


# ------------------------------------------------------------------ 格式化
@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0 秒"),
        (0.4, "0 秒"),
        (59, "59 秒"),
        (60, "1 分 0 秒"),
        (125, "2 分 5 秒"),
        (3660, "1 小时 1 分"),
    ],
)
def test_format_duration(seconds: float, expected: str) -> None:
    assert format_duration(seconds) == expected


def test_format_step_escapes_control_characters() -> None:
    assert format_step(text_step("a\tb")) == '"a\\tb"'


def test_format_step_truncates_long_text() -> None:
    label = format_step(text_step("x" * 100))

    assert label.startswith('"')
    assert label.endswith('…（共 100 字）"')


def test_format_step_falls_back_for_unknown_key() -> None:
    assert format_step(key_step(0x2FFF)) == "VK 0x2FFF"


def test_format_warning_is_one_based() -> None:
    warning = ParseWarning(position=0, token="{FOO}", message="未知标记「FOO」，已按原样输入")

    assert format_warning(warning) == "第 1 个字符：未知标记「FOO」，已按原样输入"


def test_note_is_passed_through() -> None:
    data = preview("a", note="解析未开启")

    assert data.note == "解析未开启"


def test_build_preview_for_steps_uses_given_program() -> None:
    """逐行模式直接喂程序：行尾动作与行间等待都会出现在预览里。"""
    program = build_line_program("a\nb", "enter")

    data = build_preview_for_steps(
        program.steps,
        warnings=["第 2 行：未知按键「FOO」，已按原样输入"],
        char_delay=0.1,
        enter_delay=0.2,
    )

    assert [row.label for row in data.rows] == ['"a"', "ENTER", '"b"']
    assert data.total_actions == 3
    assert data.estimated_seconds == pytest.approx(0.4)
    assert data.warning_count == 1
    assert data.warning_overflow == 0


def test_preview_pure_layer_does_not_import_tkinter() -> None:
    """纯数据层应能在没有 tkinter 的环境导入：tkinter 只在 show_preview 里延迟加载。"""
    code = "import sys, keyboard_typer.preview;print('tkinter' in sys.modules)"
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONIOENCODING": "utf-8"}

    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        cwd=str(SRC.parent),
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False", f"preview 模块级导入了 tkinter：{result.stdout!r}"

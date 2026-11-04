"""按键标记解析：语法、边界与「无法识别一律按字面量保留」的容错。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from keyboard_typer.constants import VK_CONTROL, VK_F6, VK_LWIN, VK_MENU, VK_RETURN, VK_SHIFT
from keyboard_typer.engine import TypingEngine, TypingJob, TypingState, count_strokes
from keyboard_typer.keymap import (
    VK_A,
    VK_BACK,
    VK_DELETE,
    VK_DOWN,
    VK_LEFT,
    VK_RIGHT,
    VK_SPACE,
    VK_TAB,
    VK_UP,
)
from keyboard_typer.model import (
    Step,
    build_program,
    count_repeated,
    key_step,
    normalized_text,
    text_step,
    wait_step,
)
from keyboard_typer.script import ParseResult, count_markers, parse_script
from tests.support import FakeBackend, wait_until

SRC = Path(__file__).resolve().parent.parent / "src"


def texts(result: ParseResult) -> str:
    """把结果里的文本片段拼回去，用于验证「不丢字符」。"""
    return "".join(step.text for step in result.steps if step.kind == "text")


# ------------------------------------------------------------------ 纯文本
def test_plain_text_becomes_one_merged_step() -> None:
    result = parse_script("hello")

    assert result.steps == [text_step("hello")]
    assert result.warnings == []
    assert result.action_count == 5
    assert result.char_count == 5
    assert result.has_actions is True  # 纯文本同样要逐字输入


def test_has_actions_is_false_only_for_empty_program() -> None:
    assert parse_script("").has_actions is False
    assert parse_script(" ").has_actions is True
    assert parse_script("中文").has_actions is True


def test_empty_text_yields_empty_program() -> None:
    result = parse_script("")

    assert result.steps == []
    assert result.warnings == []
    assert result.action_count == 0
    assert result.char_count == 0
    assert result.has_actions is False


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_all_newline_variants_become_single_enter(newline: str) -> None:
    result = parse_script(f"a{newline}b")

    assert result.steps == [text_step("a"), key_step(VK_RETURN), text_step("b")]
    assert result.action_count == 3


def test_consecutive_text_is_merged_around_keys() -> None:
    result = parse_script("ab{TAB}cd")

    assert result.steps == [text_step("ab"), key_step(VK_TAB), text_step("cd")]
    assert result.char_count == 4


# ------------------------------------------------------------------ 转义
def test_double_braces_are_literal() -> None:
    assert parse_script("{{TAB}}").steps == [text_step("{TAB}")]
    assert parse_script("{{").steps == [text_step("{")]
    assert parse_script("}}").steps == [text_step("}")]
    assert parse_script("a}}b").steps == [text_step("a}b")]


def test_escaped_braces_can_wrap_a_real_token() -> None:
    result = parse_script("{{{TAB}}}")

    assert result.steps == [text_step("{"), key_step(VK_TAB), text_step("}")]
    assert result.warnings == []


# ------------------------------------------------------------------ 容错
def test_unknown_token_is_kept_literally_with_warning() -> None:
    result = parse_script("a{FOO}b")

    assert result.steps == [text_step("a{FOO}b")]
    assert len(result.warnings) == 1
    warning = result.warnings[0]
    assert warning.position == 1
    assert warning.token == "{FOO}"
    assert "未知" in warning.message


def test_unclosed_brace_is_kept_literally_with_warning() -> None:
    result = parse_script("x{TAB")

    assert result.steps == [text_step("x{TAB")]
    assert len(result.warnings) == 1
    assert result.warnings[0].position == 1
    assert result.warnings[0].token == "{"


def test_nested_braces_are_kept_literally_with_warning() -> None:
    result = parse_script("{TAB{ENTER}}")

    assert result.steps == [text_step("{TAB{ENTER}}")]
    assert len(result.warnings) == 1
    assert "嵌" in result.warnings[0].message


@pytest.mark.parametrize(
    "source",
    ["{}", "{ }", "{TAB 3 4}", "{FOO BAR}", "{CTRL+}", "{+A}", "{TAB x}"],
)
def test_malformed_tokens_are_kept_literally(source: str) -> None:
    result = parse_script(source)

    assert texts(result) == source
    assert len(result.warnings) == 1


@pytest.mark.parametrize("source", ["{TAB ²}", "{TAB 999999999999}", "{WAIT １２３４５６７８９０}"])
def test_weird_count_never_crashes_the_parser(source: str) -> None:
    """``²`` / 超长数字不能让 int() 抛出去，只能降级成 warning + 字面量。"""
    result = parse_script(source)

    assert result.steps == [text_step(source)]
    assert len(result.warnings) == 1


def test_warning_position_uses_original_text_index() -> None:
    result = parse_script("中文{FOO}")

    assert result.warnings[0].position == 2


# ------------------------------------------------------------------ 重复
def test_repeat_count_is_recorded_on_the_step() -> None:
    result = parse_script("{TAB 3}")

    assert result.steps == [key_step(VK_TAB, repeat=3)]
    assert result.action_count == 3
    assert result.has_actions is True


@pytest.mark.parametrize("count", [1, 50, 100])
def test_repeat_count_in_range_is_accepted(count: int) -> None:
    assert parse_script(f"{{TAB {count}}}").steps == [key_step(VK_TAB, repeat=count)]


@pytest.mark.parametrize("count", [0, 101, 999])
def test_repeat_count_out_of_range_falls_back_to_literal(count: int) -> None:
    source = f"{{TAB {count}}}"
    result = parse_script(source)

    assert result.steps == [text_step(source)]
    assert "重复次数" in result.warnings[0].message


# ------------------------------------------------------------------ 组合键
def test_modifier_combo_records_canonical_order() -> None:
    result = parse_script("{alt+shift+ctrl+f6}")

    assert result.steps == [key_step(VK_F6, (VK_CONTROL, VK_MENU, VK_SHIFT))]
    assert result.has_actions is True


def test_each_modifier_is_supported() -> None:
    assert parse_script("{CTRL+a}").steps == [key_step(VK_A, (VK_CONTROL,))]
    assert parse_script("{ALT+a}").steps == [key_step(VK_A, (VK_MENU,))]
    assert parse_script("{SHIFT+a}").steps == [key_step(VK_A, (VK_SHIFT,))]
    assert parse_script("{WIN+a}").steps == [key_step(VK_A, (VK_LWIN,))]


def test_combo_can_repeat() -> None:
    result = parse_script("{CTRL+A 2}")

    assert result.steps == [key_step(VK_A, (VK_CONTROL,), repeat=2)]
    assert result.action_count == 2


def test_unknown_modifier_falls_back_to_literal() -> None:
    result = parse_script("{FOO+A}")

    assert result.steps == [text_step("{FOO+A}")]
    assert "修饰键" in result.warnings[0].message


# ------------------------------------------------------------------ WAIT
def test_wait_becomes_wait_step_in_seconds() -> None:
    result = parse_script("{WAIT 500}")

    assert result.steps == [wait_step(0.5)]
    assert result.action_count == 1
    assert result.char_count == 0
    assert result.has_actions is True


@pytest.mark.parametrize(("milliseconds", "seconds"), [(0, 0.0), (1, 0.001), (60000, 60.0)])
def test_wait_boundaries(milliseconds: int, seconds: float) -> None:
    assert parse_script(f"{{WAIT {milliseconds}}}").steps == [wait_step(seconds)]


def test_wait_sits_between_text_fragments() -> None:
    result = parse_script("a{WAIT 500}b")

    assert result.steps == [text_step("a"), wait_step(0.5), text_step("b")]


@pytest.mark.parametrize("source", ["{WAIT}", "{WAIT 60001}", "{WAIT 1.5}", "{WAIT -1}"])
def test_invalid_wait_falls_back_to_literal(source: str) -> None:
    result = parse_script(source)

    assert result.steps == [text_step(source)]
    assert result.warnings


# ------------------------------------------------------------------ 别名与大小写
def test_chinese_aliases_cover_navigation_and_editing_keys() -> None:
    result = parse_script("{回车}{制表}{退格}{删除}{上}{下}{左}{右}{空格}")

    assert [step.vk for step in result.steps] == [
        VK_RETURN,
        VK_TAB,
        VK_BACK,
        VK_DELETE,
        VK_UP,
        VK_DOWN,
        VK_LEFT,
        VK_RIGHT,
        VK_SPACE,
    ]
    assert result.warnings == []


def test_chinese_alias_works_as_combo_main_key() -> None:
    assert parse_script("{CTRL+回车}").steps == [key_step(VK_RETURN, (VK_CONTROL,))]


@pytest.mark.parametrize("source", ["{tab}", "{Tab}", "{TAB}"])
def test_key_names_are_case_insensitive(source: str) -> None:
    assert parse_script(source).steps == [key_step(VK_TAB)]


def test_wait_is_case_insensitive() -> None:
    assert parse_script("{wait 100}").steps == [wait_step(0.1)]
    assert parse_script("{Wait 100}").steps == [wait_step(0.1)]


# ------------------------------------------------------------------ 真实文本
def test_json_body_is_preserved_character_for_character() -> None:
    source = '{"name": "x", "items": [1, 2]}'
    result = parse_script(source)

    assert texts(result) == source
    assert result.steps == [text_step(source)]
    assert len(result.warnings) == 1  # 整段按字面量，不会静默丢字符


def test_mixed_program_properties() -> None:
    result = parse_script("ab{TAB}{WAIT 200}cd\n")

    assert result.char_count == 4
    assert result.action_count == 4 + 1 + 1 + 1  # 4 字 + TAB + WAIT + 回车
    assert result.has_actions is True
    assert result.warnings == []


# ------------------------------------------------------------------ 依赖约束
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a{TAB}b", 1),
        ("{TAB}{WAIT 500}", 2),
        ("{ctrl+a}", 1),
        ("{回车}", 1),
        ("{{TAB}}", 0),  # 转义不算标记
        ("{FOO}", 0),  # 开了解析也不会生效，不该提示
        ("{TAB 101}", 0),  # 越界同样按原样输入
        ('{"a": 1}', 0),  # JSON 花括号不是标记
        ("{TAB", 0),
        ("", 0),
    ],
)
def test_count_markers_only_counts_working_markers(text: str, expected: int) -> None:
    assert count_markers(text) == expected


def test_script_does_not_import_tkinter() -> None:
    code = "import sys, keyboard_typer.script;print('tkinter' in sys.modules)"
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
    assert result.stdout.strip() == "False", f"script 导入了 tkinter：{result.stdout!r}"


def test_parse_script_returns_step_objects() -> None:
    assert all(isinstance(step, Step) for step in parse_script("a{TAB}{WAIT 1}").steps)


# ------------------------------------------------------------------ 与引擎对齐
@pytest.mark.parametrize("text", ["abc", "a\nb", "a\r\nb", "中文😀", "  ", "\n"])
def test_plain_text_action_count_matches_stroke_count(text: str) -> None:
    """不开解析时，解析器的动作数必须等于旧口径的击键数。"""
    assert parse_script(text).action_count == count_strokes(text)


@pytest.mark.parametrize(
    ("text", "repeat"),
    [("a{TAB}", 1), ("a{TAB}", 3), ("a\n", 2), ("{WAIT 1}b", 2), ("", 2), ("\r\n", 2)],
)
def test_count_repeated_matches_build_program_with_parse_keys(text: str, repeat: int) -> None:
    """公式算出的总数必须等于真正展开后的动作数（含轮次分隔回车）。"""
    program = parse_script(text).steps
    total = count_repeated(program, repeat, ends_with_newline=normalized_text(text).endswith("\n"))

    assert total == len(build_program(text, repeat, parse_keys=True))


def test_parsed_program_can_be_executed_by_the_engine() -> None:
    """解析出的 Step 形状要能直接执行：合并文本逐字符、按键按 repeat、wait 不产键。"""
    program = parse_script("ab{TAB 2}{WAIT 10}cd").steps

    backend = FakeBackend()
    engine = TypingEngine(backend)
    job = TypingJob("x", char_delay=0.0, enter_delay=0.0, countdown=0)

    assert engine.start(job, program=program) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.chars == ["a", "b", "c", "d"]
    assert backend.keys == [(VK_TAB, ()), (VK_TAB, ())]
    assert backend.enters == 0
    assert engine.sent_count == 6
    assert engine.resume_offset == 7  # 4 字 + 2 次 TAB + 1 个 WAIT

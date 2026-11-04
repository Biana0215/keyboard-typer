"""逐行程序构建与引擎的 on_line 回调。"""

from __future__ import annotations

import pytest

from keyboard_typer import keymap
from keyboard_typer.constants import VK_RETURN
from keyboard_typer.engine import EngineCallbacks, TypingEngine, TypingJob, TypingState
from keyboard_typer.keymap import VK_TAB
from keyboard_typer.model import (
    build_line_program,
    key_step,
    text_step,
    wait_step,
)
from tests.support import FakeBackend, wait_until

VK_F5 = keymap.resolve("F5")


def make_job(text: str = "x", **overrides: object) -> TypingJob:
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


# ------------------------------------------------------------------ 切分与跳过
def test_empty_text_yields_empty_program() -> None:
    program = build_line_program("")

    assert program.steps == []
    assert program.line_starts == ()
    assert program.line_count == 0
    assert program.action_count == 0
    assert program.warnings == []


def test_plain_lines_without_action() -> None:
    program = build_line_program("a\nb")

    assert program.steps == [text_step("a"), text_step("b")]
    assert program.line_count == 2
    assert program.line_starts == (0, 1)


def test_crlf_and_trailing_newline_are_split_cleanly() -> None:
    program = build_line_program("a\r\nb\r\n", "enter")

    assert program.steps == [text_step("a"), key_step(VK_RETURN), text_step("b")]
    assert program.line_count == 2
    assert all("\r" not in step.text for step in program.steps)


def test_blank_lines_are_skipped_by_default() -> None:
    program = build_line_program("a\n\n  \nb")

    assert program.line_count == 2
    assert program.steps == [text_step("a"), text_step("b")]


def test_blank_lines_can_be_kept() -> None:
    program = build_line_program("a\n\nb", "enter", skip_blank=False)

    assert program.line_count == 3
    # 空行没有文本，只剩行尾动作；它后面还有内容，所以没到「最后一行」
    assert program.steps == [
        text_step("a"),
        key_step(VK_RETURN),
        key_step(VK_RETURN),
        text_step("b"),
    ]
    assert program.line_starts == (0, 2, 3)


def test_comment_lines_are_skipped_by_default() -> None:
    program = build_line_program("# 说明\na\n  # 缩进注释\nb")

    assert program.line_count == 2
    assert program.steps == [text_step("a"), text_step("b")]


def test_comment_lines_can_be_kept() -> None:
    program = build_line_program("# 说明\na", skip_comment=False)

    assert program.line_count == 2
    assert program.steps == [text_step("# 说明"), text_step("a")]


def test_line_list_input_is_accepted() -> None:
    program = build_line_program(["a", "b"])

    assert program.steps == [text_step("a"), text_step("b")]
    assert program.line_count == 2


# ------------------------------------------------------------------ 行尾动作
def test_enter_action_between_lines_only() -> None:
    program = build_line_program("a\nb", "enter")

    assert program.steps == [text_step("a"), key_step(VK_RETURN), text_step("b")]
    assert program.line_starts == (0, 2)
    assert program.action_count == 3


def test_act_on_last_adds_action_to_the_last_line() -> None:
    program = build_line_program("a\nb", "enter", act_on_last=True)

    assert program.steps == [
        text_step("a"),
        key_step(VK_RETURN),
        text_step("b"),
        key_step(VK_RETURN),
    ]


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("tab", key_step(VK_TAB)),
        ("Tab", key_step(VK_TAB)),
        ("F5", key_step(VK_F5)),
        ("回车", key_step(VK_RETURN)),
        ("escape", key_step(keymap.resolve("ESC"))),
    ],
)
def test_action_accepts_key_names_and_chinese_aliases(action: str, expected) -> None:
    program = build_line_program("a\nb", action)

    assert program.steps[1] == expected


@pytest.mark.parametrize("action", ["none", "无", ""])
def test_none_action_appends_nothing(action: str) -> None:
    program = build_line_program("a\nb", action)

    assert program.steps == [text_step("a"), text_step("b")]


def test_unknown_action_is_rejected() -> None:
    with pytest.raises(ValueError):
        build_line_program("a", "NOT_A_KEY")


# ------------------------------------------------------------------ 行间等待
def test_line_wait_is_inserted_between_lines() -> None:
    program = build_line_program("a\nb", "enter", line_wait_ms=500)

    assert program.steps == [
        text_step("a"),
        key_step(VK_RETURN),
        wait_step(0.5),
        text_step("b"),
    ]
    assert program.line_starts == (0, 3)


def test_line_wait_has_no_trailing_wait_after_last_line() -> None:
    program = build_line_program("a\nb\nc", line_wait_ms=100)

    assert [step.kind for step in program.steps] == ["text", "wait", "text", "wait", "text"]
    assert program.steps[-1] == text_step("c")


def test_negative_line_wait_is_treated_as_zero() -> None:
    program = build_line_program("a\nb", line_wait_ms=-10)

    assert program.steps == [text_step("a"), text_step("b")]


# ------------------------------------------------------------------ 按键标记
def test_markers_are_parsed_inside_each_line() -> None:
    program = build_line_program("a{TAB}\n{CTRL+A}b", "enter")

    assert program.steps == [
        text_step("a"),
        key_step(VK_TAB),
        key_step(VK_RETURN),
        key_step(keymap.resolve("A"), (keymap.resolve("CTRL"),)),
        text_step("b"),
    ]
    assert program.warnings == []


def test_unknown_marker_reports_its_line_number() -> None:
    program = build_line_program("a\n{FOO}\nb")

    assert len(program.warnings) == 1
    warning = program.warnings[0]
    assert warning.line == 2
    assert warning.warning.position == 0
    assert "FOO" in warning.warning.message


# ------------------------------------------------------------------ 引擎接线
def test_engine_emits_on_line_for_each_line() -> None:
    program = build_line_program("a\nb", "enter", act_on_last=True)
    events: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_line=lambda line, total: events.append((line, total)))
    )

    assert engine.start(make_job(), program=program.steps, line_starts=program.line_starts) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert events == [(1, 2), (2, 2)]


def test_engine_resume_starts_from_the_line_containing_offset() -> None:
    program = build_line_program("a\nb\nc", "enter", act_on_last=True)
    events: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_line=lambda line, total: events.append((line, total)))
    )

    # 每行 2 个动作（字符 + 回车），offset=2 正好是第二行开头
    assert (
        engine.start(
            make_job(),
            program=program.steps,
            line_starts=program.line_starts,
            offset=2,
        )
        is True
    )
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert events == [(2, 3), (3, 3)]


def test_engine_resume_mid_line_still_reports_that_line() -> None:
    program = build_line_program("a\nb", "enter")
    events: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_line=lambda line, total: events.append((line, total)))
    )

    assert (
        engine.start(
            make_job(),
            program=program.steps,
            line_starts=program.line_starts,
            offset=1,
        )
        is True
    )
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert events == [(1, 2), (2, 2)]


def test_engine_without_line_starts_emits_no_line_events() -> None:
    events: list[tuple[int, int]] = []
    engine = TypingEngine(
        FakeBackend(), EngineCallbacks(on_line=lambda line, total: events.append((line, total)))
    )

    assert engine.start(make_job("ab")) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert events == []


def test_line_mode_repeat_always_separates_rounds() -> None:
    """正文以换行结尾时也要补轮次分隔：splitlines 已经丢掉了那个换行。"""
    program = build_line_program("a\nb\n", "enter")
    backend = FakeBackend()
    engine = TypingEngine(backend)

    assert (
        engine.start(
            make_job("a\nb\n", repeat=2),
            program=program.steps,
            line_starts=program.line_starts,
        )
        is True
    )
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.chars == ["a", "b", "a", "b"]
    assert backend.keys == [
        (VK_RETURN, ()),  # 第一轮行间
        (VK_RETURN, ()),  # 轮次分隔
        (VK_RETURN, ()),  # 第二轮行间
    ]
    assert engine.resume_offset == 7

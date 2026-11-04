"""Step 程序构建与引擎执行：纯文本必须与 ``build_strokes`` 逐击键一致。"""

from __future__ import annotations

import pytest

from keyboard_typer.constants import VK_RETURN
from keyboard_typer.engine import (
    CHAR,
    ENTER,
    EngineCallbacks,
    TypingEngine,
    TypingJob,
    TypingState,
    _delay_for,
    build_strokes,
    count_strokes,
)
from keyboard_typer.keymap import VK_TAB
from keyboard_typer.model import (
    STEP_KEY,
    STEP_TEXT,
    STEP_WAIT,
    Step,
    build_program,
    count_steps,
    iter_program,
    key_step,
    text_step,
    wait_step,
)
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


def strokes_of(program: list[Step]) -> list:
    """把纯文本程序翻译回 ``Stroke``，用于和 ``build_strokes`` 逐项比对。"""
    strokes = []
    for step in program:
        if step.kind == STEP_TEXT:
            assert len(step.text) == 1, "纯文本模式不允许一个 Step 带多个字符"
            strokes.append((CHAR, step.text))
        else:
            assert step.kind == STEP_KEY
            assert step.vk == VK_RETURN, "纯文本程序里只应出现回车键"
            assert step.repeat == 1
            strokes.append((ENTER, ""))
    return strokes


# ------------------------------------------------------------------ 程序构建
@pytest.mark.parametrize(
    ("text", "repeat"),
    [
        ("", 1),
        ("", 3),
        ("abc", 1),
        ("abc", 3),
        ("a\r\nb", 2),
        ("a\rb", 4),
        ("a\n", 2),
        ("\n", 5),
        ("  a  ", 2),
        ("中英混排😀", 3),
    ],
)
def test_program_matches_build_strokes(text: str, repeat: int) -> None:
    """纯文本 Step 程序与旧击键序列逐项一致（含分隔回车的位置）。"""
    expected = [(stroke.kind, stroke.char) for stroke in build_strokes(text, repeat)]
    assert strokes_of(build_program(text, repeat)) == expected


def test_plain_text_yields_one_step_per_char() -> None:
    assert build_program("abc") == [text_step("a"), text_step("b"), text_step("c")]


def test_newline_becomes_return_key_step() -> None:
    program = build_program("a\nb")
    assert program[1] == key_step(VK_RETURN)
    assert program[1].kind == STEP_KEY


def test_repeat_inserts_separator_key_between_rounds() -> None:
    kinds = [step.kind for step in build_program("ab", 2)]
    assert kinds == [STEP_TEXT, STEP_TEXT, STEP_KEY, STEP_TEXT, STEP_TEXT]


def test_program_never_packs_multiple_chars_in_one_text_step() -> None:
    assert all(len(step.text) == 1 for step in build_program("hello", 3) if step.kind == STEP_TEXT)


def test_count_steps_matches_count_strokes() -> None:
    for text, repeat in [("", 2), ("abc", 1), ("a\nb", 3), ("a\n", 4)]:
        assert count_steps(build_program(text, repeat)) == count_strokes(text, repeat)


def test_iter_program_streams_lazily() -> None:
    """取第一个 Step 时不应该把全部轮次展开。"""
    iterator = iter_program("x" * 1_000, 9_999)
    assert next(iterator) == text_step("x")


def test_build_program_with_parse_keys_uses_parser() -> None:
    program = build_program("a{TAB}", 2, parse_keys=True)

    assert program == [
        text_step("a"),
        key_step(VK_TAB),
        key_step(VK_RETURN),  # 轮次之间的分隔回车
        text_step("a"),
        key_step(VK_TAB),
    ]


# ------------------------------------------------------------------ Step 本身
def test_action_count_per_kind() -> None:
    assert text_step("abc").action_count == 3
    assert text_step("").action_count == 0
    assert key_step(0x41, repeat=4).action_count == 4
    assert wait_step(1.5).action_count == 1


def test_unknown_step_kind_is_rejected() -> None:
    step = Step("nope")
    with pytest.raises(ValueError):
        _ = step.action_count


def test_constructors_normalize_mods_to_tuple() -> None:
    step = key_step(0x41, [0x11, 0x10])
    assert step.mods == (0x11, 0x10)
    assert isinstance(step.mods, tuple)
    assert text_step("x").text == "x"
    assert wait_step(0.5).seconds == 0.5


# ------------------------------------------------------------------ 引擎执行
def test_engine_sends_repeated_keys_and_wait_without_keystroke() -> None:
    """key 的 repeat 展开成多次投递；wait 只占进度，不产生任何按键。"""
    program = [text_step("ab"), key_step(VK_TAB, repeat=3), wait_step(0.01)]

    progress: list[tuple[int, int]] = []
    backend = FakeBackend()
    engine = TypingEngine(
        backend, EngineCallbacks(on_progress=lambda index, total: progress.append((index, total)))
    )

    assert engine.start(make_job("x"), program=program) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.chars == ["a", "b"]
    assert backend.keys == [(VK_TAB, ()), (VK_TAB, ()), (VK_TAB, ())]
    assert backend.enters == 0  # wait 没有变成回车，也没有发任何键
    assert engine.sent_count == 5  # 2 个字符 + 3 次按键，wait 不计
    assert engine.failed_count == 0
    assert engine.resume_offset == 6  # 游标覆盖全部动作，含 wait
    assert progress[-1] == (6, 6)
    assert [index for index, _ in progress] == [1, 2, 3, 4, 5, 6]


def test_engine_sends_multichar_text_step_one_char_at_a_time() -> None:
    program = [text_step("hey")]

    backend = FakeBackend()
    engine = TypingEngine(backend)

    assert engine.start(make_job("x"), program=program) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.chars == ["h", "e", "y"]
    assert engine.sent_count == 3


def test_engine_repeats_explicit_program_with_separator() -> None:
    """程序重复 N 轮时，轮次之间补一个回车，与纯文本路径的规则一致。"""
    program = [text_step("a"), key_step(VK_TAB)]

    backend = FakeBackend()
    engine = TypingEngine(backend)

    assert engine.start(make_job("x", repeat=2), program=program) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    assert backend.chars == ["a", "a"]
    assert backend.keys == [(VK_TAB, ()), (VK_RETURN, ()), (VK_TAB, ())]
    assert engine.resume_offset == 5


def test_engine_without_program_matches_build_strokes() -> None:
    """解析开关关闭时，实际输出必须与旧版击键序列逐项一致。"""
    text = "ab\ncd"
    backend = FakeBackend()
    engine = TypingEngine(backend)

    assert engine.start(make_job(text, repeat=2)) is True
    assert wait_until(lambda: engine.state is TypingState.FINISHED)

    expected = build_strokes(text, 2)
    assert backend.chars == [stroke.char for stroke in expected if not stroke.is_enter]
    assert backend.enters == sum(1 for stroke in expected if stroke.is_enter)


@pytest.mark.parametrize(
    ("step", "expected_delay"),
    [
        (text_step("a"), 0.01),
        (key_step(VK_RETURN), 0.25),
        (key_step(VK_TAB, repeat=2), 0.01),
        (wait_step(0.3), 0.3),
        (wait_step(-1.0), 0.0),
    ],
)
def test_delay_for_action(step: Step, expected_delay: float) -> None:
    job = make_job("x", char_delay=0.01, enter_delay=0.25)
    assert _delay_for(step, job) == pytest.approx(expected_delay)


def test_step_kind_constants_match_spec() -> None:
    assert (STEP_TEXT, STEP_KEY, STEP_WAIT) == ("text", "key", "wait")

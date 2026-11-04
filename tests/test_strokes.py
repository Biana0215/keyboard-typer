"""击键序列展开的纯函数测试（不涉及线程与系统调用）。"""

from __future__ import annotations

from keyboard_typer.engine import CHAR, ENTER, build_strokes


def kinds(text: str, repeat: int = 1) -> list[str]:
    return [stroke.kind for stroke in build_strokes(text, repeat)]


def test_empty_text_yields_nothing() -> None:
    assert build_strokes("") == []


def test_plain_text_becomes_char_strokes() -> None:
    strokes = build_strokes("abc")
    assert [s.kind for s in strokes] == [CHAR, CHAR, CHAR]
    assert "".join(s.char for s in strokes) == "abc"


def test_newline_variants_become_single_enter() -> None:
    # \r\n / \n / \r 都应压缩成一个回车，不应出现双回车
    assert kinds("a\r\nb") == [CHAR, ENTER, CHAR]
    assert kinds("a\rb") == [CHAR, ENTER, CHAR]
    assert kinds("a\nb") == [CHAR, ENTER, CHAR]


def test_repeat_inserts_separator_enter_between_rounds() -> None:
    assert kinds("ab", 2) == [CHAR, CHAR, ENTER, CHAR, CHAR]
    assert kinds("ab", 3) == [CHAR, CHAR, ENTER, CHAR, CHAR, ENTER, CHAR, CHAR]


def test_repeat_does_not_double_enter_when_text_ends_with_newline() -> None:
    # 正文已经以换行结尾时，轮次分隔不再补回车，避免多出空行
    assert kinds("a\n", 2) == [CHAR, ENTER, CHAR, ENTER]


def test_repeat_below_one_is_treated_as_single_round() -> None:
    assert kinds("ab", 0) == [CHAR, CHAR]


def test_text_preserves_leading_and_trailing_spaces() -> None:
    strokes = build_strokes("  a  ")
    assert [s.char for s in strokes] == [" ", " ", "a", " ", " "]


def test_enter_stroke_flag() -> None:
    strokes = build_strokes("a\n")
    assert strokes[1].is_enter is True
    assert strokes[0].is_enter is False

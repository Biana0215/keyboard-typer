"""击键序列展开的纯函数测试（不涉及线程与系统调用）。"""

from __future__ import annotations

import tracemalloc

import pytest

from keyboard_typer.engine import (
    CHAR,
    ENTER,
    build_strokes,
    count_strokes,
    iter_strokes,
    normalized_text,
)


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


# ------------------------------------------------------------------ 归一化
def test_normalized_text_unifies_all_line_breaks() -> None:
    assert normalized_text("a\r\nb\rc\nd") == "a\nb\nc\nd"
    assert normalized_text("") == ""
    assert normalized_text("没有换行") == "没有换行"


# ------------------------------------------------------------------ 总数
@pytest.mark.parametrize(
    ("text", "repeat"),
    [
        ("", 0),
        ("", 1),
        ("", 3),
        ("abc", 0),
        ("abc", 1),
        ("abc", 2),
        ("abc", 9999),
        ("a\r\nb", 2),
        ("a\rb", 3),
        ("a\nb", 5),
        ("a\n", 2),
        ("a\n", 9999),
        ("a\r", 2),
        ("a\r\n", 3),
        ("\r\n", 2),
        ("\n", 4),
        ("  ", 2),
        ("中英混排😀", 7),
    ],
)
def test_count_strokes_matches_build_strokes(text: str, repeat: int) -> None:
    assert count_strokes(text, repeat) == len(build_strokes(text, repeat))


def test_count_strokes_uses_formula_for_large_jobs() -> None:
    """大任务只验证公式，不真的展开列表。"""
    text = "x" * 10_000
    # 正文不以换行结尾：每轮之间补一个回车，共 repeat-1 个
    assert count_strokes(text, 9_999) == 10_000 * 9_999 + 9_998
    # 正文以换行结尾：不再补分隔回车
    assert count_strokes(text + "\n", 9_999) == 10_001 * 9_999
    assert count_strokes(text, 1) == 10_000
    assert count_strokes("", 9_999) == 0


# ------------------------------------------------------------------ 惰性迭代
@pytest.mark.parametrize(
    ("text", "repeat"),
    [("", 1), ("", 2), ("ab", 1), ("a\r\nb", 3), ("a\n", 2), ("a\r", 2), ("  x  ", 4)],
)
def test_iter_strokes_equals_build_strokes(text: str, repeat: int) -> None:
    assert list(iter_strokes(text, repeat)) == build_strokes(text, repeat)


@pytest.mark.parametrize("offset", list(range(8)))
def test_iter_strokes_offset_yields_suffix(offset: int) -> None:
    # "ab" × 3 = a b ⏎ a b ⏎ a b，共 8 个击键，覆盖「从分隔符之后开始」
    expected = build_strokes("ab", 3)[offset:]
    assert list(iter_strokes("ab", 3, start=offset)) == expected


@pytest.mark.parametrize("offset", list(range(7)))
def test_iter_strokes_offset_with_trailing_newline(offset: int) -> None:
    # 正文以换行结尾时不补分隔回车：a b ⏎ a b ⏎
    expected = build_strokes("ab\n", 2)[offset:]
    assert list(iter_strokes("ab\n", 2, start=offset)) == expected


def test_iter_strokes_offset_at_or_beyond_total_yields_nothing() -> None:
    assert list(iter_strokes("ab", 2, start=5)) == []
    assert list(iter_strokes("ab", 2, start=999)) == []
    assert list(iter_strokes("", 1, start=0)) == []


def test_iter_strokes_rejects_negative_offset() -> None:
    with pytest.raises(ValueError):
        list(iter_strokes("ab", 1, start=-1))


def test_iter_strokes_is_lazy() -> None:
    """取第一个击键时不应该把整个重复序列展开成列表。"""
    already_tracing = tracemalloc.is_tracing()
    if not already_tracing:
        tracemalloc.start()
    try:
        iterator = iter_strokes("x" * 1_000, 9_999)
        next(iterator)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        if not already_tracing:
            tracemalloc.stop()
    # 若真的展开，约 1000 万击键 ≈ 80 MB；这里给出足够宽松的上限
    assert peak < 4 * 1024 * 1024

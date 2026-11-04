"""预计耗时的纯函数测试：只算发送时间，不含倒计时。"""

from __future__ import annotations

import pytest

from keyboard_typer.engine import count_strokes, estimate_seconds


@pytest.mark.parametrize(
    ("text", "repeat", "char_delay", "enter_delay", "expected"),
    [
        # 0 延迟：无论多少击键都是 0 秒
        ("abc", 1, 0.0, 0.0, 0.0),
        ("abc", 9999, 0.0, 0.0, 0.0),
        # 单个字符
        ("abc", 1, 0.05, 0.0, 0.15),
        # 纯回车：只有回车间隔，没有字符间隔
        ("\n\n", 1, 0.05, 0.2, 0.4),
        # 混排：2 个字符 + 1 个回车
        ("a\nb", 1, 0.05, 0.2, 0.3),
        # 重复 > 1：6 个字符 + 2 个轮次分隔回车
        ("ab", 3, 0.05, 0.2, 0.7),
        # 正文以换行结尾：轮次之间不补回车，每轮 1 字符 + 1 回车
        ("a\n", 2, 0.1, 0.3, 0.8),
        # 空文本
        ("", 5, 0.05, 0.2, 0.0),
        # CRLF / CR 与 LF 等价
        ("a\r\nb", 1, 0.05, 0.2, 0.3),
        ("a\rb", 1, 0.05, 0.2, 0.3),
    ],
)
def test_estimate_seconds(
    text: str,
    repeat: int,
    char_delay: float,
    enter_delay: float,
    expected: float,
) -> None:
    assert estimate_seconds(text, repeat, char_delay, enter_delay) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("text", "repeat"),
    [("abc", 1), ("a\nb", 2), ("a\n", 3), ("\n", 4), ("  x  ", 5), ("中英混排", 7), ("", 2)],
)
def test_estimate_agrees_with_count_strokes(text: str, repeat: int) -> None:
    """两个间隔都取 1 秒时，估算秒数应当正好等于击键总数。"""
    assert estimate_seconds(text, repeat, 1.0, 1.0) == pytest.approx(count_strokes(text, repeat))


def test_negative_delay_is_clamped_to_zero() -> None:
    assert estimate_seconds("abc", 1, -1.0, -1.0) == 0.0

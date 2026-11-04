"""按键名映射表：键码要与 Win32 一致，两个方向要严格互逆。"""

from __future__ import annotations

import pytest

from keyboard_typer import keymap
from keyboard_typer.constants import VK_ESCAPE, VK_F6, VK_F7, VK_RETURN, VK_SHIFT

#: 逐个钉死数值：映射表里写错一位，实际就会打出另一个键
EXPECTED_VK = {
    "ENTER": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "BACKSPACE": 0x08,
    "DELETE": 0x2E,
    "INSERT": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "CTRL": 0x11,
    "ALT": 0x12,
    "SHIFT": 0x10,
    "WIN": 0x5B,
    "RWIN": 0x5C,
}
EXPECTED_VK.update({chr(ord("A") + offset): 0x41 + offset for offset in range(26)})
EXPECTED_VK.update({str(digit): 0x30 + digit for digit in range(10)})
EXPECTED_VK.update({f"F{index}": 0x70 + index - 1 for index in range(1, 25)})


@pytest.mark.parametrize(("name", "vk"), sorted(EXPECTED_VK.items()))
def test_name_maps_to_win32_code(name: str, vk: int) -> None:
    assert keymap.NAME_TO_VK[name] == vk


def test_no_duplicate_vk() -> None:
    """标准名里一个键码只能出现一次，否则反向展示会静默丢一个键。"""
    codes = list(keymap.NAME_TO_VK.values())
    assert len(set(codes)) == len(codes)


def test_vk_to_name_is_strict_inverse() -> None:
    assert dict(keymap.VK_TO_NAME) == {vk: name for name, vk in keymap.NAME_TO_VK.items()}
    for name, vk in keymap.NAME_TO_VK.items():
        assert keymap.display(vk) == name
        assert keymap.resolve(name) == vk


def test_aliases_do_not_shadow_canonical_names() -> None:
    """别名不能和标准名撞车：``resolve`` 先查标准名，撞车会让别名静默失效。"""
    assert not set(keymap.ALIASES) & set(keymap.NAME_TO_VK)


@pytest.mark.parametrize("name", ["F6", "ENTER", "PAGEUP", "CTRL", "SHIFT", "A", "0"])
def test_resolve_is_case_insensitive(name: str) -> None:
    assert keymap.resolve(name.lower()) == keymap.resolve(name)
    assert keymap.resolve(name.title()) == keymap.resolve(name)
    assert keymap.resolve(name.capitalize()) == keymap.resolve(name)


@pytest.mark.parametrize("raw", ["page up", "Page_Up", "PAGE-UP", "  page up  "])
def test_resolve_ignores_spaces_underscores_and_hyphens(raw: str) -> None:
    assert keymap.resolve(raw) == keymap.NAME_TO_VK["PAGEUP"]


@pytest.mark.parametrize(
    ("alias", "canonical"),
    [
        ("RETURN", "ENTER"),
        ("ESCAPE", "ESC"),
        ("SPACEBAR", "SPACE"),
        ("BACK", "BACKSPACE"),
        ("DEL", "DELETE"),
        ("INS", "INSERT"),
        ("PGUP", "PAGEUP"),
        ("PGDN", "PAGEDOWN"),
        ("CONTROL", "CTRL"),
        ("MENU", "ALT"),
        ("WINDOWS", "WIN"),
        ("LWIN", "WIN"),
        ("LEFTWIN", "WIN"),
        ("RIGHTWIN", "RWIN"),
    ],
)
def test_aliases_resolve_to_canonical_code(alias: str, canonical: str) -> None:
    assert keymap.resolve(alias) == keymap.NAME_TO_VK[canonical]


@pytest.mark.parametrize("raw", ["", "   ", "F25", "CTRL+ALT", "nope", "0x41"])
def test_unknown_name_returns_none(raw: str) -> None:
    assert keymap.resolve(raw) is None


@pytest.mark.parametrize("raw", [None, 5, 0x41])
def test_non_string_names_are_not_guessed(raw: object) -> None:
    """非字符串不能隐式转成字符串，否则 ``5`` 会被当成数字键 ``5``。"""
    assert keymap.resolve(raw) is None  # type: ignore[arg-type]


def test_display_unknown_code_returns_none() -> None:
    assert keymap.display(0xFFFF) is None


def test_keymap_agrees_with_constants() -> None:
    """constants.py 里单独定义的键码必须与映射表指向同一个键。"""
    assert keymap.resolve("ENTER") == VK_RETURN
    assert keymap.resolve("ESC") == VK_ESCAPE
    assert keymap.resolve("SHIFT") == VK_SHIFT
    assert keymap.resolve("F6") == VK_F6
    assert keymap.resolve("F7") == VK_F7


def test_tables_are_read_only() -> None:
    with pytest.raises(TypeError):
        keymap.NAME_TO_VK["F25"] = 0x88  # type: ignore[index]

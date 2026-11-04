"""按键名与 Win32 虚拟键码之间的翻译表。

键名只有这一份来源：界面、热键配置、将来的快捷键设置都通过 :func:`resolve`
把 ``"F6"`` / ``"page up"`` 这类写法转成 ``VK_*``，通过 :func:`display` 反向展示。

约定：

* :data:`NAME_TO_VK` 只放**标准键名**，一个键码只出现一次；别名单独放在
  :data:`ALIASES`，因此 ``NAME_TO_VK`` 与 :data:`VK_TO_NAME` 严格互逆。
* :mod:`keyboard_typer.constants` 里已有的 ``VK_*``（业务代码直接用到的那几个）
  在这里直接引用，不重复定义；其余键码跟着映射表放在本模块。
* 字母、数字、功能键在 Win32 里是连续区间，用基准值推导，避免几十行重复。
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from .constants import VK_CONTROL, VK_ESCAPE, VK_LWIN, VK_MENU, VK_RETURN, VK_SHIFT

# ------------------------------------------------------------------ 虚拟键码
# 注入层与业务代码要用的键码在 constants.py；只有映射表才需要的放在这里。
VK_BACK = 0x08
VK_TAB = 0x09
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_INSERT = 0x2D
VK_DELETE = 0x2E
VK_RWIN = 0x5C

#: 连续区间的起点：A-Z、0-9、F1-F24 依次递增
VK_A = 0x41
VK_0 = 0x30
VK_F1 = 0x70

_F_KEY_COUNT = 24


# ------------------------------------------------------------------ 键名表
#: 标准键名 → 虚拟键码；每个键码只出现一次
NAME_TO_VK: Mapping[str, int] = MappingProxyType(
    {
        "TAB": VK_TAB,
        "ENTER": VK_RETURN,
        "ESC": VK_ESCAPE,
        "SPACE": VK_SPACE,
        "BACKSPACE": VK_BACK,
        "DELETE": VK_DELETE,
        "INSERT": VK_INSERT,
        "HOME": VK_HOME,
        "END": VK_END,
        "PAGEUP": VK_PRIOR,
        "PAGEDOWN": VK_NEXT,
        "UP": VK_UP,
        "DOWN": VK_DOWN,
        "LEFT": VK_LEFT,
        "RIGHT": VK_RIGHT,
        "CTRL": VK_CONTROL,
        "ALT": VK_MENU,
        "SHIFT": VK_SHIFT,
        "WIN": VK_LWIN,
        "RWIN": VK_RWIN,
        **{chr(ord("A") + offset): VK_A + offset for offset in range(26)},
        **{str(digit): VK_0 + digit for digit in range(10)},
        **{f"F{index}": VK_F1 + index - 1 for index in range(1, _F_KEY_COUNT + 1)},
    }
)

#: 虚拟键码 → 标准键名；与 :data:`NAME_TO_VK` 严格互逆
VK_TO_NAME: Mapping[int, str] = MappingProxyType({vk: name for name, vk in NAME_TO_VK.items()})

#: 其它常见写法 → 虚拟键码。键名归一化（大小写、空格、下划线、连字符）之后查这里。
ALIASES: Mapping[str, int] = MappingProxyType(
    {
        "RETURN": VK_RETURN,
        "ESCAPE": VK_ESCAPE,
        "SPACEBAR": VK_SPACE,
        "BACK": VK_BACK,
        "DEL": VK_DELETE,
        "INS": VK_INSERT,
        "PRIOR": VK_PRIOR,
        "PGUP": VK_PRIOR,
        "NEXT": VK_NEXT,
        "PGDN": VK_NEXT,
        "CONTROL": VK_CONTROL,
        "MENU": VK_MENU,
        "WINDOWS": VK_LWIN,
        "LWIN": VK_LWIN,
        "LEFTWIN": VK_LWIN,
        "RIGHTWIN": VK_RWIN,
    }
)


def _normalize(name: str) -> str:
    """把键名归一化成查表用的形式：忽略大小写、空格、下划线与连字符。

    这样 ``"page up"`` / ``"Page_Up"`` / ``"PAGE-UP"`` 都能命中 ``PAGEUP``，
    调用方不必记住表里到底用的是哪种拼法。
    """
    return "".join(char for char in name.upper() if char not in " _-")


def resolve(name: str) -> int | None:
    """把键名翻译成虚拟键码；无法识别时返回 ``None``。

    先查标准名，再查别名，因此 ``"esc"`` 与 ``"ESCAPE"`` 都能得到
    :data:`~keyboard_typer.constants.VK_ESCAPE`。

    非字符串一律当作无法识别：否则 ``resolve(5)`` 会被字符串化成 ``"5"``，
    静默返回数字键的键码，比直接返回 ``None`` 更难排查。
    """
    if not isinstance(name, str):
        return None
    key = _normalize(name)
    if not key:
        return None
    vk = NAME_TO_VK.get(key)
    if vk is not None:
        return vk
    return ALIASES.get(key)


def display(vk: int) -> str | None:
    """返回虚拟键码对应的标准键名；未知键码返回 ``None``。

    与 :func:`resolve` 互逆，用于把配置里的键码显示成用户看得懂的名字。
    """
    return VK_TO_NAME.get(vk)

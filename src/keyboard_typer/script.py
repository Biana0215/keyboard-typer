"""按键标记解析：把 ``{TAB}`` / ``{CTRL+A}`` / ``{WAIT 500}`` 变成 Step。

这一层是纯函数：只读文本、只产出 :class:`~keyboard_typer.model.Step`，不发送
任何按键、不碰 tkinter。引擎负责执行，预览面板负责展示。

设计原则：**无法识别的东西一律按字面量保留，并记一条带位置的 warning**。
用户写的正文可能是 JSON、模板占位符或别人的代码，静默吞掉一段比报错更糟。
"""

from __future__ import annotations

from dataclasses import dataclass

from . import keymap
from .constants import VK_CONTROL, VK_LWIN, VK_MENU, VK_MODIFIER_ORDER, VK_RETURN, VK_SHIFT
from .model import STEP_TEXT, Step, count_steps, key_step, text_step, wait_step

#: ``{KEY n}`` 的重复次数区间
REPEAT_RANGE = (1, 100)
#: ``{WAIT n}`` 的毫秒数区间
WAIT_RANGE_MS = (0, 60_000)
#: 次数最多接受几位数字：既防超长整数把 int() 拖慢，也避开 Python 3.11 的位数上限
_MAX_COUNT_DIGITS = 9
#: warning 里最多回显多少个字符，避免把整段长文本塞进提示
_TOKEN_PREVIEW_CHARS = 40

#: 修饰键名 → 虚拟键码；``{MOD+KEY}`` 里的 MOD 只认这四个
MODIFIER_VKS = frozenset((VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN))

#: 中文别名 → keymap 里的标准键名；只在解析层生效，不影响键码表本身
CHINESE_ALIASES = {
    "回车": "ENTER",
    "制表": "TAB",
    "退格": "BACKSPACE",
    "删除": "DELETE",
    "上": "UP",
    "下": "DOWN",
    "左": "LEFT",
    "右": "RIGHT",
    "空格": "SPACE",
}


@dataclass(frozen=True)
class ParseWarning:
    """一条解析告警。

    ``position`` 是原始文本里的字符下标（从 0 开始，``{`` 所在的位置），
    界面可以直接用它定位；``token`` 是回显用的片段（过长会截断）。
    """

    position: int
    token: str
    message: str


@dataclass(frozen=True)
class ParseResult:
    """解析结果：程序与告警。"""

    steps: list[Step]
    warnings: list[ParseWarning]

    @property
    def action_count(self) -> int:
        """总动作数，口径与引擎的进度总数一致（``wait`` 也算一个）。"""
        return count_steps(self.steps)

    @property
    def char_count(self) -> int:
        """逐字输入的字符数，不含回车与按键动作。"""
        return sum(len(step.text) for step in self.steps if step.kind == STEP_TEXT)

    @property
    def has_actions(self) -> bool:
        """是否还有动作要执行（空文本为 ``False``）。

        纯文本也算动作——它同样要逐字输入；只有整段解析后什么都不剩时才是
        ``False``，界面据此提示「没有可执行的内容」。
        """
        return self.action_count > 0


class _InvalidToken(ValueError):
    """标记语法无效；消息直接展示给用户（调用方会补「已按原样输入」）。"""


def parse_script(text: str) -> ParseResult:
    """把带按键标记的正文解析成 Step 列表。

    规则见模块文档与 :data:`CHINESE_ALIASES`；返回的 ``steps`` 里连续文本已经
    合并（一个 text Step 可以带多个字符），但引擎发送时仍是逐字符。
    """
    steps: list[Step] = []
    warnings: list[ParseWarning] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            steps.append(text_step("".join(buffer)))
            buffer.clear()

    index = 0
    length = len(text)
    while index < length:
        char = text[index]

        if char in "\r\n":
            flush()
            steps.append(key_step(VK_RETURN))
            index += 2 if text.startswith("\r\n", index) else 1
            continue

        if char == "{":
            if text.startswith("{{", index):
                buffer.append("{")
                index += 2
                continue
            closing = _find_closing(text, index)
            if closing < 0:
                warnings.append(ParseWarning(index, "{", "「{」没有对应的「}」，已按原样输入"))
                buffer.append("{")
                index += 1
                continue
            raw = text[index : closing + 1]
            content = text[index + 1 : closing]
            if "{" in content:
                warnings.append(
                    ParseWarning(index, _preview(raw), "标记里不能再嵌「{」，已按原样输入")
                )
                buffer.append(raw)
                index = closing + 1
                continue
            try:
                step = _parse_token(content)
            except _InvalidToken as exc:
                warnings.append(ParseWarning(index, _preview(raw), f"{exc}，已按原样输入"))
                buffer.append(raw)
                index = closing + 1
                continue
            flush()
            steps.append(step)
            index = closing + 1
            continue

        if char == "}":
            buffer.append("}")
            index += 2 if text.startswith("}}", index) else 1
            continue

        buffer.append(char)
        index += 1

    flush()
    return ParseResult(steps=steps, warnings=warnings)


def count_markers(text: str) -> int:
    """数一数正文里有多少个「能解析成按键或等待」的标记。

    用于「未开启解析但检测到标记」的提示条：只数真正会生效的语法，避免把
    JSON、模板里的普通花括号也算进来；``{{`` 这种转义不计。解析失败（未知、
    越界）同样不计——那种标记即使开了解析也还是原样输入，不值得提示。
    """
    count = 0
    index = 0
    length = len(text)
    while index < length:
        if text.startswith("{{", index):
            index += 2
            continue
        if text[index] != "{":
            index += 1
            continue
        closing = _find_closing(text, index)
        if closing < 0:
            index += 1
            continue
        content = text[index + 1 : closing]
        if "{" not in content:
            try:
                _parse_token(content)
            except _InvalidToken:
                pass
            else:
                count += 1
        index = closing + 1
    return count


def _find_closing(text: str, start: int) -> int:
    """从 ``start`` 处的 ``{`` 找配对的 ``}``；找不到返回 ``-1``。

    按深度计数：``{A{B}}`` 会被整体识别成一个「带嵌套的标记」，交给调用方
    统一按字面量处理，而不是把里层当合法标记、外层留成残缺字符。
    """
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _preview(raw: str) -> str:
    """截断过长的标记，避免 warning 里塞进整段 JSON。"""
    if len(raw) <= _TOKEN_PREVIEW_CHARS:
        return raw
    return raw[:_TOKEN_PREVIEW_CHARS] + "…"


def _parse_count(raw: str) -> int:
    """解析次数；非整数或位数离谱时给出能直接展示的原因。

    不用 ``str.isdigit()`` 判断：它对 ``²`` 这类字符也返回真，而 ``int()`` 会抛
    ``ValueError``——解析器不该因为一个奇怪的字符就整段崩掉。
    """
    if len(raw) > _MAX_COUNT_DIGITS:
        raise _InvalidToken("次数超出范围")
    try:
        return int(raw)
    except ValueError:
        raise _InvalidToken("次数必须是整数") from None


def _parse_token(content: str) -> Step:
    """解析花括号里的内容；非法时抛 :class:`_InvalidToken`。"""
    parts = content.split()
    if not parts:
        raise _InvalidToken("空标记")
    if len(parts) > 2:
        raise _InvalidToken("标记格式无法识别")

    name = parts[0]
    count = 1
    if len(parts) == 2:
        count = _parse_count(parts[1])

    if name.upper() == "WAIT":
        if len(parts) != 2:
            raise _InvalidToken("WAIT 缺少毫秒数")
        low, high = WAIT_RANGE_MS
        if not low <= count <= high:
            raise _InvalidToken(f"等待时间需在 {low}–{high} 毫秒之间")
        return wait_step(count / 1000)

    low, high = REPEAT_RANGE
    if not low <= count <= high:
        raise _InvalidToken(f"重复次数需在 {low}–{high} 之间")

    vk, mods = _parse_key(name)
    return key_step(vk, mods, repeat=count)


def _parse_key(name: str) -> tuple[int, tuple[int, ...]]:
    """解析 ``KEY`` 或 ``MOD+KEY``，返回主键与按固定顺序排好的修饰键。"""
    parts = name.split("+")
    if len(parts) == 1:
        vk = _resolve_key(parts[0])
        if vk is None:
            raise _InvalidToken(f"未知按键「{parts[0]}」")
        return vk, ()

    if not parts[-1]:
        raise _InvalidToken("组合键缺少主键")

    mods: list[int] = []
    for part in parts[:-1]:
        mod = keymap.resolve(part)
        if mod not in MODIFIER_VKS:
            raise _InvalidToken(f"未知修饰键「{part}」")
        mods.append(mod)

    key = _resolve_key(parts[-1])
    if key is None:
        raise _InvalidToken(f"未知按键「{parts[-1]}」")
    return key, tuple(vk for vk in VK_MODIFIER_ORDER if vk in mods)


def _resolve_key(name: str) -> int | None:
    """先查中文别名，再交给 keymap（大小写、空格、下划线都不敏感）。"""
    alias = CHINESE_ALIASES.get("".join(name.split()))
    if alias is not None:
        return keymap.resolve(alias)
    return keymap.resolve(name)

"""录入任务的数据模型：击键、Step 程序与任务参数。

这些类型原先定义在 :mod:`keyboard_typer.engine` 里，抽出来的目的是让
:mod:`keyboard_typer.settings` 只需要知道「参数长什么样」，不必反向导入整个
调度引擎（依赖方向变成 ``settings → model ← engine``）。

本模块不依赖 tkinter、ctypes、线程或任何系统调用，可以在任意平台单独导入。
引擎的状态机（``TypingState``）仍然属于 :mod:`keyboard_typer.engine`。
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import keymap
from .constants import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    VK_RETURN,
)

if TYPE_CHECKING:  # 只给标注用：script 依赖本模块，运行时不导入
    from .script import ParseWarning

#: 击键种类：普通字符
CHAR = "char"
#: 击键种类：回车
ENTER = "enter"

#: Step 类型：一段文本，引擎逐字符发送
STEP_TEXT = "text"
#: Step 类型：一个按键，可带修饰键、可重复
STEP_KEY = "key"
#: Step 类型：纯等待，不产生任何按键
STEP_WAIT = "wait"


@dataclass(frozen=True)
class Stroke:
    """一次击键动作。"""

    kind: str  # CHAR 或 ENTER
    char: str = ""

    @property
    def is_enter(self) -> bool:
        return self.kind == ENTER


@dataclass(frozen=True)
class Step:
    """程序里的一步动作；只有 :attr:`kind` 决定语义。

    * ``text``：``text`` 是要输入的字符。引擎一律逐字符发送，即使这里放了
      多个字符，也不会一次性投递整段文本。
    * ``key``：``vk`` 是主键，``mods`` 是同时按住的修饰键，``repeat`` 是重复次数。
    * ``wait``：``seconds`` 是等待秒数，不产生任何按键，只占一个进度。

    其余字段在对应类型下保持默认值即可，用 :func:`text_step` / :func:`key_step` /
    :func:`wait_step` 构造比直接填字段更不容易出错。
    """

    kind: str
    text: str = ""
    vk: int = 0
    mods: tuple[int, ...] = ()
    repeat: int = 1
    seconds: float = 0.0

    @property
    def action_count(self) -> int:
        """这一步算多少个「动作」。

        进度、断点与规模保护都以动作为单位：文本按字符数算，按键按重复次数算，
        等待本身占一个动作（否则它会让进度条停在原地）。
        """
        if self.kind == STEP_TEXT:
            return len(self.text)
        if self.kind == STEP_KEY:
            return self.repeat
        if self.kind == STEP_WAIT:
            return 1
        raise ValueError(f"未知的 Step 类型：{self.kind!r}")


def text_step(text: str) -> Step:
    """构造一个文本 Step；引擎会逐字符发送。"""
    return Step(STEP_TEXT, text=text)


def key_step(vk: int, mods: Sequence[int] = (), repeat: int = 1) -> Step:
    """构造一个按键 Step；``mods`` 会归一化成元组，便于比较与缓存。"""
    return Step(STEP_KEY, vk=vk, mods=tuple(mods), repeat=repeat)


def wait_step(seconds: float) -> Step:
    """构造一个等待 Step；不发送任何按键。"""
    return Step(STEP_WAIT, seconds=seconds)


@dataclass(frozen=True)
class TypingJob:
    """一次录入任务的全部参数（时间单位为秒）。"""

    text: str
    char_delay: float = DEFAULT_CHAR_DELAY_MS / 1000
    enter_delay: float = DEFAULT_ENTER_DELAY_MS / 1000
    repeat: int = DEFAULT_REPEAT
    countdown: int = DEFAULT_COUNTDOWN_SECONDS
    bypass_ime: bool = True
    #: 是否锁定开始时的目标窗口；为真且提供了 probe 时，焦点漂移会自动暂停
    lock_target: bool = True


# ------------------------------------------------------------------ 逐行模式
#: 行尾动作：不追加任何按键
LINE_ACTION_NONE = "none"


@dataclass(frozen=True)
class LineWarning:
    """逐行模式的解析提示：行号（1 基）+ 该行内的原始 warning。"""

    line: int
    warning: ParseWarning


@dataclass(frozen=True)
class LineProgram:
    """逐行模式展开出来的程序。

    ``line_starts`` 是每行第一个动作的 0 基下标，长度等于处理过的行数；
    引擎据此在开始时回调 ``on_line``。行与行之间可能有空行被跳过，因此
    ``line_starts`` 里的行号与原始文本行号不一定相同，``warnings`` 保留原行号。
    """

    steps: list[Step]
    line_starts: tuple[int, ...]
    line_count: int
    warnings: list[LineWarning]

    @property
    def action_count(self) -> int:
        return count_steps(self.steps)


def build_line_program(
    lines: str | Iterable[str],
    per_line_action: str = LINE_ACTION_NONE,
    *,
    skip_blank: bool = True,
    skip_comment: bool = True,
    line_wait_ms: int = 0,
    act_on_last: bool = False,
) -> LineProgram:
    """把多行文本展开成逐行程序：每行内容 + 行尾动作 + 行间等待。

    * ``lines`` 可以是整段文本（内部 ``splitlines``）或已切好的行列表。
    * 默认跳过空行与 ``#`` 开头的行；两个开关都可以关掉。
    * 每行先用 :func:`keyboard_typer.script.parse_script` 解析按键标记（行模式
      不关闭按键语法），再按需追加行尾动作：``none`` / 键名（``enter``、``tab``、
      ``F5``、中文别名如 ``回车`` 均可）。
    * 不在最后一行的动作之后插入 ``line_wait_ms`` 的等待；``act_on_last`` 控制
      最后一行是否也执行行尾动作（默认不执行，避免多出一个空行）。
    """
    from .script import CHINESE_ALIASES, parse_script

    action_step = _line_action_step(per_line_action, CHINESE_ALIASES)
    wait_seconds = max(0, line_wait_ms) / 1000

    kept: list[tuple[int, str]] = []
    for number, body in enumerate(_split_lines(lines), start=1):
        if skip_blank and not body.strip():
            continue
        if skip_comment and body.lstrip().startswith("#"):
            continue
        kept.append((number, body))

    steps: list[Step] = []
    line_starts: list[int] = []
    warnings: list[LineWarning] = []
    for position, (number, body) in enumerate(kept):
        line_starts.append(len(steps))
        parsed = parse_script(body)
        steps.extend(parsed.steps)
        warnings.extend(LineWarning(number, item) for item in parsed.warnings)

        is_last = position + 1 == len(kept)
        if action_step is not None and (act_on_last or not is_last):
            steps.append(action_step)
        if not is_last and wait_seconds > 0:
            steps.append(wait_step(wait_seconds))

    return LineProgram(
        steps=steps,
        line_starts=tuple(line_starts),
        line_count=len(kept),
        warnings=warnings,
    )


def _split_lines(lines: str | Iterable[str]) -> list[str]:
    """统一成「一行一个字符串」：文本走 splitlines，列表只去掉行尾换行。"""
    if isinstance(lines, str):
        return lines.splitlines()
    return [str(line).rstrip("\r\n") for line in lines]


def _line_action_step(action: str, chinese_aliases: Mapping[str, str]) -> Step | None:
    """把行尾动作解析成一个按键 Step；``none`` / 空 / 「无」表示不追加。"""
    text = str(action).strip()
    if not text or text.lower() == LINE_ACTION_NONE or text == "无":
        return None
    alias = chinese_aliases.get("".join(text.split()))
    vk = keymap.resolve(alias or text)
    if vk is None:
        raise ValueError(f"未知的逐行动作：{action!r}")
    return key_step(vk)


# ------------------------------------------------------------------ 文本展开
def normalized_text(text: str) -> str:
    """把 ``\\r\\n`` / ``\\r`` 统一成 ``\\n``。

    击键展开、总数计算、断点续录的下标都基于归一化后的文本，集中到这里可以
    避免各处各写一遍 ``replace`` 而出现不一致。
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


def iter_program(text: str, repeat: int = 1) -> Iterator[Step]:
    """惰性产出 Step 程序，规则与 :func:`build_program` 相同。

    引擎按这个迭代器执行：内存只与文本长度相关，与 ``repeat`` 无关，
    因此「重复 9999 次」不会把整个程序展开成几百万个对象。

    轮次之间的分隔回车只在正文不以换行结尾时补，避免多出空行。
    """
    normalized = normalized_text(text)
    if not normalized:
        return
    separator = not normalized.endswith("\n")
    for round_index in range(max(1, repeat)):
        if round_index and separator:
            yield key_step(VK_RETURN)
        for char in normalized:
            yield key_step(VK_RETURN) if char == "\n" else text_step(char)


def count_steps(program: Iterable[Step]) -> int:
    """统计程序会产生多少个动作（``wait`` 也算 1 个）。

    与逐条执行共用 :attr:`Step.action_count`，不会出现「总数的算法和执行的
    不是一套」；预览面板与解析结果也用它。
    """
    return sum(step.action_count for step in program)


def iter_repeated(
    steps: Sequence[Step],
    repeat: int = 1,
    *,
    ends_with_newline: bool = False,
) -> Iterator[Step]:
    """把一组「单轮」Step 按重复次数展开，轮次之间补一个分隔回车。

    与 :func:`iter_program` 的分工：那个从正文逐字符流式生成；这个接收已经解析
    好的单轮程序（可能含按键与等待），重复轮次直接复用同一批 Step。
    """
    if not steps:
        return
    for round_index in range(max(1, repeat)):
        if round_index and not ends_with_newline:
            yield key_step(VK_RETURN)
        yield from steps


def count_repeated(
    steps: Sequence[Step],
    repeat: int = 1,
    *,
    ends_with_newline: bool = False,
) -> int:
    """统计 :func:`iter_repeated` 会产出多少个动作，不展开轮次。

    复杂度只与单轮长度有关：按展开后的序列去数的话，20 万字 × 9999 次会先卡上
    十几分钟，等于把「任务过大」的拦截变成假死。
    """
    per_round = count_steps(steps)
    if per_round == 0:
        return 0
    repeat = max(1, repeat)
    separators = 0 if ends_with_newline or repeat <= 1 else repeat - 1
    return per_round * repeat + separators


def build_program(text: str, repeat: int = 1, parse_keys: bool = False) -> list[Step]:
    """把正文展开成 Step 程序，行为与 :func:`keyboard_typer.engine.build_strokes` 等价。

    ``parse_keys=False`` 时不做任何解析：每个字符一个 ``text`` Step、换行一个
    ``key`` Step（``VK_RETURN``），重复录入之间补一个分隔回车，正文本身以换行
    结尾时不补——与 ``build_strokes`` 完全同一套规则。

    ``parse_keys=True`` 时交给 :func:`keyboard_typer.script.parse_script`：解析只做
    一次，再按重复次数展开。它只返回程序、不返回 warnings——需要在界面上提示
    用户时，请直接调用 ``parse_script``。
    """
    if not parse_keys:
        return list(iter_program(text, repeat))

    # 延迟导入：script 依赖本模块，模块级导入会形成循环
    from .script import parse_script

    return list(
        iter_repeated(
            parse_script(text).steps,
            repeat,
            ends_with_newline=normalized_text(text).endswith("\n"),
        )
    )

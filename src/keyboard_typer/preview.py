"""击键预览：把解析结果整理成可展示的数据，并弹出只读面板。

分成两层：

* :func:`build_preview` / :func:`format_step` 是纯函数，不碰 tkinter，可以在任何
  平台单测；截断、warning 汇总、预计耗时都在这里定稿。
* :func:`show_preview` 才需要 tkinter，因此把它放在函数内部延迟导入——没装
  tkinter 的环境（例如 CI 的 Ubuntu）仍然可以导入本模块测纯函数。

面板只读、不发送任何按键；它展示的是「如果现在开始，会按什么顺序输入」。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import keymap
from .constants import COLOR_COUNTDOWN, COLOR_FOOTER, COLOR_HINT, FONT_MONO, FONT_UI
from .engine import estimate_program_seconds
from .model import (
    STEP_KEY,
    STEP_TEXT,
    STEP_WAIT,
    LineWarning,
    Step,
    count_repeated,
    iter_repeated,
)
from .script import ParseResult, ParseWarning

if TYPE_CHECKING:  # 只给类型标注用；运行时不导入，避免无 tkinter 的环境导入失败
    import tkinter as tk

#: 面板最多列出多少个动作（以「片段」为最小单位，最后一行可能略超）
PREVIEW_ACTION_LIMIT = 300
#: 面板最多列出多少条 warning，其余只报数量
PREVIEW_WARNING_LIMIT = 50
#: 文本片段最多显示多少个字符
_PREVIEW_TEXT_CHARS = 40

PREVIEW_TITLE = "击键预览"
PREVIEW_GEOMETRY = "640x540"
PREVIEW_MIN_SIZE = (460, 360)


@dataclass(frozen=True)
class PreviewRow:
    """面板里的一行：一个 Step（文本片段 / 按键 / 等待）。"""

    kind: str
    label: str
    actions: int


@dataclass(frozen=True)
class PreviewData:
    """面板需要的全部数据；由 :func:`build_preview` 一次算好。"""

    rows: tuple[PreviewRow, ...]
    total_actions: int
    shown_actions: int
    truncated: bool
    estimated_seconds: float
    warnings: tuple[str, ...]
    warning_count: int
    warning_overflow: int
    note: str = ""

    @property
    def summary(self) -> str:
        """面板顶部的一行摘要。"""
        return f"共 {self.total_actions:,} 个动作 · 预计 {format_duration(self.estimated_seconds)}"


def build_preview(
    result: ParseResult,
    *,
    repeat: int = 1,
    ends_with_newline: bool = False,
    char_delay: float,
    enter_delay: float,
    action_limit: int = PREVIEW_ACTION_LIMIT,
    warning_limit: int = PREVIEW_WARNING_LIMIT,
    note: str = "",
) -> PreviewData:
    """把 :func:`keyboard_typer.script.parse_script` 的结果整理成面板数据。"""
    return build_preview_for_steps(
        result.steps,
        warnings=[format_warning(item) for item in result.warnings],
        repeat=repeat,
        ends_with_newline=ends_with_newline,
        char_delay=char_delay,
        enter_delay=enter_delay,
        action_limit=action_limit,
        warning_limit=warning_limit,
        note=note,
    )


def build_preview_for_steps(
    steps: Sequence[Step],
    *,
    warnings: Sequence[str] = (),
    repeat: int = 1,
    ends_with_newline: bool = False,
    char_delay: float,
    enter_delay: float,
    action_limit: int = PREVIEW_ACTION_LIMIT,
    warning_limit: int = PREVIEW_WARNING_LIMIT,
    note: str = "",
) -> PreviewData:
    """把一个现成的 Step 程序整理成面板数据（纯函数）。

    逐行模式直接用它：行尾动作与行间等待已经包含在 ``steps`` 里，预览看到的
    就是实际会执行的动作。行以 Step 为最小单位：一个合并的长文本片段算一行，
    但它的字符数仍计入 ``shown_actions``，所以最后一行可能略微超过
    ``action_limit``——这比把文本从中间切开、让人误以为那是一段独立内容要好。
    """
    rows: list[PreviewRow] = []
    shown = 0
    if action_limit > 0:
        for step in iter_repeated(steps, repeat, ends_with_newline=ends_with_newline):
            count = step.action_count
            rows.append(PreviewRow(step.kind, format_step(step), count))
            shown += count
            if shown >= action_limit:
                break

    total = count_repeated(steps, repeat, ends_with_newline=ends_with_newline)
    shown_warnings = tuple(warnings[:warning_limit])

    return PreviewData(
        rows=tuple(rows),
        total_actions=total,
        shown_actions=min(shown, total),
        truncated=shown < total,
        estimated_seconds=estimate_program_seconds(
            steps,
            char_delay,
            enter_delay,
            repeat,
            ends_with_newline=ends_with_newline,
        ),
        warnings=shown_warnings,
        warning_count=len(warnings),
        warning_overflow=max(0, len(warnings) - len(shown_warnings)),
        note=note,
    )


def format_step(step: Step) -> str:
    """把一步写成面板里的一行文案。"""
    if step.kind == STEP_TEXT:
        return f'"{_visible(step.text)}"'
    if step.kind == STEP_KEY:
        parts = [_key_name(vk) for vk in step.mods]
        parts.append(_key_name(step.vk))
        label = " + ".join(parts)
        if step.repeat > 1:
            label += f" × {step.repeat}"
        return label
    if step.kind == STEP_WAIT:
        milliseconds = max(0.0, step.seconds) * 1000
        return f"等待 {round(milliseconds, 3):g} 毫秒"
    return step.kind


def format_warning(warning: ParseWarning) -> str:
    """warning 的展示文案：位置从 1 开始数，符合「第几个字符」的直觉。"""
    return f"第 {warning.position + 1} 个字符：{warning.message}"


def format_line_warning(item: LineWarning) -> str:
    """逐行模式的 warning：行号比字符下标更好定位。"""
    return f"第 {item.line} 行：{item.warning.message}"


def format_duration(seconds: float) -> str:
    """把秒数写成用户看得懂的时间长度。"""
    total = int(round(max(0.0, seconds)))
    if total <= 0:
        return "0 秒"
    hours, rest = divmod(total, 3600)
    minutes, sec = divmod(rest, 60)
    if hours:
        return f"{hours} 小时 {minutes} 分"
    if minutes:
        return f"{minutes} 分 {sec} 秒"
    return f"{sec} 秒"


def _key_name(vk: int) -> str:
    """键码 → 键名；表里没有的键退化成十六进制，至少能定位。"""
    return keymap.display(vk) or f"VK 0x{vk:02X}"


def _visible(text: str) -> str:
    """把控制字符转义并截断，避免一行被一个长片段撑爆。"""
    shown = (
        text[:_PREVIEW_TEXT_CHARS].replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
    )
    if len(text) > _PREVIEW_TEXT_CHARS:
        shown += f"…（共 {len(text):,} 字）"
    return shown


def show_preview(parent: tk.Misc, data: PreviewData) -> tk.Toplevel:
    """弹出只读预览面板；返回窗口对象，方便测试或调用方关闭。"""
    import tkinter as tk
    from tkinter import ttk

    window = tk.Toplevel(parent)
    window.title(PREVIEW_TITLE)
    window.geometry(PREVIEW_GEOMETRY)
    window.minsize(*PREVIEW_MIN_SIZE)
    window.transient(parent)

    tk.Label(window, text=data.summary, font=FONT_UI).pack(
        side="top", anchor="w", padx=12, pady=(10, 2)
    )
    if data.truncated:
        tk.Label(
            window,
            text=(
                f"只显示前 {data.shown_actions:,} 个动作（共 {data.total_actions:,} 个），"
                "其余内容请开始录入后查看。"
            ),
            font=FONT_UI,
            fg=COLOR_HINT,
        ).pack(side="top", anchor="w", padx=12)
    if data.note:
        tk.Label(window, text=data.note, font=FONT_UI, fg=COLOR_COUNTDOWN, justify="left").pack(
            side="top", anchor="w", padx=12, pady=(2, 0)
        )

    rows_box, rows_text = _text_area(window, height=14)
    rows_box.pack(side="top", fill="both", expand=True, padx=12, pady=(6, 4))
    _fill_readonly(rows_text, _row_lines(data))

    if data.warning_count:
        tk.Label(
            window,
            text=f"标记提示（共 {data.warning_count} 条）",
            font=FONT_UI,
            fg=COLOR_COUNTDOWN,
        ).pack(side="top", anchor="w", padx=12, pady=(4, 0))
        warning_box, warning_text = _text_area(window, height=5)
        warning_box.pack(side="top", fill="x", padx=12, pady=(2, 0))
        _fill_readonly(warning_text, _warning_lines(data))

    tk.Label(
        window,
        text="预览不会发送任何按键；Esc 关闭",
        font=FONT_UI,
        fg=COLOR_FOOTER,
    ).pack(side="bottom", anchor="w", padx=12, pady=(2, 0))
    ttk.Button(window, text="关闭", command=window.destroy).pack(
        side="bottom", anchor="e", padx=12, pady=(6, 8)
    )

    window.bind("<Escape>", lambda _event: window.destroy())
    window.focus_set()
    return window


def _text_area(parent: tk.Misc, *, height: int) -> tuple[tk.Frame, tk.Text]:
    """带纵向滚动条的只读文本区。"""
    import tkinter as tk
    from tkinter import ttk

    frame = tk.Frame(parent)
    text = tk.Text(frame, font=FONT_MONO, wrap="word", height=height)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    return frame, text


def _row_lines(data: PreviewData) -> list[str]:
    if not data.rows:
        return ["（没有可执行的动作）"]
    return [f"{index:>4}. {row.label}" for index, row in enumerate(data.rows, 1)]


def _warning_lines(data: PreviewData) -> list[str]:
    lines = [f"· {item}" for item in data.warnings]
    if data.warning_overflow:
        lines.append(f"· 还有 {data.warning_overflow} 条未显示")
    return lines


def _fill_readonly(widget: tk.Text, lines: list[str]) -> None:
    """填入内容后切回只读；用 disabled 而不是屏蔽事件，选中复制仍然可用。"""
    widget.delete("1.0", "end")
    widget.insert("1.0", "\n".join(lines))
    widget.configure(state="disabled")

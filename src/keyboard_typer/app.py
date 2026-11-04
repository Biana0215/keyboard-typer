"""主窗口：装配界面、编排事件、把后台线程回调切回 Tk 主线程。

界面层是唯一允许直接使用 tkinter 的地方；所有业务判断都在
:mod:`keyboard_typer.engine` 与 :mod:`keyboard_typer.settings` 里。
"""

from __future__ import annotations

import contextlib
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from . import __version__
from .backend import KeyboardBackend, WindowProbe, create_backend
from .constants import (
    APP_AUTHOR,
    APP_COPYRIGHT_YEAR,
    APP_DISPLAY_NAME,
    CHAR_DELAY_RANGE_MS,
    CLEAR_CONFIRM_CHARS,
    COLOR_COUNTDOWN,
    COLOR_FOOTER,
    COLOR_HINT,
    COLOR_STATUS,
    COUNTDOWN_RANGE,
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    ENTER_DELAY_RANGE_MS,
    ESTIMATE_DEBOUNCE_MS,
    FONT_COUNTDOWN,
    FONT_FOOTER,
    FONT_MONO,
    FONT_UI,
    HOTKEY_POLL_INTERVAL_MS,
    MAX_INPUT_CHARS,
    MAX_STROKES,
    PUMP_INTERVAL_MS,
    REPEAT_RANGE,
    VK_ESCAPE,
    VK_F6,
    VK_F7,
    WINDOW_MIN_SIZE,
    WINDOW_SIZE,
)
from .engine import (
    EngineCallbacks,
    TypingEngine,
    TypingState,
    count_strokes,
    estimate_seconds,
    normalized_text,
)
from .hotkeys import HotkeyBinding, HotkeyMonitor
from .pump import EventPump
from .settings import ResumePoint, TypingSettings
from .widgets import ContextText

INFO_TEXT = (
    "使用说明：\n"
    "1. 在下方文本框粘贴要录入的内容（支持右键粘贴或 Ctrl+V）\n"
    "2. 点击「开始录入」，在参数区设定的倒计时内切换到目标输入框并点好光标\n"
    "3. 倒计时结束后程序自动逐字输入\n"
    "勾选「绕过输入法」可避免中文输入法拦截英文（默认开启）\n"
    "快捷键：F6 开始 / F7 暂停-继续 / ESC 停止"
)

#: 空闲时停在倒计时位置上的提示，避免该行塌陷造成界面留白
IDLE_HINT = "倒计时结束后自动开始 · 请提前切到目标窗口"

# ---------------------------------------------------------------- 事件泵键名
#: 与 :class:`EngineCallbacks` 的回调一一对应；worker 只投递，主线程分发
EVENT_STATE = "state"
EVENT_COUNTDOWN = "countdown"
EVENT_PROGRESS = "progress"
EVENT_ERROR = "error"
EVENT_TARGET_LOST = "target_lost"
EVENT_PRIVILEGE_BLOCKED = "privilege_blocked"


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


class KeyboardTyperApp:
    """主窗口控制器。"""

    def __init__(self, root: tk.Tk, backend: KeyboardBackend | None = None) -> None:
        self.root = root
        self.backend = backend or create_backend()
        # worker 线程只往泵里投事件，控件一律在主线程的 drain 里改
        self._pump = EventPump(self._dispatch_event)
        self._handlers: dict[str, Callable[..., None]] = {
            EVENT_STATE: self._on_state,
            EVENT_COUNTDOWN: self._on_countdown,
            EVENT_PROGRESS: self._on_progress,
            EVENT_ERROR: self._on_error,
            EVENT_TARGET_LOST: self._on_target_lost,
            EVENT_PRIVILEGE_BLOCKED: self._on_privilege_blocked,
        }
        self._pump_job: str | None = None
        self._estimate_job: str | None = None
        # 后端同时实现了窗口查询才启用锁定；否则行为与没有这个功能时一致
        probe = self.backend if isinstance(self.backend, WindowProbe) else None
        self.engine = TypingEngine(
            self.backend,
            EngineCallbacks(
                on_state=self._enqueue(EVENT_STATE),
                on_countdown=self._enqueue(EVENT_COUNTDOWN),
                # 进度是最高频的事件：两次 drain 之间只保留最新一条
                on_progress=self._enqueue(EVENT_PROGRESS, latest_only=True),
                on_error=self._enqueue(EVENT_ERROR),
                on_target_lost=self._enqueue(EVENT_TARGET_LOST),
                on_privilege_blocked=self._enqueue(EVENT_PRIVILEGE_BLOCKED),
            ),
            probe=probe,
        )
        self.hotkeys = HotkeyMonitor(
            self.backend.is_key_down,
            [
                HotkeyBinding(VK_F6, "F6", self._start_from_hotkey),
                HotkeyBinding(VK_F7, "F7", self.toggle_pause),
                HotkeyBinding(VK_ESCAPE, "Esc", self.stop_typing),
            ],
        )
        self._hotkey_errors = 0
        # 上一次任务的快照：只有正文、参数都没变，才允许按断点续录
        self._job_text = ""
        self._job_settings: TypingSettings | None = None
        self._job_total = 0
        self._job_seconds = 0.0
        self._resume_point: ResumePoint | None = None
        self._build_ui()
        self._refresh_estimate()
        self._poll_hotkeys()
        self._schedule_pump()

    # ------------------------------------------------------------------ 界面
    def _build_ui(self) -> None:
        self.root.title(f"{APP_DISPLAY_NAME} v{__version__}")
        self.root.geometry("{}x{}".format(*WINDOW_SIZE))
        self.root.minsize(*WINDOW_MIN_SIZE)
        self.root.resizable(True, True)

        tk.Label(
            self.root,
            text=INFO_TEXT,
            justify="left",
            font=FONT_UI,
            fg=COLOR_HINT,
        ).pack(side="top", anchor="w", padx=12, pady=(10, 4))

        # ---- 参数区
        params = tk.Frame(self.root)
        params.pack(side="top", fill="x", padx=12, pady=4)

        tk.Label(params, text="每字间隔(ms):", font=FONT_UI).grid(row=0, column=0, padx=(0, 4))
        self.delay_var = tk.StringVar(value=str(DEFAULT_CHAR_DELAY_MS))
        ttk.Spinbox(
            params,
            from_=CHAR_DELAY_RANGE_MS[0],
            to=CHAR_DELAY_RANGE_MS[1],
            increment=10,
            textvariable=self.delay_var,
            width=6,
        ).grid(row=0, column=1, padx=(0, 16))

        tk.Label(params, text="回车间隔(ms):", font=FONT_UI).grid(row=0, column=2, padx=(0, 4))
        self.enter_delay_var = tk.StringVar(value=str(DEFAULT_ENTER_DELAY_MS))
        ttk.Spinbox(
            params,
            from_=ENTER_DELAY_RANGE_MS[0],
            to=ENTER_DELAY_RANGE_MS[1],
            increment=10,
            textvariable=self.enter_delay_var,
            width=6,
        ).grid(row=0, column=3, padx=(0, 16))

        tk.Label(params, text="重复次数:", font=FONT_UI).grid(row=0, column=4, padx=(0, 4))
        self.repeat_var = tk.StringVar(value=str(DEFAULT_REPEAT))
        ttk.Spinbox(
            params,
            from_=REPEAT_RANGE[0],
            to=REPEAT_RANGE[1],
            increment=1,
            textvariable=self.repeat_var,
            width=6,
        ).grid(row=0, column=5, padx=(0, 16))

        tk.Label(params, text="倒计时(秒):", font=FONT_UI).grid(row=0, column=6, padx=(0, 4))
        # 注意：显示倒计时提示的是下面的 countdown_var，这里是「秒数」参数
        self.countdown_seconds_var = tk.StringVar(value=str(DEFAULT_COUNTDOWN_SECONDS))
        ttk.Spinbox(
            params,
            from_=COUNTDOWN_RANGE[0],
            to=COUNTDOWN_RANGE[1],
            increment=1,
            textvariable=self.countdown_seconds_var,
            width=4,
        ).grid(row=0, column=7)

        self.bypass_ime_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            params,
            text="绕过输入法(避免中文输入法拦截英文)",
            variable=self.bypass_ime_var,
        ).grid(row=1, column=0, columnspan=8, pady=(4, 0), sticky="w")

        self.lock_target_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            params,
            text="锁定目标窗口（推荐）",
            variable=self.lock_target_var,
        ).grid(row=2, column=0, columnspan=8, pady=(4, 0), sticky="w")

        # 字数与预计耗时：正文或参数变化时防抖刷新（见 _schedule_estimate）
        self.estimate_var = tk.StringVar(value="")
        tk.Label(params, textvariable=self.estimate_var, font=FONT_UI, fg=COLOR_HINT).grid(
            row=3, column=0, columnspan=8, pady=(4, 0), sticky="w"
        )

        # 参数一变，上次的断点就不再可信（锁定开关不影响击键序列，不参与判定）
        for var in (
            self.delay_var,
            self.enter_delay_var,
            self.repeat_var,
            self.countdown_seconds_var,
            self.bypass_ime_var,
        ):
            var.trace_add("write", self._on_param_changed)

        # ---- 倒计时 / 提示：用固定高度的容器占位，切换字号时不会推动下方按钮
        countdown_holder = tk.Frame(self.root, height=40)
        countdown_holder.pack(side="top", fill="x", pady=(2, 0))
        countdown_holder.pack_propagate(False)
        self.countdown_var = tk.StringVar(value=IDLE_HINT)
        self.countdown_label = tk.Label(
            countdown_holder,
            textvariable=self.countdown_var,
            font=FONT_UI,
            fg=COLOR_HINT,
        )
        self.countdown_label.pack(expand=True)

        # ---- 按钮区
        buttons = tk.Frame(self.root)
        buttons.pack(side="top", fill="x", padx=12, pady=(4, 4))

        self.start_btn = ttk.Button(buttons, text="开始录入 (F6)", command=self.start_typing)
        self.start_btn.pack(side="left", padx=(0, 8))

        self.pause_btn = ttk.Button(
            buttons,
            text="暂停 (F7)",
            command=self.toggle_pause,
            state="disabled",
        )
        self.pause_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(
            buttons, text="停止 (ESC)", command=self.stop_typing, state="disabled"
        )
        self.stop_btn.pack(side="left", padx=(0, 8))

        self.clear_btn = ttk.Button(buttons, text="清空文本", command=self.clear_text)
        self.clear_btn.pack(side="left", padx=(0, 8))

        self.status_var = tk.StringVar(value="就绪")
        tk.Label(buttons, textvariable=self.status_var, font=FONT_UI, fg=COLOR_STATUS).pack(
            side="right"
        )

        # ---- 断点续录：只在有断点时显示，平时不占高度
        self.resume_frame = tk.Frame(self.root)
        self.resume_frame.pack(side="top", fill="x", padx=12)
        self.resume_btn = ttk.Button(self.resume_frame, text="", command=self.resume_typing)

        # ---- 页脚（固定在文本框上方，始终可见）
        tk.Label(
            self.root,
            text=(
                f"© {APP_COPYRIGHT_YEAR} {APP_AUTHOR} · 以 MIT 许可证开源 · "
                "请仅在你有权操作的窗口中使用"
            ),
            font=FONT_FOOTER,
            fg=COLOR_FOOTER,
        ).pack(side="top", fill="x", padx=12, pady=(2, 2))

        # ---- 文本框（最后 pack，expand 占满剩余空间）
        text_frame = tk.Frame(self.root)
        text_frame.pack(side="top", fill="both", expand=True, padx=12, pady=(4, 10))
        self.text = ContextText(text_frame, font=FONT_MONO, wrap="none", undo=True)
        scroll_y = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        scroll_x = ttk.Scrollbar(text_frame, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.text.pack(fill="both", expand=True)
        # 正文一改，上次的断点就作废（在运行中修改也会让停止后的断点对不上）
        self.text.bind("<<Modified>>", self._on_text_modified)
        self.text.focus_set()

    # -------------------------------------------------------------- 用户动作
    def start_typing(self, *, from_hotkey: bool = False) -> None:
        """开始录入。

        ``from_hotkey`` 为真时不会在主窗口不在前台的情况下弹模态框——否则
        F6 会把用户已经切好的目标窗口顶掉。
        """
        if self.engine.is_active:
            # 按钮在运行中是禁用的，只有热键会走到这里——给一句反馈，别静默吞掉
            self._hint("正在录入中", "当前任务还在运行，按 ESC 停止后才好重新开始")
            return
        content = self.text.get("1.0", "end-1c")
        if content == "":
            if self._modal_allowed(from_hotkey):
                messagebox.showinfo("提示", "请先在文本框中粘贴要录入的内容。", parent=self.root)
            else:
                self._hint("文本为空，未开始", "快捷键开始需要先在文本框中粘贴要录入的内容")
            return

        chars = len(normalized_text(content))
        if chars > MAX_INPUT_CHARS:
            if self._modal_allowed(from_hotkey):
                messagebox.showerror(
                    "内容过长",
                    f"正文共 {chars:,} 字，超过单次录入上限 {MAX_INPUT_CHARS:,} 字。\n\n"
                    "请拆分文本后分多次录入。",
                    parent=self.root,
                )
            else:
                self._hint(
                    "内容过长，未开始",
                    f"正文 {chars:,} 字，超过上限 {MAX_INPUT_CHARS:,} 字，请拆分后再录入",
                )
            return

        settings = self._read_settings()
        total = count_strokes(content, settings.repeat)
        confirmed = False
        if total > MAX_STROKES:
            if not self._modal_allowed(from_hotkey):
                self._hint(
                    "任务过大，未开始",
                    f"预计 {total:,} 次击键，请切回主窗口确认后再开始",
                )
                return
            confirmed = messagebox.askyesno(
                "任务规模很大",
                f"正文 {chars:,} 字 × 重复 {settings.repeat} 次，预计 {total:,} 次击键。\n\n"
                f"这已超过单次建议上限 {MAX_STROKES:,} 次，耗时可能极长，"
                "中途停止后已输入的内容无法撤回。\n\n仍要继续吗？",
                parent=self.root,
            )
            if not confirmed:
                return

        if not self._start_job(content, settings, total, confirmed=confirmed):
            self._report_busy(from_hotkey)

    def _start_from_hotkey(self) -> None:
        """F6 的入口：与按钮共用逻辑，但不抢前台。"""
        self.start_typing(from_hotkey=True)

    def resume_typing(self) -> None:
        """按断点继续；正文或参数变过就从开头重来。"""
        point = self._resume_point
        if point is None or self.engine.is_active:
            return
        content = self.text.get("1.0", "end-1c")
        settings = self._read_settings()
        if not point.matches(content, settings):
            messagebox.showinfo(
                "提示",
                "正文或参数已经改过，无法从上次的断点继续，将从开头重新录入。",
                parent=self.root,
            )
            self.start_typing()
            return
        if not self._start_job(content, settings, point.total, offset=point.offset):
            self._report_busy(from_hotkey=False)

    def toggle_pause(self) -> None:
        self.engine.toggle_pause()

    def stop_typing(self) -> None:
        self.engine.stop()

    def clear_text(self) -> None:
        content = self.text.get("1.0", "end-1c")
        if len(content) > CLEAR_CONFIRM_CHARS and not messagebox.askyesno(
            "清空文本",
            f"文本框里有 {len(content):,} 个字符，确定全部清空吗？",
            parent=self.root,
        ):
            return
        self.text.delete("1.0", "end")

    # -------------------------------------------------------------- 提示与只读
    def _modal_allowed(self, from_hotkey: bool) -> bool:
        """热键触发时，只有主窗口确实在前台才允许弹模态框。"""
        return not from_hotkey or self.root.focus_displayof() is not None

    def _hint(self, brief: str, detail: str) -> None:
        """不弹框的提示：状态栏一句话 + 倒计时行一句说明。"""
        self.status_var.set(brief)
        self.countdown_label.config(font=FONT_UI, fg=COLOR_COUNTDOWN)
        self.countdown_var.set(detail)

    def _set_editing_enabled(self, enabled: bool) -> None:
        """运行中锁住源文本，避免录到一半被改动或清空。"""
        self.text.set_readonly(not enabled)
        self.clear_btn.config(state="normal" if enabled else "disabled")

    def _report_busy(self, from_hotkey: bool) -> None:
        if self._modal_allowed(from_hotkey):
            messagebox.showwarning("提示", "录入引擎正忙，请稍后再试。", parent=self.root)
        else:
            self._hint("引擎正忙，未开始", "上一次录入还没完全停下来，请稍后再按 F6")

    # -------------------------------------------------------------- 断点续录
    def _read_settings(self) -> TypingSettings:
        return TypingSettings.from_strings(
            self.delay_var.get(),
            self.enter_delay_var.get(),
            self.repeat_var.get(),
            bypass_ime=bool(self.bypass_ime_var.get()),
            countdown=self.countdown_seconds_var.get(),
        )

    def _start_job(
        self,
        content: str,
        settings: TypingSettings,
        total: int,
        *,
        offset: int = 0,
        confirmed: bool = False,
    ) -> bool:
        """启动一轮录入；成功后才记下任务快照并清掉旧断点。

        失败只返回 ``False``，由调用方决定怎么提示（热键路径不能弹模态框）。
        """
        job = settings.to_job(content, lock_target=bool(self.lock_target_var.get()))
        if not self.engine.start(job, offset=offset, confirmed=confirmed):
            return False
        self._job_text = content
        self._job_settings = settings
        self._job_total = total
        # 剩余时间按「总耗时 × 剩余比例」线性折算，drain 里就不必再扫一遍正文
        self._job_seconds = estimate_seconds(
            content,
            settings.repeat,
            settings.char_delay_ms / 1000,
            settings.enter_delay_ms / 1000,
        )
        self._clear_resume_point()
        return True

    def _remember_resume_point(self) -> None:
        offset = self.engine.resume_offset
        if self._job_settings is None or not 0 < offset < self._job_total:
            self._clear_resume_point()
            return
        self._resume_point = ResumePoint(
            text=self._job_text,
            settings=self._job_settings,
            offset=offset,
            total=self._job_total,
        )
        self.resume_btn.config(text=f"从第 {offset + 1} 个击键继续（共 {self._job_total}）")
        self.resume_btn.pack(side="left")

    def _clear_resume_point(self) -> None:
        self._resume_point = None
        self.resume_btn.pack_forget()

    def _invalidate_resume(self) -> None:
        """正文或参数变了：之前记下的断点作废。"""
        if self._resume_point is not None:
            self._clear_resume_point()

    def _on_text_modified(self, _event: object = None) -> None:
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)  # 重新布防，否则只触发一次
        self._invalidate_resume()
        self._schedule_estimate()

    def _on_param_changed(self, *_args: object) -> None:
        self._invalidate_resume()
        self._schedule_estimate()

    # ------------------------------------------------------ 字数与预计耗时
    def _schedule_estimate(self) -> None:
        """正文或参数变了：防抖后重算，避免每敲一个字都扫一遍全文。"""
        if self._estimate_job is not None:
            with contextlib.suppress(tk.TclError):
                self.root.after_cancel(self._estimate_job)
        self._estimate_job = self.root.after(ESTIMATE_DEBOUNCE_MS, self._refresh_estimate)

    def _refresh_estimate(self) -> None:
        self._estimate_job = None
        self.estimate_var.set(self._estimate_summary(self.text.get("1.0", "end-1c")))

    def _estimate_summary(self, content: str) -> str:
        """一行统计：字数（含重复次数）+ 预计耗时。"""
        chars = len(normalized_text(content))
        settings = self._read_settings()
        seconds = estimate_seconds(
            content,
            settings.repeat,
            settings.char_delay_ms / 1000,
            settings.enter_delay_ms / 1000,
        )
        head = f"共 {chars:,} 字"
        if settings.repeat > 1:
            head += f" × {settings.repeat} 次"
        return f"{head} · 预计 {format_duration(seconds)}"

    def _remaining_text(self, index: int, total: int) -> str:
        """按总耗时的剩余比例折算，O(1)，不碰正文。"""
        if total <= 0 or self._job_seconds <= 0:
            return "0 秒"
        return format_duration(self._job_seconds * max(0, total - index) / total)

    # -------------------------------------------------------------- 热键轮询
    def _poll_hotkeys(self) -> None:
        try:
            self.hotkeys.poll()
        except Exception:
            # user32 偶发失败不应让整个界面失去响应，最多提示一次
            self._hotkey_errors += 1
            if self._hotkey_errors == 1:
                self.status_var.set("热键不可用")
        self.root.after(HOTKEY_POLL_INTERVAL_MS, self._poll_hotkeys)

    # ---------------------------------------------------------- 事件泵
    def _enqueue(self, key: str, *, latest_only: bool = False) -> Callable[..., None]:
        """生成 worker 端回调：只往队列里投事件，不碰控件、不调 Tk。"""

        def put(*args: object) -> None:
            self._pump.put(key, *args, latest_only=latest_only)

        return put

    def _dispatch_event(self, key: str, args: tuple[object, ...]) -> None:
        """主线程分发：把事件翻译成对应的界面处理函数。"""
        handler = self._handlers.get(key)
        if handler is None:
            return
        # 单个事件处理失败不应该弄丢同一批里的其它事件，更不该让界面停摆；
        # 窗口销毁后控件抛的 TclError 也在这里被吞掉。
        with contextlib.suppress(Exception):
            handler(*args)

    def _schedule_pump(self) -> None:
        self._pump_job = self.root.after(PUMP_INTERVAL_MS, self._run_pump)

    def _run_pump(self) -> None:
        self._pump_job = None
        try:
            self._pump.drain()
        finally:
            # 即使某个处理函数炸了，也要把下一次 drain 排上，否则界面就再也不刷新了
            if not self._pump.closed:
                self._schedule_pump()

    def _on_state(self, state: TypingState) -> None:
        if state is TypingState.COUNTDOWN:
            self.start_btn.config(state="disabled")
            self.pause_btn.config(state="disabled", text="暂停 (F7)")
            self.stop_btn.config(state="normal")
            self._set_editing_enabled(False)
            self.status_var.set("倒计时中…")
        elif state is TypingState.TYPING:
            self.start_btn.config(state="disabled")
            self.pause_btn.config(state="normal", text="暂停 (F7)")
            self.stop_btn.config(state="normal")
            self._set_editing_enabled(False)
            self.countdown_label.config(font=FONT_COUNTDOWN, fg=COLOR_COUNTDOWN)
            self.countdown_var.set("开始录入！")
            self.status_var.set("录入中…")
        elif state is TypingState.PAUSED:
            self.pause_btn.config(text="继续 (F7)")
            self._set_editing_enabled(False)
            self.status_var.set("已暂停")
        else:  # IDLE / STOPPED / FINISHED / FAILED
            self.start_btn.config(state="normal")
            self.pause_btn.config(state="disabled", text="暂停 (F7)")
            self.stop_btn.config(state="disabled")
            self._set_editing_enabled(True)
            self.countdown_label.config(font=FONT_UI, fg=COLOR_HINT)
            self.countdown_var.set(IDLE_HINT)
            if state is TypingState.STOPPED:
                self.status_var.set("已停止")
            elif state is TypingState.FINISHED:
                self.status_var.set(self._completion_text())
            elif state is TypingState.FAILED:
                self.status_var.set("录入中断")
            else:
                self.status_var.set("就绪")

            if state in (TypingState.STOPPED, TypingState.FAILED):
                self._remember_resume_point()
            else:
                self._clear_resume_point()

    def _on_countdown(self, remaining: int) -> None:
        self.countdown_label.config(font=FONT_COUNTDOWN, fg=COLOR_COUNTDOWN)
        if remaining > 0:
            self.countdown_var.set(f"倒计时：{remaining} 秒，请切换到目标输入框！")
        else:
            self.countdown_var.set("开始录入！")

    def _on_progress(self, index: int, total: int) -> None:
        if self.engine.state is TypingState.TYPING:
            self.status_var.set(
                f"录入中… {index}/{total} · 约剩 {self._remaining_text(index, total)}"
            )

    def _on_error(self, message: str) -> None:
        self.status_var.set("录入中断")
        messagebox.showerror(
            "录入中断", f"程序遇到错误，录入已停止：\n\n{message}", parent=self.root
        )

    def _on_target_lost(self, title: str) -> None:
        self.pause_btn.config(text="继续 (F7)")
        self.status_var.set("已暂停：目标窗口已切换")
        self.countdown_label.config(font=FONT_UI, fg=COLOR_COUNTDOWN)
        self.countdown_var.set(f"焦点已切到「{title or '未知窗口'}」，切回目标窗口后按 F7 继续")

    def _on_privilege_blocked(self, message: str) -> None:
        """目标权限更高：给出一句话说明 + 一个「以管理员重启」的选择。"""
        self.status_var.set("目标权限更高，已停止")
        if not messagebox.askyesno(
            "需要管理员权限",
            f"{message}\n\n是否以管理员身份重新启动本程序？",
            parent=self.root,
        ):
            return

        # 惰性导入：非 Windows 平台打开界面时不该加载 Win32 模块
        from .win32_window import restart_as_admin

        if not restart_as_admin():
            messagebox.showwarning(
                "提示",
                "以管理员身份重启失败，请关闭本程序后右键选择「以管理员身份运行」。",
                parent=self.root,
            )

    # ------------------------------------------------------------------ 收尾
    def _completion_text(self) -> str:
        if self.engine.failed_count:
            return f"完成（{self.engine.sent_count} 次成功，{self.engine.failed_count} 次被拦截）"
        # 续录时 sent_count 只统计本轮，用任务总数才不会少报
        return f"完成（共 {self._job_total or self.engine.sent_count} 次击键）"

    def on_close(self) -> None:
        # 先停事件泵：窗口销毁后任何回调都不该再碰控件
        self._pump.close()
        for job in (self._pump_job, self._estimate_job):
            if job is not None:
                with contextlib.suppress(tk.TclError):
                    self.root.after_cancel(job)
        self._pump_job = None
        self._estimate_job = None
        # 再让 worker 停下来并给它一点收尾时间，最后销毁窗口：
        # 否则 daemon 线程可能在窗口消失后才发出最后一个击键
        self.engine.stop()
        self.engine.wait(0.5)
        self.root.destroy()

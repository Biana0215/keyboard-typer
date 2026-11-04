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
from .backend import KeyboardBackend, create_backend
from .constants import (
    APP_AUTHOR,
    APP_COPYRIGHT_YEAR,
    APP_DISPLAY_NAME,
    CHAR_DELAY_RANGE_MS,
    COLOR_COUNTDOWN,
    COLOR_FOOTER,
    COLOR_HINT,
    COLOR_STATUS,
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    ENTER_DELAY_RANGE_MS,
    FONT_COUNTDOWN,
    FONT_FOOTER,
    FONT_MONO,
    FONT_UI,
    HOTKEY_POLL_INTERVAL_MS,
    REPEAT_RANGE,
    VK_ESCAPE,
    VK_F6,
    VK_F7,
    WINDOW_MIN_SIZE,
    WINDOW_SIZE,
)
from .engine import EngineCallbacks, TypingEngine, TypingState
from .hotkeys import HotkeyBinding, HotkeyMonitor
from .settings import TypingSettings
from .widgets import ContextText

INFO_TEXT = (
    "使用说明：\n"
    "1. 在下方文本框粘贴要录入的内容（支持右键粘贴或 Ctrl+V）\n"
    f"2. 点击「开始录入」，程序会倒计时 {DEFAULT_COUNTDOWN_SECONDS} 秒\n"
    "3. 倒计时期间切换到目标输入框并点好光标\n"
    "4. 倒计时结束后程序自动逐字输入\n"
    "勾选「绕过输入法」可避免中文输入法拦截英文（默认开启）\n"
    "快捷键：F6 开始 / F7 暂停-继续 / ESC 停止"
)

#: 空闲时停在倒计时位置上的提示，避免该行塌陷造成界面留白
IDLE_HINT = f"倒计时 {DEFAULT_COUNTDOWN_SECONDS} 秒后开始 · 请提前切到目标窗口"


class KeyboardTyperApp:
    """主窗口控制器。"""

    def __init__(self, root: tk.Tk, backend: KeyboardBackend | None = None) -> None:
        self.root = root
        self.backend = backend or create_backend()
        self.engine = TypingEngine(
            self.backend,
            EngineCallbacks(
                on_state=self._marshal(self._on_state),
                on_countdown=self._marshal(self._on_countdown),
                on_progress=self._marshal(self._on_progress),
                on_error=self._marshal(self._on_error),
            ),
        )
        self.hotkeys = HotkeyMonitor(
            self.backend.is_key_down,
            [
                HotkeyBinding(VK_F6, "F6", self.start_typing),
                HotkeyBinding(VK_F7, "F7", self.toggle_pause),
                HotkeyBinding(VK_ESCAPE, "Esc", self.stop_typing),
            ],
        )
        self._hotkey_errors = 0
        self._build_ui()
        self._poll_hotkeys()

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
        ).grid(row=0, column=5)

        self.bypass_ime_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            params,
            text="绕过输入法(避免中文输入法拦截英文)",
            variable=self.bypass_ime_var,
        ).grid(row=1, column=0, columnspan=6, pady=(4, 0), sticky="w")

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
        self.text.focus_set()

    # -------------------------------------------------------------- 用户动作
    def start_typing(self) -> None:
        if self.engine.is_active:
            return
        content = self.text.get("1.0", "end-1c")
        if not content.strip():
            messagebox.showinfo("提示", "请先在文本框中粘贴要录入的内容。", parent=self.root)
            return

        settings = TypingSettings.from_strings(
            self.delay_var.get(),
            self.enter_delay_var.get(),
            self.repeat_var.get(),
            bypass_ime=bool(self.bypass_ime_var.get()),
            countdown=DEFAULT_COUNTDOWN_SECONDS,
        )
        if not self.engine.start(settings.to_job(content)):
            messagebox.showwarning("提示", "录入引擎正忙，请稍后再试。", parent=self.root)

    def toggle_pause(self) -> None:
        self.engine.toggle_pause()

    def stop_typing(self) -> None:
        self.engine.stop()

    def clear_text(self) -> None:
        self.text.delete("1.0", "end")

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

    # ---------------------------------------------------------- 引擎回调转发
    def _marshal(self, func: Callable[..., None]) -> Callable[..., None]:
        """把后台线程的回调排进 Tk 事件队列，保证只在主线程改控件。"""

        def dispatch(*args: object) -> None:
            # 窗口销毁后 after 会抛 TclError，此时直接忽略即可
            with contextlib.suppress(tk.TclError):
                self.root.after(0, func, *args)

        return dispatch

    def _on_state(self, state: TypingState) -> None:
        if state is TypingState.COUNTDOWN:
            self.start_btn.config(state="disabled")
            self.pause_btn.config(state="disabled", text="暂停 (F7)")
            self.stop_btn.config(state="normal")
            self.status_var.set("倒计时中…")
        elif state is TypingState.TYPING:
            self.start_btn.config(state="disabled")
            self.pause_btn.config(state="normal", text="暂停 (F7)")
            self.stop_btn.config(state="normal")
            self.status_var.set("录入中…")
        elif state is TypingState.PAUSED:
            self.pause_btn.config(text="继续 (F7)")
            self.status_var.set("已暂停")
        else:  # IDLE / STOPPED / FINISHED / FAILED
            self.start_btn.config(state="normal")
            self.pause_btn.config(state="disabled", text="暂停 (F7)")
            self.stop_btn.config(state="disabled")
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

    def _on_countdown(self, remaining: int) -> None:
        self.countdown_label.config(font=FONT_COUNTDOWN, fg=COLOR_COUNTDOWN)
        if remaining > 0:
            self.countdown_var.set(f"倒计时：{remaining} 秒，请切换到目标输入框！")
        else:
            self.countdown_var.set("开始录入！")

    def _on_progress(self, index: int, total: int) -> None:
        if self.engine.state is TypingState.TYPING:
            self.status_var.set(f"录入中… {index}/{total}")

    def _on_error(self, message: str) -> None:
        self.status_var.set("录入中断")
        messagebox.showerror(
            "录入中断", f"程序遇到错误，录入已停止：\n\n{message}", parent=self.root
        )

    # ------------------------------------------------------------------ 收尾
    def _completion_text(self) -> str:
        if self.engine.failed_count:
            return f"完成（{self.engine.sent_count} 次成功，{self.engine.failed_count} 次被拦截）"
        return f"完成（共 {self.engine.sent_count} 次击键）"

    def on_close(self) -> None:
        self.engine.stop()
        self.root.destroy()

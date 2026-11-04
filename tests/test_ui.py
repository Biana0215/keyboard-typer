"""界面层行为测试：需要可用的显示器，无显示环境自动跳过。"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from keyboard_typer.constants import CLEAR_CONFIRM_CHARS
from keyboard_typer.engine import TypingState
from keyboard_typer.keymap import VK_TAB
from tests.support import FakeBackend

# tkinter 与依赖它的模块在无图形 / 未编译 tkinter 的环境（例如 CI 的
# Ubuntu runner）下会在导入阶段直接抛错。放在模块级 importorskip，
# 让整个文件被 skip，而不是变成 pytest 的 collection error。
tk = pytest.importorskip("tkinter")
app_module = pytest.importorskip("keyboard_typer.app")
ContextText = pytest.importorskip("keyboard_typer.widgets").ContextText


@pytest.fixture
def root() -> tk.Tk:
    tkinter = pytest.importorskip("tkinter")
    window: tk.Tk | None = None
    last_error = ""
    for _attempt in range(3):
        try:
            window = tkinter.Tk()
            break
        except tkinter.TclError as exc:
            # Windows 上连续创建多个 Tk 解释器时，偶发读不到 init.tcl/tk.tcl；
            # 稍等重试即可，真没有显示环境则三次都失败，按 skip 处理。
            last_error = str(exc)
            time.sleep(0.1)
    if window is None:
        pytest.skip(f"没有可用的显示环境：{last_error}")
    window.withdraw()
    try:
        yield window
    finally:
        window.destroy()


def run_until(window: tk.Tk, predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    """在真实的 mainloop 里等条件成立。

    不能用 ``update()`` 轮询：跨线程调用 ``root.after`` 时 tkinter 要求主线程确实
    在 mainloop 里，否则每次调用都会等 1 秒后抛 ``RuntimeError``。
    """
    result = {"ok": False}

    def poll() -> None:
        if predicate():
            result["ok"] = True
            window.quit()
        else:
            window.after(10, poll)

    window.after(10, poll)
    watchdog = window.after(int(timeout * 1000), window.quit)
    window.mainloop()
    window.after_cancel(watchdog)
    return result["ok"]


# ------------------------------------------------------------------ 只读
def test_set_readonly_blocks_editing(root: tk.Tk) -> None:
    text = ContextText(root, undo=True)
    text.insert("1.0", "abc")

    text.set_readonly(True)
    text.insert("end", "x")
    assert text.get("1.0", "end-1c") == "abc"

    text.set_readonly(False)
    text.insert("end", "y")
    assert text.get("1.0", "end-1c") == "abcy"


def test_readonly_disables_cut_and_paste_menu(root: tk.Tk) -> None:
    text = ContextText(root)

    text.set_readonly(True)
    assert text._menu.entrycget(0, "state") == "disabled"  # 剪切
    assert text._menu.entrycget(2, "state") == "disabled"  # 粘贴
    assert text._menu.entrycget(1, "state") == "normal"  # 复制仍可用

    text.set_readonly(False)
    assert text._menu.entrycget(0, "state") == "normal"
    assert text._menu.entrycget(2, "state") == "normal"


# ------------------------------------------------------------------ 录入
def test_whitespace_only_text_can_start(root: tk.Tk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_COUNTDOWN_SECONDS", 0)
    backend = FakeBackend()
    app = app_module.KeyboardTyperApp(root, backend=backend)
    app.text.insert("1.0", "  \n")

    app.start_typing()

    assert run_until(root, lambda: app.engine.state is TypingState.FINISHED)
    assert backend.chars == [" ", " "]
    assert backend.enters == 1


# ------------------------------------------------------------------ 清空
def test_clear_text_asks_only_for_long_content(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = [False]
    calls: list[tuple[object, ...]] = []

    def fake_askyesno(*args: object, **_kwargs: object) -> bool:
        calls.append(args)
        return answers[0]

    monkeypatch.setattr(app_module.messagebox, "askyesno", fake_askyesno)
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    long_text = "x" * (CLEAR_CONFIRM_CHARS + 1)
    app.text.insert("1.0", long_text)
    app.clear_text()
    assert len(calls) == 1
    assert app.text.get("1.0", "end-1c") == long_text  # 用户取消，内容还在

    answers[0] = True
    app.clear_text()
    assert app.text.get("1.0", "end-1c") == ""

    app.text.insert("1.0", "short")
    calls.clear()
    app.clear_text()
    assert calls == []  # 短文本不打扰
    assert app.text.get("1.0", "end-1c") == ""


# ------------------------------------------------------------------ 倒计时参数
def test_countdown_spinbox_reaches_settings(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    assert app.countdown_seconds_var.get() == "5"
    assert app._read_settings().countdown == 5

    app.countdown_seconds_var.set("12")
    assert app._read_settings().countdown == 12

    app.countdown_seconds_var.set("99")  # 超出 0–30，夹到上界
    assert app._read_settings().countdown == 30

    app.countdown_seconds_var.set("abc")  # 非法输入退回默认值
    assert app._read_settings().countdown == 5


# ------------------------------------------------------------------ 事件泵
def test_engine_callbacks_only_enqueue_until_pump_runs(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    app.engine._callbacks.on_state(TypingState.TYPING)
    assert app.status_var.get() == "就绪"  # worker 只入队，没有直接改控件

    assert app._pump.drain() == 1
    assert app.status_var.get() == "录入中…"


def test_progress_status_shows_remaining_time(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app._job_total = 600
    app._job_seconds = 210.0
    app.engine._set_state(TypingState.TYPING)

    app._dispatch_event(app_module.EVENT_PROGRESS, (200, 600))
    assert app.status_var.get() == "录入中… 200/600 · 约剩 2 分 20 秒"

    # 完成之后到达的进度不能再覆盖状态栏
    app.engine._set_state(TypingState.FINISHED)
    app._dispatch_event(app_module.EVENT_STATE, (TypingState.FINISHED,))
    app._dispatch_event(app_module.EVENT_PROGRESS, (600, 600))
    assert app.status_var.get().startswith("完成")


def test_dispatch_event_survives_a_failing_handler(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    def boom(*_args: object) -> None:
        raise RuntimeError("handler bug")

    app._handlers[app_module.EVENT_ERROR] = boom
    app._pump.put(app_module.EVENT_ERROR, "x")

    assert app._pump.drain() == 1  # 异常被吞掉，同一批的其它事件仍会分发


# ------------------------------------------------------------------ 预计耗时
def test_estimate_label_refreshes_after_debounce(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    assert app.estimate_var.get() == "共 0 字 · 预计 0 秒"

    app.text.insert("1.0", "abcde")
    assert run_until(root, lambda: "共 5 字" in app.estimate_var.get())

    app.delay_var.set("0")
    app.enter_delay_var.set("0")
    assert run_until(root, lambda: app.estimate_var.get().endswith("预计 0 秒"))


# ------------------------------------------------------------------ 解析开关
def test_parse_keys_is_off_by_default(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    assert app.parse_keys_var.get() is False
    assert app._read_settings().parse_keys is False


def test_parse_switch_flows_into_settings(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    app.parse_keys_var.set(True)

    assert app._read_settings().parse_keys is True


def test_marker_hint_shows_only_when_parsing_is_off(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "a{TAB}b")

    assert run_until(root, lambda: app._marker_hint_visible)
    assert app.marker_hint_var.get() == "检测到 1 个按键标记，当前按原样输入"

    app.parse_keys_var.set(True)
    assert run_until(root, lambda: not app._marker_hint_visible)


def test_start_with_parsing_sends_key_steps(root: tk.Tk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_COUNTDOWN_SECONDS", 0)
    backend = FakeBackend()
    app = app_module.KeyboardTyperApp(root, backend=backend)
    app.text.insert("1.0", "a{TAB}b")
    app.parse_keys_var.set(True)

    app.start_typing()

    assert run_until(root, lambda: app.engine.state is TypingState.FINISHED)
    assert backend.chars == ["a", "b"]
    assert backend.keys == [(VK_TAB, ())]
    assert backend.enters == 0


def test_start_with_parsing_asks_before_unknown_markers(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_COUNTDOWN_SECONDS", 0)
    answers = [False]
    titles: list[str] = []

    def fake_askyesno(title: str, *_args: object, **_kwargs: object) -> bool:
        titles.append(title)
        return answers[0]

    monkeypatch.setattr(app_module.messagebox, "askyesno", fake_askyesno)
    backend = FakeBackend()
    app = app_module.KeyboardTyperApp(root, backend=backend)
    app.text.insert("1.0", "{FOO}")
    app.parse_keys_var.set(True)

    app.start_typing()
    assert titles == ["标记无法识别"]
    assert app.engine.state is TypingState.IDLE  # 用户取消，一击不发

    answers[0] = True
    app.start_typing()
    assert run_until(root, lambda: app.engine.state is TypingState.FINISHED)
    assert backend.text == "{FOO}"  # 未知标记按原样输入


def test_preview_uses_current_text_and_settings(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[object] = []
    monkeypatch.setattr(app_module, "show_preview", lambda _parent, data: captured.append(data))
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "a{TAB}{WAIT 500}")
    app.parse_keys_var.set(True)

    app.open_preview()

    data = captured[0]
    assert data.total_actions == 3
    assert data.warnings == ()
    assert data.note == ""

    app.parse_keys_var.set(False)
    app.open_preview()
    assert captured[1].note == app_module.PREVIEW_PARSE_OFF_NOTE


def test_preview_panel_can_be_created(root: tk.Tk) -> None:
    data = app_module.build_preview(
        app_module.parse_script("a{TAB}"),
        char_delay=0.05,
        enter_delay=0.15,
    )

    window = app_module.show_preview(root, data)

    assert window.winfo_exists()
    window.destroy()


# ------------------------------------------------------------------ 逐行模式
def test_line_mode_defaults_to_block_and_disables_line_widgets(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())

    assert app.mode_var.get() == app_module.MODE_BLOCK
    assert str(app.line_action_box.cget("state")) == "disabled"
    assert str(app.line_wait_spin.cget("state")) == "disabled"

    app.mode_var.set(app_module.MODE_LINE)

    assert str(app.line_action_box.cget("state")) == "normal"
    assert str(app.skip_blank_check.cget("state")) == "normal"


def test_line_mode_estimate_shows_lines_and_actions(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "a\nb")
    app.mode_var.set(app_module.MODE_LINE)
    app.line_action_var.set("回车")

    assert run_until(root, lambda: app.estimate_var.get().startswith("2 行 / 3 个动作"))


def test_start_in_line_mode_types_each_line_with_its_action(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_COUNTDOWN_SECONDS", 0)
    backend = FakeBackend()
    app = app_module.KeyboardTyperApp(root, backend=backend)
    app.text.insert("1.0", "a\nb\n# 跳过这行\nc")
    app.mode_var.set(app_module.MODE_LINE)
    app.line_action_var.set("回车")

    app.start_typing()

    assert run_until(root, lambda: app.engine.state is TypingState.FINISHED)
    assert backend.chars == ["a", "b", "c"]
    assert backend.enters == 2  # 三行之间各一个回车，最后一行不执行动作


def test_line_mode_with_nothing_to_type_does_not_start(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[tuple[object, ...]] = []

    def fake_showinfo(*args: object, **_kwargs: object) -> None:
        shown.append(args)

    monkeypatch.setattr(app_module.messagebox, "showinfo", fake_showinfo)
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "# 只有注释\n\n")
    app.mode_var.set(app_module.MODE_LINE)

    app.start_typing()

    assert shown and "没有可录入" in str(shown[0][1])
    assert app.engine.state is TypingState.IDLE


def test_line_mode_rejects_unknown_action(root: tk.Tk, monkeypatch: pytest.MonkeyPatch) -> None:
    errors: list[tuple[object, ...]] = []

    def fake_showerror(*args: object, **_kwargs: object) -> None:
        errors.append(args)

    monkeypatch.setattr(app_module.messagebox, "showerror", fake_showerror)
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "a\nb")
    app.mode_var.set(app_module.MODE_LINE)
    app.line_action_var.set("NOT_A_KEY")

    app.start_typing()

    assert errors and "未知的逐行动作" in str(errors[0][1])
    assert app.engine.state is TypingState.IDLE


def test_line_event_updates_the_countdown_line(root: tk.Tk) -> None:
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.engine._set_state(TypingState.TYPING)

    app._dispatch_event(app_module.EVENT_LINE, (2, 5))

    assert app.countdown_var.get() == "第 2/5 行"


def test_preview_in_line_mode_shows_line_actions(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[object] = []
    monkeypatch.setattr(app_module, "show_preview", lambda _parent, data: captured.append(data))
    app = app_module.KeyboardTyperApp(root, backend=FakeBackend())
    app.text.insert("1.0", "a\nb")
    app.mode_var.set(app_module.MODE_LINE)
    app.line_action_var.set("回车")

    app.open_preview()

    data = captured[0]
    assert [row.label for row in data.rows] == ['"a"', "ENTER", '"b"']
    assert data.total_actions == 3


def test_resume_in_line_mode_uses_action_offset(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_module, "DEFAULT_COUNTDOWN_SECONDS", 0)
    backend = FakeBackend()
    app = app_module.KeyboardTyperApp(root, backend=backend)
    content = "a\nb\nc"
    app.text.insert("1.0", content)
    app.mode_var.set(app_module.MODE_LINE)
    app.line_action_var.set("回车")

    settings = app._read_settings()
    prepared = app._prepare_program(content, settings)
    app._job_total = prepared.total
    app._resume_point = app_module.ResumePoint(content, settings, offset=2, total=prepared.total)

    app.resume_typing()

    assert run_until(root, lambda: app.engine.state is TypingState.FINISHED)
    # 跳过 a 与它后面的回车，从第二行继续
    assert backend.chars == ["b", "c"]
    assert backend.enters == 1

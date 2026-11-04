"""界面层行为测试：需要可用的显示器，无显示环境自动跳过。"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from keyboard_typer.constants import CLEAR_CONFIRM_CHARS
from keyboard_typer.engine import TypingState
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

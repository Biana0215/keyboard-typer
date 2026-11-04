"""录入引擎 —— 与界面无关的调度核心。

职责边界：

* 把文本 + 重复次数展开成精确的击键序列（:func:`build_strokes`）。
* 在后台线程里按节奏投递，支持暂停 / 继续 / 停止。
* 通过回调把状态变化告知上层，自己不碰 tkinter，也不假设在主线程执行。

因为只依赖 :class:`~keyboard_typer.backend.KeyboardBackend` 协议和可注入的
``sleep``，这里的行为可以在任何平台上用假后端完整测试。
"""

from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from .backend import KeyboardBackend
from .constants import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
)

CHAR = "char"
ENTER = "enter"


class TypingState(str, Enum):
    """引擎状态机取值。"""

    IDLE = "idle"
    COUNTDOWN = "countdown"
    TYPING = "typing"
    PAUSED = "paused"
    STOPPED = "stopped"
    FINISHED = "finished"
    FAILED = "failed"


@dataclass(frozen=True)
class Stroke:
    """一次击键动作。"""

    kind: str  # CHAR 或 ENTER
    char: str = ""

    @property
    def is_enter(self) -> bool:
        return self.kind == ENTER


def build_strokes(text: str, repeat: int = 1) -> list[Stroke]:
    """把文本展开成击键序列。

    * ``\\r\\n`` 与单独的 ``\\r`` 统一当作一个换行。
    * 每次重复之间补一个回车；若正文本身以换行结尾则不重复补，避免多出空行。
    * ``repeat < 1`` 时按 1 处理；空文本返回空列表。
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    body = [Stroke(ENTER) if ch == "\n" else Stroke(CHAR, ch) for ch in normalized]

    repeat = max(1, repeat)
    if repeat == 1 or not body:
        return body

    strokes: list[Stroke] = []
    for index in range(repeat):
        if index and strokes and not strokes[-1].is_enter:
            strokes.append(Stroke(ENTER))
        strokes.extend(body)
    return strokes


@dataclass(frozen=True)
class TypingJob:
    """一次录入任务的全部参数（时间单位为秒）。"""

    text: str
    char_delay: float = DEFAULT_CHAR_DELAY_MS / 1000
    enter_delay: float = DEFAULT_ENTER_DELAY_MS / 1000
    repeat: int = DEFAULT_REPEAT
    countdown: int = DEFAULT_COUNTDOWN_SECONDS
    bypass_ime: bool = True


@dataclass
class EngineCallbacks:
    """引擎回调集合；均为可选，且全部在后台线程中被调用。

    界面层负责把回调切回主线程（见 :class:`keyboard_typer.app.KeyboardTyperApp`）。
    """

    on_state: Callable[[TypingState], None] | None = None
    on_countdown: Callable[[int], None] | None = None
    on_progress: Callable[[int, int], None] | None = None
    on_error: Callable[[str], None] | None = None


class TypingEngine:
    """驱动后台线程完成录入。同一个实例可反复 :meth:`start`。"""

    def __init__(
        self,
        backend: KeyboardBackend,
        callbacks: EngineCallbacks | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._backend = backend
        self._callbacks = callbacks or EngineCallbacks()
        self._sleep = sleep
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._thread: threading.Thread | None = None
        self._state = TypingState.IDLE
        self._sent = 0
        self._failed = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 只读状态
    @property
    def state(self) -> TypingState:
        return self._state

    @property
    def is_active(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    @property
    def sent_count(self) -> int:
        """已成功投递的击键数。"""
        return self._sent

    @property
    def failed_count(self) -> int:
        """投递失败的击键数（通常是目标窗口权限更高）。"""
        return self._failed

    # ------------------------------------------------------------ 控制接口
    def start(self, job: TypingJob) -> bool:
        """启动任务；已在运行或文本为空时返回 ``False``。"""
        with self._lock:
            if self.is_active:
                return False
            if self._thread is not None:
                # 上一轮线程可能刚走到 finally，稍等一下避免状态串台
                self._thread.join(timeout=0.2)

            strokes = build_strokes(job.text, job.repeat)
            if not strokes:
                return False

            self._stop.clear()
            self._resume.set()
            self._sent = 0
            self._failed = 0
            self._thread = threading.Thread(
                target=self._run,
                args=(job, strokes),
                name="typing-worker",
                daemon=True,
            )
            self._thread.start()
            return True

    def pause(self) -> None:
        if self._state is not TypingState.TYPING:
            return
        self._resume.clear()
        self._set_state(TypingState.PAUSED)

    def resume(self) -> None:
        if self._state is not TypingState.PAUSED:
            return
        self._resume.set()
        self._set_state(TypingState.TYPING)

    def toggle_pause(self) -> None:
        if self._state is TypingState.TYPING:
            self.pause()
        elif self._state is TypingState.PAUSED:
            self.resume()

    def stop(self) -> None:
        """请求停止；正在暂停中也能立即唤醒退出。"""
        self._stop.set()
        self._resume.set()

    # ------------------------------------------------------------ 线程主体
    def _run(self, job: TypingJob, strokes: list[Stroke]) -> None:
        final_state = TypingState.FINISHED
        try:
            completed = self._execute(job, strokes)
            if not completed:
                final_state = TypingState.STOPPED
        except Exception as exc:  # 兜底：任何异常都要让界面恢复可用
            self._emit("on_error", f"{type(exc).__name__}: {exc}")
            final_state = TypingState.FAILED
        finally:
            self._resume.set()
            self._set_state(final_state)

    def _execute(self, job: TypingJob, strokes: list[Stroke]) -> bool:
        if job.countdown > 0:
            self._set_state(TypingState.COUNTDOWN)
            for remaining in range(job.countdown, 0, -1):
                if self._stop.is_set():
                    return False
                self._emit("on_countdown", remaining)
                if self._stop.wait(1.0):
                    return False
            self._emit("on_countdown", 0)

        self._set_state(TypingState.TYPING)
        total = len(strokes)

        for index, stroke in enumerate(strokes, start=1):
            if not self._wait_while_paused():
                return False
            if stroke.is_enter:
                ok = self._backend.send_enter()
                delay = job.enter_delay
            else:
                ok = self._backend.send_char(stroke.char, bypass_ime=job.bypass_ime)
                delay = job.char_delay

            if ok:
                self._sent += 1
            else:
                self._failed += 1
            self._emit("on_progress", index, total)

            if not self._sleep_interruptible(delay):
                return False
        return True

    def _wait_while_paused(self) -> bool:
        """暂停期间阻塞；被停止时返回 False。"""
        while not self._resume.is_set():
            if self._stop.wait(0.05):
                return False
        return not self._stop.is_set()

    def _sleep_interruptible(self, seconds: float) -> bool:
        """分片休眠，保证停止请求能被及时响应。"""
        if seconds <= 0:
            return not self._stop.is_set()
        deadline = time.monotonic() + seconds
        while True:
            if self._stop.is_set():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            self._sleep(min(remaining, 0.02))

    # ------------------------------------------------------------ 工具方法
    def _set_state(self, state: TypingState) -> None:
        if self._state is state:
            return
        self._state = state
        self._emit("on_state", state)

    def _emit(self, name: str, *args: object) -> None:
        callback = getattr(self._callbacks, name, None)
        if callback is None:
            return
        # 回调（界面）出错不应该中断录入本身
        with contextlib.suppress(Exception):
            callback(*args)

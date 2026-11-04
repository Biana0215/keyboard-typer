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
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Literal

from .backend import KeyboardBackend, PartialInjectionError, WindowProbe
from .constants import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_REPEAT,
    DEFAULT_RETRIES,
    DEFAULT_RETRY_DELAY_MS,
    MAX_INPUT_CHARS,
    MAX_STROKES,
    TARGET_INTEGRITY_MESSAGE,
    TARGET_IS_SELF_MESSAGE,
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


def normalized_text(text: str) -> str:
    """把 ``\\r\\n`` / ``\\r`` 统一成 ``\\n``。

    击键展开、总数计算、断点续录的下标都基于归一化后的文本，集中到这里可以
    避免各处各写一遍 ``replace`` 而出现不一致。
    """
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _stroke_for(char: str) -> Stroke:
    """把单个字符翻译成一次击键：换行是回车，其余是字符。"""
    return Stroke(ENTER) if char == "\n" else Stroke(CHAR, char)


def _count_normalized(length: int, ends_with_newline: bool, repeat: int) -> int:
    """按归一化后的长度计算击键总数。

    这是「总数」的唯一公式来源：:func:`count_strokes` 与 :func:`iter_strokes`
    都调它，保证两者不会各算一套。轮次分隔符只在正文不以换行结尾时补，
    且只补在第二轮到最后一轮之前。
    """
    if length == 0:
        return 0
    if repeat <= 1:
        return length
    if ends_with_newline:
        return length * repeat
    return length * repeat + repeat - 1


def count_strokes(text: str, repeat: int = 1) -> int:
    """计算 :func:`build_strokes` 会产出多少个击键，不构造列表。

    用于在界面线程上判断任务规模（是否需要二次确认、是否超过硬上限），
    复杂度只与文本长度相关，不随 ``repeat`` 增长。
    """
    normalized = normalized_text(text)
    return _count_normalized(len(normalized), normalized.endswith("\n"), max(1, repeat))


def estimate_seconds(
    text: str,
    repeat: int = 1,
    char_delay: float = DEFAULT_CHAR_DELAY_MS / 1000,
    enter_delay: float = DEFAULT_ENTER_DELAY_MS / 1000,
) -> float:
    """估算录完这段正文需要多少秒（纯函数，只算发送时间，不含倒计时）。

    与 :func:`count_strokes` 共用同一套展开规则：先把总数算出来，再减去回车数
    得到字符数，因此正文换行、重复轮次的分隔回车都不会漏算或多算。

    估算不考虑重试、暂停和系统卡顿，用于界面上「预计 M 分 S 秒」与剩余时间。
    """
    normalized = normalized_text(text)
    if not normalized:
        return 0.0
    repeat = max(1, repeat)
    ends_with_newline = normalized.endswith("\n")
    separators = 0 if ends_with_newline or repeat <= 1 else repeat - 1
    enters = normalized.count("\n") * repeat + separators
    chars = _count_normalized(len(normalized), ends_with_newline, repeat) - enters
    return max(0.0, chars * char_delay + enters * enter_delay)


def iter_strokes(text: str, repeat: int = 1, start: int = 0) -> Iterator[Stroke]:
    """惰性产出击键序列，等价于 ``build_strokes(text, repeat)[start:]``。

    内存占用与文本长度相关，与 ``repeat`` 无关；``start`` 用于断点续录，
    表示「从第几个击键开始」（0 表示从头）。``start`` 为负抛 ``ValueError``，
    超出总数时产出空序列。
    """
    if start < 0:
        raise ValueError(f"start 不能为负数：{start}")

    normalized = normalized_text(text)
    length = len(normalized)
    repeat = max(1, repeat)
    ends_with_newline = normalized.endswith("\n")
    if start >= _count_normalized(length, ends_with_newline, repeat):
        return

    # 轮次之间的分隔回车；正文本身以换行结尾时不再补，避免多出空行
    separator = 0 if ends_with_newline else 1
    index = 0  # 当前轮次第一个击键在全局序列中的下标
    for round_index in range(repeat):
        if round_index and separator:
            if index >= start:
                yield Stroke(ENTER)
            index += 1
        if index + length <= start:
            index += length
            continue
        # 第一轮可能从正文中间开始；后续轮次的 offset 会被夹回 0
        offset = max(0, start - index)
        for position in range(offset, length):
            yield _stroke_for(normalized[position])
        index += length


def build_strokes(text: str, repeat: int = 1) -> list[Stroke]:
    """把文本展开成击键序列。

    * ``\\r\\n`` 与单独的 ``\\r`` 统一当作一个换行。
    * 每次重复之间补一个回车；若正文本身以换行结尾则不重复补，避免多出空行。
    * ``repeat < 1`` 时按 1 处理；空文本返回空列表。

    保留这个函数是为了向后兼容（测试与外部调用）；引擎内部已改为流式迭代。
    注意它会把整个序列真实构造出来（每个击键一个 ``Stroke``），大任务请改用
    :func:`count_strokes` 与 :func:`iter_strokes`。
    """
    return list(iter_strokes(text, repeat))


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


@dataclass(frozen=True)
class _Target:
    """锁定时的目标窗口快照。

    只记进程 ID 做判定：同一个程序换窗口（对话框、UWP 重新挂载）句柄会变，
    但进程没变，不应该被当成切窗。
    """

    hwnd: int
    pid: int


class _AbortTyping(Exception):
    """内部信号：用可直接展示给用户的文案中止本轮录入，状态置为 FAILED。"""


class _PrivilegeBlocked(_AbortTyping):
    """目标进程完整性级别更高，注入必被 UIPI 拦截。

    单独一个类型是为了让界面能给出「以管理员身份重启」这种可行动作，而不是
    和普通错误一样只弹一句话。
    """


@dataclass
class EngineCallbacks:
    """引擎回调集合；均为可选，且全部在后台线程中被调用。

    界面层负责把回调切回主线程（见 :class:`keyboard_typer.app.KeyboardTyperApp`）。
    """

    on_state: Callable[[TypingState], None] | None = None
    on_countdown: Callable[[int], None] | None = None
    on_progress: Callable[[int, int], None] | None = None
    on_error: Callable[[str], None] | None = None
    #: 目标窗口失焦时触发一次，参数是当前抢走焦点的窗口标题
    on_target_lost: Callable[[str], None] | None = None
    #: 目标权限更高、根本没法注入时触发；界面据此提供「以管理员重启」
    on_privilege_blocked: Callable[[str], None] | None = None


def compare_integrity(
    self_rid: int | None, target_rid: int | None
) -> Literal["ok", "blocked", "unknown"]:
    """比较自身与目标进程的完整性级别。

    Windows 的 UIPI 只允许向同级或更低完整性的窗口注入按键，所以目标更高就是
    必然被拦截。任一侧拿不到级别时返回 ``unknown``，调用方应照常开始，不要
    因为探测失败就阻断用户。
    """
    if self_rid is None or target_rid is None:
        return "unknown"
    if target_rid > self_rid:
        return "blocked"
    return "ok"


class TypingEngine:
    """驱动后台线程完成录入。同一个实例可反复 :meth:`start`。"""

    def __init__(
        self,
        backend: KeyboardBackend,
        callbacks: EngineCallbacks | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        probe: WindowProbe | None = None,
        retries: int = DEFAULT_RETRIES,
        retry_delay: float = DEFAULT_RETRY_DELAY_MS / 1000,
    ) -> None:
        self._backend = backend
        self._callbacks = callbacks or EngineCallbacks()
        self._sleep = sleep
        self._probe = probe
        self._retries = max(0, retries)
        self._retry_delay = max(0.0, retry_delay)
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._thread: threading.Thread | None = None
        self._state = TypingState.IDLE
        self._sent = 0
        self._failed = 0
        self._lock = threading.Lock()
        #: 本轮锁定的目标窗口；``None`` 表示没有锁定
        self._target: _Target | None = None
        #: 本次失焦是否已经提示过，避免每个字符都触发 on_target_lost
        self._target_lost = False
        #: 下一个待处理击键的全局下标（0 表示从头），供断点续录使用
        self._cursor = 0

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

    @property
    def resume_offset(self) -> int:
        """下一个待处理击键的全局下标，用于断点续录。

        ``0`` 表示从头；等于总数表示已经录完。停止或失败后读到的是断点，
        成功完成后读到的是总数。
        """
        return self._cursor

    # ------------------------------------------------------------ 控制接口
    def start(self, job: TypingJob, *, offset: int = 0, confirmed: bool = False) -> bool:
        """启动任务；文本为空、offset 越界、超过上限或已在运行时返回 ``False``。

        ``offset`` 是断点位置（下一个待处理击键的全局下标），``0`` 表示从头；
        必须满足 ``0 <= offset < 总数``，等于总数说明已经录完，没有可做的事。

        ``confirmed`` 只给界面在用户确认「超大任务」之后使用：默认情况下引擎
        自己也会拒绝超限任务，不允许只靠界面拦截。
        """
        with self._lock:
            if self.is_active:
                return False
            if self._thread is not None:
                # 上一轮线程可能刚走到 finally，稍等一下避免状态串台
                self._thread.join(timeout=0.2)

            # 只做计数，不展开列表：主线程的耗时与文本长度线性相关、与 repeat 无关
            if len(normalized_text(job.text)) > MAX_INPUT_CHARS:
                return False
            total = count_strokes(job.text, job.repeat)
            if total == 0:
                return False
            if total > MAX_STROKES and not confirmed:
                return False
            if offset < 0 or offset >= total:
                return False

            self._stop.clear()
            self._resume.set()
            self._sent = 0
            self._failed = 0
            self._cursor = offset
            self._thread = threading.Thread(
                target=self._run,
                args=(job, total, offset),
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
        """继续；若因目标窗口切走而暂停，切回目标窗口之前不会真的恢复。"""
        if self._state is not TypingState.PAUSED:
            return
        if not self._target_matches():
            # 用户还没切回目标窗口：保持暂停，再提示一次
            self._emit("on_target_lost", self._current_title())
            return
        self._target_lost = False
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

    def wait(self, timeout: float | None = None) -> bool:
        """等待 worker 线程退出，返回是否已经退出。

        ``timeout`` 为 ``None`` 时一直等。关窗时用 ``wait(0.5)`` 给 worker 一个
        收尾的机会，超时就放弃——它是 daemon 线程，进程结束时会一起收掉。
        """
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    # ------------------------------------------------------------ 线程主体
    def _run(self, job: TypingJob, total: int, offset: int) -> None:
        final_state = TypingState.FINISHED
        try:
            completed = self._execute(job, total, offset)
            if not completed:
                final_state = TypingState.STOPPED
        except _PrivilegeBlocked as exc:
            # 有专门的动作用回调就走它，没有就退化成普通错误提示
            if self._callbacks.on_privilege_blocked is not None:
                self._emit("on_privilege_blocked", str(exc))
            else:
                self._emit("on_error", str(exc))
            final_state = TypingState.FAILED
        except _AbortTyping as exc:
            # 文案已经是给用户看的，不要再拼异常类名
            self._emit("on_error", str(exc))
            final_state = TypingState.FAILED
        except PartialInjectionError as exc:
            # 部分投递不能重试，文案里已经说明原因
            self._emit("on_error", str(exc))
            final_state = TypingState.FAILED
        except Exception as exc:  # 兜底：任何异常都要让界面恢复可用
            self._emit("on_error", f"{type(exc).__name__}: {exc}")
            final_state = TypingState.FAILED
        finally:
            self._resume.set()
            self._set_state(final_state)

    def _execute(self, job: TypingJob, total: int, offset: int) -> bool:
        if job.countdown > 0:
            self._set_state(TypingState.COUNTDOWN)
            for remaining in range(job.countdown, 0, -1):
                if self._stop.is_set():
                    return False
                self._emit("on_countdown", remaining)
                if self._stop.wait(1.0):
                    return False
            self._emit("on_countdown", 0)

        # 倒计时结束、第一次击键之前锁定目标窗口；目标是本程序时直接失败，
        # 不进入 TYPING，避免界面上闪一下「录入中」
        self._target = None
        if self._probe is not None and job.lock_target:
            self._lock_target()

        self._set_state(TypingState.TYPING)

        for index, stroke in enumerate(
            iter_strokes(job.text, job.repeat, start=offset), start=offset + 1
        ):
            while True:
                if not self._wait_while_paused():
                    return False
                # 每次击键前确认焦点还在目标进程；不是则暂停，等用户切回后按 F7
                if self._target is None or self._target_matches():
                    break
                self._pause_for_target()
            delay = job.enter_delay if stroke.is_enter else job.char_delay
            ok = self._send_stroke(stroke, job)

            if ok:
                self._sent += 1
            else:
                self._failed += 1
            # 先推进游标再回调，回调里读到的断点与进度一致
            self._cursor = index
            self._emit("on_progress", index, total)

            if not self._sleep_interruptible(delay):
                return False
        return True

    def _send_stroke(self, stroke: Stroke, job: TypingJob) -> bool:
        """投递一个击键；完全没投递时按配置重试。

        ``PartialInjectionError`` 不在这里处理：已经投递出去的那部分按键是收不回来
        的，重发只会重复输入，必须直接冒泡到 ``_run`` 中止本轮。
        """
        attempts = self._retries + 1
        for attempt in range(attempts):
            if stroke.is_enter:
                ok = self._backend.send_enter()
            else:
                ok = self._backend.send_char(stroke.char, bypass_ime=job.bypass_ime)
            if ok:
                return True
            if attempt + 1 < attempts:
                self._sleep(self._retry_delay)
        return False

    def _wait_while_paused(self) -> bool:
        """暂停期间阻塞；被停止时返回 False。"""
        while not self._resume.is_set():
            if self._stop.wait(0.05):
                return False
        return not self._stop.is_set()

    # ------------------------------------------------------------ 目标窗口
    def _lock_target(self) -> None:
        """采样当前前台窗口作为目标；目标是本程序或权限更高时直接中止本轮。"""
        probe = self._probe
        assert probe is not None
        hwnd = probe.foreground_window()
        pid = probe.window_process_id(hwnd)
        if pid == os.getpid():
            raise _AbortTyping(TARGET_IS_SELF_MESSAGE)

        # UIPI 只允许向同级或更低完整性注入；更高就别开始了，给了提示也白给
        verdict = compare_integrity(probe.integrity_level(os.getpid()), probe.integrity_level(pid))
        if verdict == "blocked":
            raise _PrivilegeBlocked(TARGET_INTEGRITY_MESSAGE)

        self._target = _Target(hwnd=hwnd, pid=pid)
        self._target_lost = False

    def _target_matches(self) -> bool:
        """当前前台窗口是否仍属于锁定时的进程（不比句柄，只看 pid）。"""
        probe = self._probe
        if probe is None or self._target is None:
            return True
        current = probe.window_process_id(probe.foreground_window())
        return current == self._target.pid

    def _current_title(self) -> str:
        """当前抢走焦点的窗口标题，用于提示用户。"""
        probe = self._probe
        if probe is None:
            return ""
        return probe.window_title(probe.foreground_window())

    def _pause_for_target(self) -> None:
        """目标失焦：复用 PAUSED，同一轮失焦只提示一次。"""
        self._resume.clear()
        self._set_state(TypingState.PAUSED)
        if self._target_lost:
            return
        self._target_lost = True
        self._emit("on_target_lost", self._current_title())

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

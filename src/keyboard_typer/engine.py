"""录入引擎 —— 与界面无关的调度核心。

职责边界：

* 把文本 + 重复次数展开成 Step 程序（:func:`build_program` 的流式版本）。
* 在后台线程里按节奏投递每一步，支持暂停 / 继续 / 停止。
* 通过回调把状态变化告知上层，自己不碰 tkinter，也不假设在主线程执行。

因为只依赖 :class:`~keyboard_typer.backend.KeyboardBackend` 协议和可注入的
``sleep``，这里的行为可以在任何平台上用假后端完整测试。

数据结构（``Stroke`` / ``Step`` / ``TypingJob``）与「正文 → Step 程序」的展开规则
定义在 :mod:`keyboard_typer.model`；本模块重新导出其中的数据类型与计数函数，
``from keyboard_typer.engine import Stroke, TypingJob`` 这类既有写法不受影响。
状态机 :class:`TypingState` 归本模块所有。
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Literal

from .backend import KeyboardBackend, PartialInjectionError, WindowProbe
from .constants import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_ENTER_DELAY_MS,
    DEFAULT_RETRIES,
    DEFAULT_RETRY_DELAY_MS,
    MAX_INPUT_CHARS,
    MAX_STROKES,
    TARGET_INTEGRITY_MESSAGE,
    TARGET_IS_SELF_MESSAGE,
    VK_RETURN,
)
from .model import (
    CHAR,
    ENTER,
    STEP_KEY,
    STEP_TEXT,
    STEP_WAIT,
    Step,
    Stroke,
    TypingJob,
    count_repeated,
    iter_program,
    iter_repeated,
    key_step,
    normalized_text,
    text_step,
)


class TypingState(str, Enum):
    """引擎状态机取值。"""

    IDLE = "idle"
    COUNTDOWN = "countdown"
    TYPING = "typing"
    PAUSED = "paused"
    STOPPED = "stopped"
    FINISHED = "finished"
    FAILED = "failed"


def _count_normalized(length: int, ends_with_newline: bool, repeat: int) -> int:
    """按归一化后的长度计算击键总数。

    :func:`count_strokes` 与 :func:`estimate_seconds` 都调它，保证「总数」与
    「预计耗时」不会各算一套。轮次分隔符只在正文不以换行结尾时补，且只补在
    第二轮到最后一轮之前；流式展开的同一套规则在
    :func:`keyboard_typer.model.iter_program` 里，两边由测试对齐。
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


def step_seconds(step: Step, char_delay: float, enter_delay: float) -> float:
    """一个 Step 全部动作的标称耗时（不含重试、暂停与系统开销）。

    文本按字符数算，按键按 ``repeat`` 算，等待用它自己的秒数；回车用回车间隔，
    其余按键用字符间隔——与执行时的节奏（见 ``_delay_for``）是同一套规则。
    """
    if step.kind == STEP_TEXT:
        return len(step.text) * char_delay
    if step.kind == STEP_KEY:
        per_action = enter_delay if step.vk == VK_RETURN else char_delay
        return per_action * max(0, step.repeat)
    if step.kind == STEP_WAIT:
        return max(0.0, step.seconds)
    raise ValueError(f"未知的 Step 类型：{step.kind!r}")


def estimate_program_seconds(
    program: Iterable[Step],
    char_delay: float,
    enter_delay: float,
    repeat: int = 1,
    *,
    ends_with_newline: bool = False,
) -> float:
    """估算整段程序（含重复轮次与轮次分隔回车）需要多少秒。

    与 :func:`estimate_seconds` 的区别是输入已经是 Step 程序：解析过的按键与
    等待都按真实动作计算，预览面板与剩余时间都用它。
    """
    per_round = sum(step_seconds(step, char_delay, enter_delay) for step in program)
    rounds = max(1, repeat)
    separators = 0 if ends_with_newline or rounds <= 1 else rounds - 1
    return max(0.0, per_round * rounds + separators * enter_delay)


def iter_strokes(text: str, repeat: int = 1, start: int = 0) -> Iterator[Stroke]:
    """惰性产出击键序列，等价于 ``build_strokes(text, repeat)[start:]``。

    内存占用与文本长度相关，与 ``repeat`` 无关；``start`` 用于断点续录，
    表示「从第几个击键开始」（0 表示从头）。``start`` 为负抛 ``ValueError``，
    超出总数时产出空序列。

    展开规则现在只有 :func:`keyboard_typer.model.iter_program` 一份，这里只把
    Step 逐个翻译成 ``Stroke``，避免两套「轮次 + 分隔回车」逻辑各自漂移。
    """
    if start < 0:
        raise ValueError(f"start 不能为负数：{start}")

    index = 0
    for step in iter_program(text, repeat):
        if step.kind == STEP_TEXT:
            for char in step.text:
                index += 1
                if index > start:
                    yield Stroke(CHAR, char)
        elif step.kind == STEP_KEY:
            # iter_program 只产出回车键；按键 Step 的其余类型不在这个兼容路径里
            for _ in range(step.repeat):
                index += 1
                if index > start:
                    yield Stroke(ENTER)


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
    #: 逐行模式：每开始一行触发一次，参数是行号与总行数（均从 1 开始）
    on_line: Callable[[int, int], None] | None = None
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


def _atomic_steps(step: Step) -> Iterator[Step]:
    """把一步拆成「一次只发一个字符 / 一次按键」的最小动作。

    文本 Step 一律逐字符发送（即使它带了多个字符），按键 Step 按 ``repeat``
    展开，``wait`` 原样返回；执行循环因此只处理单动作，不必逐类判断。
    """
    if step.kind == STEP_TEXT:
        if len(step.text) == 1:
            yield step
            return
        for char in step.text:
            yield text_step(char)
    elif step.kind == STEP_KEY:
        if step.repeat == 1:
            yield step
            return
        for _ in range(step.repeat):
            yield key_step(step.vk, step.mods)
    elif step.kind == STEP_WAIT:
        yield step
    else:
        raise ValueError(f"未知的 Step 类型：{step.kind!r}")


def _delay_for(action: Step, job: TypingJob) -> float:
    """一个**动作**之后的等待时间（不是整个 Step 的耗时）。

    文本与普通按键用字符间隔，回车用回车间隔，等待动作用自身秒数；传进来的
    都是拆分后的单动作，所以这里不乘字符数或重复次数——整步耗时才用
    :func:`step_seconds`。
    """
    if action.kind == STEP_WAIT:
        return max(0.0, action.seconds)
    if action.kind == STEP_KEY and action.vk == VK_RETURN:
        return job.enter_delay
    return job.char_delay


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
        #: 下一个待处理动作的全局下标（0 表示从头），供断点续录使用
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
        """下一个待处理动作的全局下标，用于断点续录。

        ``0`` 表示从头；等于总数表示已经录完。停止或失败后读到的是断点，
        成功完成后读到的是总数。``wait`` 也占一个动作，因此下标与「第几个
        字符」不总相同——它始终是「第几个动作」。
        """
        return self._cursor

    # ------------------------------------------------------------ 控制接口
    def start(
        self,
        job: TypingJob,
        *,
        offset: int = 0,
        confirmed: bool = False,
        program: Sequence[Step] | None = None,
        line_starts: Sequence[int] | None = None,
    ) -> bool:
        """启动任务；文本为空、offset 越界、超过上限或已在运行时返回 ``False``。

        ``offset`` 是断点位置（下一个待处理动作的全局下标），``0`` 表示从头；
        必须满足 ``0 <= offset < 总数``，等于总数说明已经录完，没有可做的事。

        ``program`` 是已经解析好的单轮程序（界面开启「解析按键标记」或逐行模式
        时传入）。为 ``None`` 时按正文逐字符展开，行为与没有这些功能时完全一致；
        传入程序时，重复轮次由 :func:`~keyboard_typer.model.iter_repeated` 负责。

        ``line_starts`` 是逐行模式下每行第一个动作的 0 基下标；提供时会在每行
        开始时回调 ``on_line``，断点续录会从断点所在的行开始报。

        ``confirmed`` 只给界面在用户确认「超大任务」之后使用：默认情况下引擎
        自己也会拒绝超限任务，不允许只靠界面拦截。
        """
        with self._lock:
            if self.is_active:
                return False
            if self._thread is not None:
                # 上一轮线程可能刚走到 finally，稍等一下避免状态串台
                self._thread.join(timeout=0.2)

            normalized = normalized_text(job.text)
            if len(normalized) > MAX_INPUT_CHARS:
                return False
            # 逐行模式的正文用 splitlines 切过，行尾换行已被丢掉，不能再用它
            # 判断「本轮是否已经以回车结束」——轮次之间固定补一个回车
            ends_with_newline = False if line_starts is not None else normalized.endswith("\n")
            # 总数用公式算，不遍历动作：解析程序按「单轮 × 轮次」推，纯文本走
            # count_strokes；否则 20 万字 × 9999 次会在拦截之前先卡十几分钟
            if program is None:
                total = count_strokes(job.text, job.repeat)
            else:
                total = count_repeated(program, job.repeat, ends_with_newline=ends_with_newline)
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
                args=(job, total, offset, program, line_starts),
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
    def _run(
        self,
        job: TypingJob,
        total: int,
        offset: int,
        program: Sequence[Step] | None,
        line_starts: Sequence[int] | None,
    ) -> None:
        final_state = TypingState.FINISHED
        try:
            completed = self._execute(job, total, offset, program, line_starts)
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

    def _execute(
        self,
        job: TypingJob,
        total: int,
        offset: int,
        program: Sequence[Step] | None,
        line_starts: Sequence[int] | None,
    ) -> bool:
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

        if program is None:
            steps: Iterable[Step] = iter_program(job.text, job.repeat)
        else:
            steps = iter_repeated(
                program,
                job.repeat,
                ends_with_newline=(
                    False if line_starts is not None else normalized_text(job.text).endswith("\n")
                ),
            )

        index = 0
        # 逐行模式：游标先跳到断点所在的行（不补发之前的行），之后每跨一行报一次
        line_cursor = 0
        if line_starts:
            while line_cursor + 1 < len(line_starts) and line_starts[line_cursor + 1] <= offset:
                line_cursor += 1

        for step in steps:
            for action in _atomic_steps(step):
                index += 1
                if index <= offset:
                    # 断点续录：已经发出去的动作不再重放，也不产生进度
                    continue
                while True:
                    if not self._wait_while_paused():
                        return False
                    # 每次动作前确认焦点还在目标进程；不是则暂停，等用户切回后按 F7
                    if self._target is None or self._target_matches():
                        break
                    self._pause_for_target()

                if line_starts:
                    # 每行的第一个动作之前报一次行号；空行导致的重叠下标一次补完
                    while line_cursor < len(line_starts) and line_starts[line_cursor] <= index - 1:
                        self._emit("on_line", line_cursor + 1, len(line_starts))
                        line_cursor += 1

                if action.kind != STEP_WAIT:
                    if self._send_step(action, job):
                        self._sent += 1
                    else:
                        self._failed += 1

                # 先推进游标再回调，回调里读到的断点与进度一致
                self._cursor = index
                self._emit("on_progress", index, total)

                if not self._sleep_interruptible(_delay_for(action, job)):
                    return False
        return True

    def _send_step(self, step: Step, job: TypingJob) -> bool:
        """投递一个最小动作；完全没投递时按配置重试。

        ``wait`` 不会走到这里——它没有按键可发。``PartialInjectionError`` 也不在
        这里处理：已经投递出去的那部分按键是收不回来的，重发只会重复输入，
        必须直接冒泡到 ``_run`` 中止本轮。
        """
        attempts = self._retries + 1
        for attempt in range(attempts):
            if step.kind == STEP_KEY:
                ok = self._backend.send_key(step.vk, step.mods)
            else:
                ok = self._backend.send_char(step.text, bypass_ime=job.bypass_ime)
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

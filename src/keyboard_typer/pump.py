"""后台线程 → 主线程的事件泵。

worker 线程只往队列里 ``put``，主线程按固定周期 ``drain``，两端因此解耦：

* 不再从 worker 线程调用 ``root.after``——tkinter 不保证这种跨线程用法；
* 高频的进度事件在两次 drain 之间只保留最新一条，界面刷新频率与击键速度无关。

本模块故意不 import tkinter：事件泵是纯队列逻辑，可以直接单测。
"""

from __future__ import annotations

import queue
from collections.abc import Callable, Hashable
from dataclasses import dataclass

#: 一次 drain 最多取出的事件数：极端情况下也不让主线程长时间停在事件分发里
MAX_EVENTS_PER_DRAIN = 4096


@dataclass(frozen=True)
class _Event:
    """队列里的一条事件：键名 + 回调参数 + 是否「只保留最新一条」。"""

    key: Hashable
    args: tuple[object, ...]
    latest_only: bool


class EventPump:
    """按批分发的事件队列，``dispatch(key, args)`` 只在主线程被调用。

    ``drain()`` 会保证：

    * 同一键名的 ``latest_only`` 事件只分发最后一条；
    * 其余事件严格按入队顺序分发；
    * 攒下的进度事件一定在它后面的非进度事件之前发出，且队尾的最后一条也会发出，
      所以「最后一次进度」不会丢；
    * 关闭后 ``put`` 与 ``drain`` 都不再产生任何分发。
    """

    def __init__(self, dispatch: Callable[[Hashable, tuple[object, ...]], None]) -> None:
        self._dispatch = dispatch
        self._queue: queue.Queue[_Event] = queue.Queue()
        self._closed = False

    @property
    def closed(self) -> bool:
        """是否已经关闭（关闭后不再分发任何事件）。"""
        return self._closed

    def put(self, key: Hashable, *args: object, latest_only: bool = False) -> None:
        """投递一条事件；可以从任意线程调用，关闭后直接丢弃。"""
        if self._closed:
            return
        self._queue.put(_Event(key=key, args=args, latest_only=latest_only))

    def close(self) -> None:
        """停止事件泵并丢弃未分发的事件；可重复调用。"""
        self._closed = True
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def drain(self) -> int:
        """取出当前排队的全部事件并分发，返回实际分发的事件数。"""
        if self._closed:
            return 0

        pending: dict[Hashable, _Event] = {}
        batch: list[_Event] = []
        processed = 0
        while processed < MAX_EVENTS_PER_DRAIN:
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            processed += 1
            if event.latest_only:
                # 只留最新一条；同一键名后到的会覆盖先到的
                pending[event.key] = event
                continue
            if pending:
                # 攒下的进度都比这条早入队，先补发它们，保持时序
                batch.extend(pending.values())
                pending.clear()
            batch.append(event)
        # 队尾还没被任何非进度事件「挤出来」的进度事件同样要发
        batch.extend(pending.values())

        dispatched = 0
        for event in batch:
            if self._closed:  # 分发过程中被关闭（例如回调里关掉了窗口）
                break
            self._dispatch(event.key, event.args)
            dispatched += 1
        return dispatched

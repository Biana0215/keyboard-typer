"""全局热键轮询。

Windows 下用 ``GetAsyncKeyState`` 轮询而不是 ``RegisterHotKey``：前者不需要
窗口句柄消息循环接管，也不会把热键从其它程序手里抢走，且能读到前台被其它
窗口占用时的按键状态。代价是需要定时轮询，因此轮询周期要足够短（默认 30ms）。

这里只做「边沿检测 + 分发」，不关心由谁驱动：界面用 ``root.after`` 驱动，
测试可以直接手动调 :meth:`HotkeyMonitor.poll`。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable

from .constants import HOTKEY_POLL_INTERVAL_MS


@dataclass(frozen=True)
class HotkeyBinding:
    """一个热键：虚拟键码 + 展示名 + 触发动作。"""

    vk: int
    label: str
    action: Callable[[], None]


class HotkeyMonitor:
    """对一组热键做按下沿检测，长按只触发一次。"""

    def __init__(
        self,
        is_key_down: Callable[[int], bool],
        bindings: list[HotkeyBinding],
        *,
        poll_interval_ms: int = HOTKEY_POLL_INTERVAL_MS,
    ) -> None:
        self._is_key_down = is_key_down
        self._bindings: Mapping[int, HotkeyBinding] = {b.vk: b for b in bindings}
        self._pressed: dict[int, bool] = {vk: False for vk in self._bindings}
        self.poll_interval_ms = poll_interval_ms

    @property
    def bindings(self) -> list[HotkeyBinding]:
        return list(self._bindings.values())

    def poll(self) -> list[str]:
        """检查一轮，返回本轮被触发的热键标签。"""
        fired: list[str] = []
        for vk, binding in self._bindings.items():
            down = bool(self._is_key_down(vk))
            if down and not self._pressed.get(vk, False):
                binding.action()
                fired.append(binding.label)
            self._pressed[vk] = down
        return fired

    def reset(self) -> None:
        """清空按键历史；界面重新获得焦点时调用可避免误触发。"""
        for vk in self._pressed:
            self._pressed[vk] = False

"""键盘录入模拟器 —— 把文本按设定的节奏逐字输入到任意 Windows 窗口。

设计目标：

* **零第三方运行时依赖**：只用标准库（``tkinter`` + ``ctypes``）。
* **可测试**：所有与 Win32 耦合的代码集中在 :mod:`keyboard_typer.win32_input`，
  其余逻辑通过 :class:`keyboard_typer.backend.KeyboardBackend` 协议解耦，
  因此可以在没有 Windows API 的环境里跑单元测试。

仅支持 Windows 10 / 11。
"""

from __future__ import annotations

__version__ = "3.2.0"
__all__ = ["__version__"]

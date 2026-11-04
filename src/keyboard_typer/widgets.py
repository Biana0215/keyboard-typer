"""支持右键菜单与常用快捷键的文本域。"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

#: 右键菜单里需要随只读状态禁用的项（顺序见 ``__init__``）
_MENU_CUT_INDEX = 0
_MENU_PASTE_INDEX = 2


class ContextText(tk.Text):
    """支持右键菜单与常用快捷键的文本域（剪切 / 复制 / 粘贴 / 全选 / 撤销 / 重做）。"""

    def __init__(self, master: tk.Misc | None = None, **kwargs: object) -> None:
        super().__init__(master, **kwargs)  # type: ignore[arg-type]
        self._readonly = False
        self._menu = tk.Menu(self, tearoff=0)
        self._menu.add_command(label="剪切", command=self.cut)
        self._menu.add_command(label="复制", command=self.copy)
        self._menu.add_command(label="粘贴", command=self.paste)
        self._menu.add_separator()
        self._menu.add_command(label="全选", command=self.select_all)

        self.bind("<Button-3>", self._show_menu)
        for sequence, action in (
            ("<Control-a>", self.select_all),
            ("<Control-v>", self.paste),
            ("<Control-c>", self.copy),
            ("<Control-x>", self.cut),
            ("<Control-z>", self.undo),
            ("<Control-y>", self.redo),
        ):
            self.bind(sequence, self._make_shortcut(action))

    # -------------------------------------------------------------- 只读状态
    def set_readonly(self, readonly: bool) -> None:
        """切换只读：禁止编辑，并同步禁用右键菜单里的剪切与粘贴。

        复制与全选保持可用——只读时更需要它们。
        """
        self._readonly = readonly
        state = "disabled" if readonly else "normal"
        self.configure(state=state)
        self._menu.entryconfig(_MENU_CUT_INDEX, state=state)
        self._menu.entryconfig(_MENU_PASTE_INDEX, state=state)

    # -------------------------------------------------------------- 编辑动作
    def cut(self) -> None:
        if self._readonly:
            return
        try:
            selected = self.get("sel.first", "sel.last")
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(selected)
        self.delete("sel.first", "sel.last")

    def copy(self) -> None:
        try:
            selected = self.get("sel.first", "sel.last")
        except tk.TclError:
            return
        self.clipboard_clear()
        self.clipboard_append(selected)

    def paste(self) -> None:
        if self._readonly:
            return
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            return
        self.insert("insert", clip)

    def undo(self) -> None:
        """撤销上一步编辑；没有可撤销内容时静默忽略。"""
        try:
            self.edit_undo()
        except tk.TclError:
            return

    def redo(self) -> None:
        """重做被撤销的编辑；没有可重做内容时静默忽略。"""
        try:
            self.edit_redo()
        except tk.TclError:
            return

    def select_all(self) -> None:
        self.tag_add("sel", "1.0", "end-1c")

    # -------------------------------------------------------------- 事件处理
    def _show_menu(self, event: tk.Event[tk.Misc]) -> str:
        self.focus_set()
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()
        return "break"

    def _make_shortcut(self, action: Callable[[], None]) -> Callable[[tk.Event], str]:
        def handler(_event: tk.Event[tk.Misc]) -> str:
            action()
            return "break"

        return handler

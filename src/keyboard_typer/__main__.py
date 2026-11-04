"""``python -m keyboard_typer`` 入口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 允许直接以脚本方式运行（PyInstaller 打包时也会走到这里）
if __package__ in (None, ""):  # pragma: no cover
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from keyboard_typer import __version__
from keyboard_typer.constants import APP_DISPLAY_NAME


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keyboard-typer",
        description=f"{APP_DISPLAY_NAME} —— 把文本按设定节奏逐字输入到任意 Windows 窗口。",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)

    if sys.platform != "win32":
        print(
            f"{APP_DISPLAY_NAME} 依赖 Windows SendInput API，仅支持 Windows 10 / 11。",
            file=sys.stderr,
        )
        return 1

    import tkinter as tk
    from tkinter import messagebox

    from keyboard_typer.app import KeyboardTyperApp

    root = tk.Tk()
    try:
        app = KeyboardTyperApp(root)
    except Exception as exc:  # 后端起不来时给出可读提示，而不是闪退
        root.withdraw()
        messagebox.showerror(APP_DISPLAY_NAME, f"初始化失败：\n\n{exc}")
        root.destroy()
        return 1

    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

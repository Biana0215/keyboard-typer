#!/usr/bin/env python
"""构建 Windows 单文件 exe。

用法（在仓库根目录）::

    python scripts/build.py                 # 默认产物 keyboard-typer.exe
    python scripts/build.py --name 键盘录入模拟器
    python scripts/build.py --no-clean      # 复用上次的中间产物，构建更快

产物输出到 ``dist/``，同时打印文件大小与 SHA256，便于发布时核对。
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from keyboard_typer import __version__  # noqa: E402
from keyboard_typer.constants import (  # noqa: E402
    APP_AUTHOR,
    APP_COPYRIGHT_YEAR,
    APP_DISPLAY_NAME,
)

SPEC = ROOT / "packaging" / "keyboard_typer.spec"
TEMPLATE = ROOT / "packaging" / "version_info.txt.in"
BUILD_DIR = ROOT / "build"
DIST_DIR = ROOT / "dist"


def ensure_utf8_stdio() -> None:
    """把标准输出/错误切到 UTF-8。

    GitHub Actions 的 Windows runner 把 stdout 接到管道后，Python 不再按 UTF-8
    输出，而是用系统代码页（cp1252）。此时打印任何中文都会抛
    ``UnicodeEncodeError``，表现为构建脚本 1 秒内失败、PyInstaller 根本没启动。
    本地在 Git Bash 里跑通常不会触发，所以这个问题只在 CI 上暴露。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:  # pragma: no cover - 仅老版本 Python
            continue
        with contextlib.suppress(OSError, ValueError):
            reconfigure(encoding="utf-8", errors="replace")


def version_tuple(version: str) -> tuple[int, int, int]:
    """把 3.0.0 / 3.1.0rc1 / 3.1.0.dev2 统一成三段数字。"""
    core = re.split(r"[-+]", version)[0]
    parts = [int(p) for p in core.split(".") if p.isdigit()]
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def render_version_file(exe_name: str) -> Path:
    """按模板生成 PyInstaller 需要的版本资源文件。"""
    major, minor, patch = version_tuple(__version__)
    content = TEMPLATE.read_text(encoding="utf-8").format(
        version_major=major,
        version_minor=minor,
        version_patch=patch,
        version=__version__,
        company=APP_AUTHOR,
        display_name=APP_DISPLAY_NAME,
        exe_name=exe_name,
        year=APP_COPYRIGHT_YEAR,
    )
    target = BUILD_DIR / "version_info.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdio()

    parser = argparse.ArgumentParser(description="构建 keyboard-typer 单文件 exe")
    parser.add_argument("--name", default="keyboard-typer", help="产物文件名（不含扩展名）")
    parser.add_argument("--no-clean", action="store_true", help="跳过 PyInstaller --clean")
    args = parser.parse_args(argv)

    if sys.platform != "win32":
        print("构建 exe 需要 Windows 环境。", file=sys.stderr)
        return 1

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print('未安装 PyInstaller。请先执行：pip install -e ".[dev]"', file=sys.stderr)
        return 1

    version_file = render_version_file(args.name)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "pyinstaller"),
        str(SPEC),
    ]
    if not args.no_clean:
        command.insert(4, "--clean")

    env = os.environ.copy()
    env["KT_VERSION_FILE"] = str(version_file)
    env["KT_EXE_NAME"] = args.name
    # 让子进程同样以 UTF-8 输出，避免 PyInstaller 的告警文本触发编码问题
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    print(f"==> 构建 {args.name}.exe（v{__version__}）")
    result = subprocess.run(command, cwd=str(ROOT), env=env, check=False)
    if result.returncode != 0:
        print("构建失败，请检查上方 PyInstaller 输出。", file=sys.stderr)
        return result.returncode

    exe_path = DIST_DIR / f"{args.name}.exe"
    if not exe_path.exists():
        print(f"未找到构建产物：{exe_path}", file=sys.stderr)
        return 1

    size_mb = exe_path.stat().st_size / (1024 * 1024)
    print("\n==> 构建完成")
    print(f"    路径：{exe_path}")
    print(f"    大小：{size_mb:.2f} MB")
    print(f"    SHA256：{sha256_of(exe_path)}")
    print("    提示：发布前建议用杀软做一次误报自查，详见 docs/RELEASE.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

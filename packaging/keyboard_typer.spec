# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：单文件、无控制台窗口。

环境变量（由 scripts/build.py 注入）：

``KT_VERSION_FILE``
    生成的 Windows 版本资源文件路径，写入 exe 的「属性 → 详细信息」。
``KT_EXE_NAME``
    产物文件名，默认 ``keyboard-typer``；如需中文文件名可设为 ``键盘录入模拟器``。
"""

import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent  # noqa: F821 - SPECPATH 由 PyInstaller 注入
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from keyboard_typer import __version__  # noqa: E402

EXE_NAME = os.environ.get("KT_EXE_NAME", "keyboard-typer")
VERSION_FILE = os.environ.get("KT_VERSION_FILE") or None
ICON_FILE = ROOT / "packaging" / "app.ico"

a = Analysis(  # noqa: F821
    [str(SRC / "keyboard_typer" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "ruff", "numpy", "pandas", "matplotlib", "PIL"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_FILE) if ICON_FILE.exists() else None,
    version=VERSION_FILE,
)

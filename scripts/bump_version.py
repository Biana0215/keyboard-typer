#!/usr/bin/env python
"""版本号自增工具：同步更新 ``__version__`` 与 CHANGELOG。

用法（在仓库根目录）::

    python scripts/bump_version.py patch        # 3.0.0 -> 3.0.1
    python scripts/bump_version.py minor        # 3.0.0 -> 3.1.0
    python scripts/bump_version.py major        # 3.0.0 -> 4.0.0
    python scripts/bump_version.py 3.2.0        # 指定确切版本
    python scripts/bump_version.py minor --dry-run

脚本只改文件、不碰 git。执行完按提示 review → commit → 打 tag 即可。
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT_FILE = ROOT / "src" / "keyboard_typer" / "__init__.py"
CHANGELOG_FILE = ROOT / "CHANGELOG.md"

VERSION_PATTERN = re.compile(r'__version__\s*=\s*"(?P<version>[^"]+)"')
UNRELEASED = "## [Unreleased]"
PLACEHOLDER = "### 变更\n\n- （待补充）"


def read_current_version() -> str:
    match = VERSION_PATTERN.search(INIT_FILE.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"在 {INIT_FILE} 中找不到 __version__")
    return match.group("version")


def bump(current: str, part: str) -> str:
    if re.fullmatch(r"\d+\.\d+\.\d+", part):
        return part
    if part not in {"major", "minor", "patch"}:
        raise SystemExit("版本参数只能是 major / minor / patch 或 X.Y.Z")

    core = re.split(r"[-+]", current)[0]
    major, minor, patch = (int(x) for x in (core.split(".") + ["0", "0"])[:3])
    if part == "major":
        major, minor, patch = major + 1, 0, 0
    elif part == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"{major}.{minor}.{patch}"


def update_changelog(text: str, new_version: str, today: str) -> str:
    """把 Unreleased 下的条目收进新版本段落，并留下空的 Unreleased。"""
    index = text.find(UNRELEASED)
    if index == -1:
        raise SystemExit(f"{CHANGELOG_FILE} 缺少 `{UNRELEASED}` 段落")

    before = text[:index]
    after = text[index + len(UNRELEASED) :]
    next_heading = after.find("\n## [")
    body = after if next_heading == -1 else after[:next_heading]
    rest = "" if next_heading == -1 else after[next_heading:]

    body = body.strip("\n") or PLACEHOLDER
    return f"{before}{UNRELEASED}\n\n## [{new_version}] - {today}\n\n{body}\n{rest}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="自增版本号并同步 CHANGELOG")
    parser.add_argument("part", help="major / minor / patch 或 X.Y.Z")
    parser.add_argument("--date", default=dt.date.today().isoformat(), help="发布日 YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要发生的改动")
    args = parser.parse_args(argv)

    current = read_current_version()
    new_version = bump(current, args.part)
    if new_version == current:
        print(f"版本号未变化（{current}），已退出。")
        return 0

    init_text = INIT_FILE.read_text(encoding="utf-8")
    new_init_text = VERSION_PATTERN.sub(f'__version__ = "{new_version}"', init_text, count=1)
    changelog_text = CHANGELOG_FILE.read_text(encoding="utf-8")
    new_changelog_text = update_changelog(changelog_text, new_version, args.date)

    print(f"版本号：{current} -> {new_version}（{args.date}）")
    if args.dry_run:
        print("--dry-run：未写入任何文件。")
        return 0

    # 显式 newline="\n"：Windows 上 write_text 默认会把 \n 换成 \r\n，与仓库的
    # .gitattributes（eol=lf）不一致，还会让下一次 diff 出现整文件改动。
    # 注意 Path.write_text 的 newline 参数要 Python 3.10+，这里保持 3.9 兼容写法。
    for path, content in ((INIT_FILE, new_init_text), (CHANGELOG_FILE, new_changelog_text)):
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)

    print("\n已完成，后续步骤：")
    print(f"  1. 编辑 CHANGELOG.md，补全 {new_version} 的变更条目")
    print(f'  2. git add -A && git commit -m "chore(release): v{new_version}"')
    print(f'  3. git tag -a v{new_version} -m "v{new_version}" && git push --follow-tags')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
RELEASE_NOTES_DIR = ROOT / "docs" / "releases"

#: 每次发版自动附在发布说明末尾的信息，可按需修改
RELEASE_FOOTER = """
---

**下载**：[`keyboard-typer.exe`](https://github.com/Biana0215/keyboard-typer/releases/latest/download/keyboard-typer.exe)（Windows 10 / 11，免安装）· 源码用户 `pip install -e .` 后运行 `python -m keyboard_typer`

**校验**：与附件中的 `SHA256SUMS.txt` 比对
"""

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


def extract_section(changelog_text: str, version: str) -> str:
    """取出 CHANGELOG 中某个版本的正文（不含标题行）。"""
    pattern = re.compile(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", re.S | re.M)
    match = pattern.search(changelog_text)
    return match.group(1).strip() if match else ""


def write_release_notes(version: str, changelog_text: str) -> Path:
    """生成 ``docs/releases/vX.Y.Z.md``，作为 GitHub Release 正文的来源。

    发布工作流会优先读这个文件，所以想改发布页文案只需要改它，
    不必回头动 CHANGELOG。已存在时不会覆盖，避免冲掉手写内容。
    """
    body = extract_section(changelog_text, version) or PLACEHOLDER
    target = RELEASE_NOTES_DIR / f"v{version}.md"
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(body.rstrip("\n") + "\n" + RELEASE_FOOTER)
    return target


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

    notes_path = write_release_notes(new_version, new_changelog_text)
    print(f"发布说明：{notes_path.relative_to(ROOT)}")

    print("\n已完成，后续步骤：")
    print(f"  1. 编辑 {notes_path.relative_to(ROOT)}，写成面向用户的发布说明")
    print(f"     （需要的话同步补全 CHANGELOG.md 的 {new_version} 段落）")
    print(f'  2. git add -A && git commit -m "chore(release): v{new_version}"')
    print(f'  3. git tag -a v{new_version} -m "v{new_version}" && git push --follow-tags')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

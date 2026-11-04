# 发布流程

面向维护者的清单。目标：每次发布都可复现、可核对。

## 0. 前置条件

- Windows 10 / 11 环境（构建 exe 必需）
- Python 3.9+，已安装 `pip install -e ".[dev]"`
- 工作区干净：`git status` 无未提交改动

## 1. 确定版本号

遵循语义化版本：

| 改动性质 | 版本位 |
| --- | --- |
| 不兼容的行为/接口变更 | major |
| 向下兼容的新功能 | minor |
| 向下兼容的缺陷修复 | patch |

```bash
python scripts/bump_version.py minor
```

脚本会修改 `src/keyboard_typer/__init__.py` 的 `__version__`，并把 `CHANGELOG.md` 中 `[Unreleased]` 的内容收进新版本段落。

## 2. 补全变更日志

编辑 `CHANGELOG.md` 新增的版本段落，按 `新增 / 变更 / 修复 / 移除` 分类，站在用户视角描述影响，而不是罗列 commit。

## 3. 本地验证

```bash
ruff check .
pytest
python -m keyboard_typer --version     # 应输出版本号
python -m keyboard_typer               # 手工冒烟
```

手工冒烟至少覆盖：

- [ ] 中文 + 英文 + emoji 混排能正确输入到记事本
- [ ] 换行不产生多余空行
- [ ] 重复次数 > 1 时段落之间只隔一个回车
- [ ] `F6` 开始、`F7` 暂停/继续、`ESC` 停止
- [ ] 倒计时期间切换窗口，按键落在目标窗口
- [ ] 录入中切到别的程序 → 自动暂停；切回目标窗口按 F7 → 从断点继续、不重复
- [ ] 停止后出现「从第 N 个击键继续」，点击后只补发剩余部分
- [ ] 目标窗口以管理员身份运行 → 提示权限不足且一个字符都不发
- [ ] 纯空白 / 纯换行文本可以正常录入
- [ ] 录入中直接关闭窗口 → 窗口立即消失，目标窗口不再多出字符
- [ ] 主窗口在后台时按 F6（文本为空）→ 不弹框、不抢焦点
- [ ] 关闭「绕过输入法」后英文仍可输入

## 4. 构建

```bash
python scripts/build.py
```

产物为 `dist/keyboard-typer.exe`，脚本会打印大小与 SHA256。检查版本资源是否正确写入：

```powershell
(Get-Item dist\keyboard-typer.exe).VersionInfo | Format-List ProductVersion, FileVersion, ProductName, LegalCopyright
```

应能看到当前版本号（如 `3.1.0`）、`键盘录入模拟器`、`© 2026 Biana_Zheshe. MIT License.`。

## 5. 提交与打 tag

```bash
git add -A
git commit -m "chore(release): v3.1.0"
git tag -a v3.1.0 -m "v3.1.0"
git push && git push --follow-tags
```

推送 tag 后，`.github/workflows/release.yml` 会自动：

1. 在 Windows runner 上执行 `scripts/build.py`；
2. 用 `dist/keyboard-typer.exe` 创建 GitHub Release；
3. 附上构建产物的 SHA256。

构建产物与 tag 必须来自同一 commit——如果需要重新构建，删掉 tag 重打，不要手工往旧 Release 上传新文件。

## 6. 发布后自查

- [ ] Release 说明由 `CHANGELOG.md` 对应段落粘贴，含「下载哪个文件、怎么用」
- [ ] 下载 Release 中的 exe，在干净的机器/虚拟机里双击运行一次
- [ ] 核对 Release 附件 SHA256 与本地 `dist/` 一致
- [ ] 如杀软误报，在 Release 说明里补一句说明
- [ ] README 的版本相关描述（如最低 Python 版本）是否仍然准确

## 7. 回滚

- **发布说明有误**：直接编辑 Release 文本，不必删 tag。
- **产物有严重缺陷**：删除 Release 与 tag，修复后重新走一遍流程，并在 `CHANGELOG.md` 里保留问题版本的记录并注明「已撤回」。

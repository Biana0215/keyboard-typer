# 贡献指南

感谢你愿意参与改进「键盘录入模拟器」。本文说明环境准备、代码约定、提交与发布流程，尽量让每次改动都低成本、可回溯。

参与本项目即表示你同意遵守 [行为准则](CODE_OF_CONDUCT.md)。

---

## 1. 环境准备

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11（运行与打包都需要；单元测试可在任意平台跑） |
| Python | 3.9 及以上，需包含 `tkinter`（官方安装包默认勾选） |
| 依赖 | 运行时零依赖；开发依赖为 `pytest`、`ruff`、`pyinstaller` |

```bash
git clone https://github.com/Biana0215/keyboard-typer.git
cd keyboard-typer
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

验证环境：

```bash
pytest                     # 应全部通过
ruff check .               # 应无告警
python -m keyboard_typer   # 应能打开窗口
```

---

## 2. 目录约定：新代码放哪里

| 你要做的事 | 应该改哪里 |
| --- | --- |
| 调整调度逻辑（间隔、重复、暂停语义） | `src/keyboard_typer/engine.py` |
| 换一种按键注入方式（新的 Win32 API / 新平台） | 新增 `backend` 实现，并在 `backend.py` 的工厂里注册 |
| 加系统调用 | `src/keyboard_typer/win32_input.py`（本文件是唯一的系统调用边界） |
| 加热键 | `hotkeys.py` 的 `HotkeyBinding` + `app.py` 的绑定列表 |
| 加/改界面参数 | `constants.py`（默认值、范围）→ `settings.py`（解析）→ `app.py`（控件） |
| 改界面排版或文案 | `src/keyboard_typer/app.py` |
| 改自定义控件 | `src/keyboard_typer/widgets.py` |
| 写某个版本的发布说明 | `docs/releases/vX.Y.Z.md` |

**分层红线**：`engine` / `settings` / `hotkeys` 不允许 `import tkinter`；`win32_input.py` 之外不允许直接调用 `ctypes.windll` 或 `SendInput`。这两条保证了核心逻辑可测试、可移植。

---

## 3. 代码规范

- 使用 `ruff` 统一风格（配置见 `pyproject.toml`），提交前请执行 `ruff format .` 与 `ruff check . --fix`。
- 公共函数、类、模块必须有中文文档字符串，说明「为什么这么做」而不只是「做了什么」。
- 所有新代码都要有类型注解；兼容 Python 3.9，请使用 `from __future__ import annotations` 而不是 3.10+ 的语法。
- 魔法数字一律进 `constants.py`，不要在函数里散落硬编码。
- 注释解释意图与坑，不复述代码。

---

## 4. 测试要求

- 新增或修改行为必须附带测试，测试放在 `tests/` 下。
- **不要在测试中调用真实的 `SendInput`**：用 `tests/support.py` 里的 `FakeBackend` 记录击键，验证顺序、次数与失败处理。
- 涉及线程的断言请用 `wait_until(...)` 轮询，不要写固定的 `time.sleep`，否则 CI 上容易偶发失败。
- 涉及真实键盘注入的验证（手感、目标程序兼容性）请在 PR 描述里写明你的手工验证环境。

```bash
pytest -q                 # 全量
pytest tests/test_engine.py -q
```

---

## 5. 分支与提交

- 从 `main` 切出分支：`feat/短描述`、`fix/短描述`、`docs/短描述`。
- 提交信息遵循 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/)：

| 前缀 | 用途 | 是否影响版本号 |
| --- | --- | --- |
| `feat:` | 新功能 | minor |
| `fix:` | 缺陷修复 | patch |
| `docs:` | 文档 | 否 |
| `refactor:` | 重构（不改行为） | 否 |
| `test:` | 测试 | 否 |
| `build:` / `ci:` | 构建与流水线 | 否 |
| `chore(release):` | 版本发布 | — |

示例：

```
feat(hotkeys): 支持自定义热键
fix(engine): 停止后立即重新开始会出现两个录入线程
```

破坏兼容性的改动需在提交正文里加 `BREAKING CHANGE:` 说明。

---

## 6. Pull Request 清单

- [ ] `ruff check .` 与 `pytest` 均通过
- [ ] 新行为有对应测试；修 bug 的 PR 最好先补一个能复现的用例
- [ ] 更新了 `CHANGELOG.md` 的 `[Unreleased]` 段落（用户可见的改动才需要）
- [ ] 更新了相关文档（README / docs）
- [ ] PR 描述写清楚：改了什么、为什么改、怎么验证、有没有已知副作用
- [ ] 没有提交 `dist/`、`build/`、`_archive/` 等本地产物

PR 合并后请删除远端分支。

---

## 7. 版本与发布

版本号遵循语义化版本，唯一来源是 `src/keyboard_typer/__init__.py` 的 `__version__`：

```bash
python scripts/bump_version.py patch   # 或 minor / major / 3.2.0
```

该脚本会同步修改 `__version__`、把 `[Unreleased]` 的内容收进新版本段落，并生成 `docs/releases/vX.Y.Z.md` 作为 GitHub Release 的正文草稿——发布页文案改这一份即可。之后的构建与打 tag 流程见 [docs/RELEASE.md](docs/RELEASE.md)。

---

## 8. 报告问题

提交 Issue 时请附上：Windows 版本、Python 版本（源码运行）、复现步骤、目标程序类型、以及界面状态栏的提示。涉及按键异常时，说明「绕过输入法」是开还是关。

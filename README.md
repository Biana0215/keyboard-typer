# 键盘录入模拟器 · keyboard-typer

[![CI](https://github.com/Biana0215/keyboard-typer/actions/workflows/ci.yml/badge.svg)](https://github.com/Biana0215/keyboard-typer/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Biana0215/keyboard-typer?display_name=tag)](https://github.com/Biana0215/keyboard-typer/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)](pyproject.toml)

> 把一段文本按你设定的节奏，逐字「敲」进任意 Windows 输入框。

不是剪贴板粘贴，而是通过 `SendInput` 逐字符模拟真实键盘事件，因此对只接受键盘输入、屏蔽粘贴的窗口同样有效。

![界面截图](docs/images/screenshot.png)

**典型场景**：向网页表单、考试/测评系统、ERP、远程桌面批量录入数据；录屏演示时模拟真人打字；把清单、日志、话术按节奏输入到其他软件。

---

## 功能特性

| 能力 | 说明 |
| --- | --- |
| 逐字模拟输入 | 基于 Win32 `SendInput`，与真实键盘事件同源，不依赖剪贴板 |
| 绕过输入法 | 用 `KEYEVENTF_UNICODE` 直接投递字符，中英文混排、符号、emoji 都不会被输入法拦截 |
| 真实按键模式 | 关闭「绕过输入法」后改用 `VkKeyScanW` 翻译虚拟键，适配只认真实按键的窗口 |
| 节奏可调 | 每字间隔、回车间隔、重复次数均可设置，最小可到 0 ms |
| 全流程可控 | 开始前 5 秒倒计时（留出切换窗口的时间），运行中可暂停 / 继续 / 停止 |
| 全局热键 | `F6` 开始、`F7` 暂停继续、`ESC` 停止，无需切回主窗口 |
| 失败可见 | 目标窗口权限更高导致注入被拦截时会统计次数，而不是静默丢字 |
| 零第三方依赖 | 只用标准库（`tkinter` + `ctypes`），单文件 exe 约 11 MB |

---

## 快速开始

### 方式一：下载可执行文件

1. 打开 [Releases](https://github.com/Biana0215/keyboard-typer/releases) 下载最新的 `keyboard-typer.exe`。
2. 双击运行。若出现 SmartScreen 提示，选择「更多信息 → 仍要运行」。
3. 在文本框粘贴内容 → 调整间隔 → 点「开始录入」→ 在 5 秒倒计时内切到目标输入框并点好光标。

### 方式二：从源码运行

需要 Windows 10 / 11 + Python 3.9 及以上（官方安装包自带 tkinter）。

```bash
git clone https://github.com/Biana0215/keyboard-typer.git
cd keyboard-typer
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m keyboard_typer
```

也可以直接双击仓库根目录的 `run.bat`（免安装，自动把 `src` 加入模块搜索路径）。

---

## 使用说明

界面自上而下分为四块：**使用说明 → 参数区 → 操作区（倒计时 / 按钮 / 状态）→ 文本编辑区**。

| 参数 | 默认值 | 取值范围 | 说明 |
| --- | --- | --- | --- |
| 每字间隔 | 50 ms | 0 – 2000 | 两个字符之间的等待时间；太快可能被目标程序丢字 |
| 回车间隔 | 150 ms | 0 – 5000 | 换行与轮次之间的等待时间 |
| 重复次数 | 1 | 1 – 9999 | 整段内容重复录入的次数，轮次之间自动补一个回车 |
| 绕过输入法 | 开启 | 开 / 关 | 开启时用 Unicode 注入；关闭时发送真实虚拟键序列 |

| 快捷键 | 作用 |
| --- | --- |
| `F6` | 开始录入 |
| `F7` | 暂停 / 继续 |
| `ESC` | 停止录入（不会关闭程序） |

几个细节：

- 文本中的 `\r\n`、`\n`、`\r` 都按一次回车处理，不会产生双换行。
- 重复录入时，若正文本身以换行结尾，轮次之间不再额外补回车，避免多出空行。
- 倒计时期间「暂停」不可用——此时还没开始发送按键。
- 状态栏会显示 `录入中… 120/540` 这样的进度。

---

## 工作原理

```
键盘事件 ──► TypingEngine（后台线程，按节奏调度）
                  │
                  ├─ CHAR  ──► KeyboardBackend.send_char()
                  └─ ENTER ──► KeyboardBackend.send_enter()
                                    │
                          Win32 SendInput(user32.dll)
                                    │
                              当前前台窗口
```

- **引擎与界面解耦**：`TypingEngine` 只依赖 `KeyboardBackend` 协议，可注入假后端做单元测试。
- **线程模型**：所有按键由后台线程发送，tkinter 主线程只负责界面；后台回调通过 `root.after(0, ...)` 切回主线程。
- **热键**：用 `GetAsyncKeyState` 轮询做按下沿检测，不注册系统热键，因此不会抢占其它程序的热键。
- **为什么不再用 pynput**：pynput 是第三方依赖且内部会额外起监听线程；2.0 起改为直接调用 `SendInput`，既能零依赖，也能精确控制「一次注入 N 个按键」的原子性。

更细的模块划分、扩展点与测试策略见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 项目结构

```
keyboard-typer/
├── src/keyboard_typer/        # 应用源码（可安装的包）
│   ├── __init__.py            # 版本号唯一来源
│   ├── __main__.py            # 命令行入口 python -m keyboard_typer
│   ├── app.py                 # 主窗口：界面装配 + 事件编排
│   ├── engine.py              # 录入引擎：击键展开、线程调度、状态机
│   ├── backend.py             # 键盘后端协议 + 工厂
│   ├── win32_input.py         # SendInput / GetAsyncKeyState 封装（唯一系统调用层）
│   ├── hotkeys.py             # 全局热键轮询与边沿检测
│   ├── settings.py            # 界面参数解析与校验
│   ├── widgets.py             # 带右键菜单的 Text 控件
│   └── constants.py           # 默认值、取值范围、字体配色、虚拟键码
├── tests/                     # pytest 单元测试（不依赖 Windows API）
├── packaging/                 # PyInstaller spec 与版本资源模板
├── scripts/                   # 构建脚本、版本自增脚本
├── docs/                      # 架构说明、发布流程、路线图
└── .github/                   # CI、发布工作流、Issue / PR 模板
```

---

## 开发

```bash
pip install -e ".[dev]"   # 安装 pytest / ruff / pyinstaller

ruff check .              # 代码检查
ruff format .             # 代码格式化
pytest                    # 运行测试
python scripts/build.py   # 构建 dist/keyboard-typer.exe
```

提交前请确保 `ruff check .` 与 `pytest` 均通过，CI 会在 Ubuntu 与 Windows 两个平台各跑一遍。

### 版本与发布

- 版本号唯一来源：`src/keyboard_typer/__init__.py` 中的 `__version__`。
- 版本自增与 CHANGELOG 同步：`python scripts/bump_version.py minor`。
- 发布流程：自增版本 → 补 CHANGELOG → 提交 → 打 `vX.Y.Z` tag 并推送，GitHub Actions 会自动构建 exe 并挂到 Release 上。

详见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [docs/RELEASE.md](docs/RELEASE.md)。

---

## 兼容性与已知限制

- **仅支持 Windows 10 / 11**：核心依赖 `SendInput`、`VkKeyScanW`、`GetAsyncKeyState`。
- **权限边界（UIPI）**：无法向以管理员身份运行的窗口注入按键。若必须如此，请右键以管理员身份运行本程序。
- **不适用场景**：UAC 安全桌面、锁屏界面、部分带反作弊的游戏、某些远程桌面/虚拟机的特殊输入通道。
- **真实按键模式的限制**：需要 `Ctrl` / `Alt` 组合才能打出的字符会自动回退为 Unicode 注入。
- **不模拟鼠标**，只发键盘事件。
- **杀毒软件误报**：PyInstaller 打包的 exe 常被启发式引擎误判。请从 Releases 下载并核对 SHA256，或直接从源码运行。

---

## 常见问题

**点了开始却没有任何输入？**
确认倒计时结束后光标确实位于目标输入框内；确认目标程序不是管理员权限；尝试关闭「绕过输入法」改用真实按键模式。

**中文/特殊符号输出异常？**
保持「绕过输入法」开启。关闭后字符会走键盘布局翻译，布局不匹配时可能出错。

**exe 被杀软拦截怎么办？**
这是 PyInstaller 单文件包的常见误报。可换用源码运行，或在 Releases 页面核对 SHA256 后加入信任列表。

---

## 参与贡献

欢迎提 Issue 和 PR。开始之前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [行为准则](CODE_OF_CONDUCT.md)；安全相关问题请按 [SECURITY.md](SECURITY.md) 私下报告。

后续计划见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 许可证

本项目以 [MIT License](LICENSE) 开源，Copyright © 2026 Biana_Zheshe。

## 免责声明

本工具向系统注入合成键盘事件。请仅在你有权操作的窗口与数据上使用；因使用本工具造成的任何后果（包括但不限于违反第三方服务条款、数据错误、账号风险）由使用者自行承担。

---

## English

**keyboard-typer** is a tiny Windows-only desktop utility that types a block of text into any focused window, one character at a time, with configurable per-character delay, newline delay and repeat count.

- Built on Win32 `SendInput`; no clipboard, no third-party runtime dependencies.
- IME bypass via `KEYEVENTF_UNICODE` (default) or real virtual-key mode via `VkKeyScanW`.
- Hotkeys: `F6` start, `F7` pause/resume, `ESC` stop. A 5-second countdown gives you time to switch windows.
- Requires Windows 10/11 and Python 3.9+ (only for running from source).

Download the latest `keyboard-typer.exe` from [Releases](https://github.com/Biana0215/keyboard-typer/releases). Licensed under MIT.

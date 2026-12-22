# 贡献指南

感谢你愿意参与改进「键盘录入模拟器」。本项目于 4.0.0 起由 Python/tkinter 重写为 Rust（egui/eframe）。本文说明环境准备、代码约定、测试与发布流程。参与即表示你同意遵守 [行为准则](CODE_OF_CONDUCT.md)。

---

## 1. 环境准备

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11（运行与构建都需要；纯逻辑单元测试可在任意平台跑） |
| Rust | 1.85 及以上（edition 2024），含 `rustfmt`、`clippy` |
| 链接器 | Windows 无特殊要求；GNU 工具链需含 `ld` 或 `rust-lld` |
| 运行时 | 可用的 OpenGL 驱动（eframe 使用 glow 后端） |

```bash
git clone https://github.com/Biana0215/keyboard-typer.git
cd keyboard-typer
cargo run --release             # 应能打开窗口
```

验证环境：

```bash
cargo fmt --all -- --check
cargo clippy --all-targets -- -D warnings
cargo test --all-targets        # 87 个单元测试
```

---

## 2. 目录约定：新代码放哪里

| 你要做的事 | 应该改哪里 |
| --- | --- |
| 调整调度逻辑（间隔、重复、暂停语义、锁窗、断点续录） | `src/engine.rs` |
| 换一种按键注入方式 | 新增 `KeyboardBackend` 实现并在引擎里注入 |
| 加/改系统调用 | `src/win32_input.rs`（唯一按键注入层）、`src/win32_window.rs`（窗口 / 权限查询） |
| 加/改按键标记 | `src/script.rs` 与 `src/keymap.rs` |
| 加/改热键 | `src/hotkeys.rs` 的 `default_bindings` 与 `HotkeyAction` |
| 加/改界面参数 | `src/constants.rs`（默认值、范围）→ `src/settings.rs`（解析 / 校验）→ `src/ui/panels.rs`（控件） |
| 改界面排版、主题、控件 | `src/ui/theme.rs`、`src/ui/panels.rs`、`src/ui/dialogs.rs` |
| 对话框 / 提示 / 状态机 | `src/app.rs` |
| 吉祥物动画与帧资源 | `src/ui/mascot.rs` 与 `assets/mascot/` |
| 设置持久化 | `src/persist.rs` |
| 写某个版本的发布说明 | `CHANGELOG.md` 对应版本段落（`release.yml` 会自动抽取） |

**分层红线**：`engine` / `settings` / `hotkeys` / `model` / `script` / `preview` 不依赖 egui 或 `windows` crate，可单独测试；`windows` 系统调用只出现在 `win32_input.rs`、`win32_window.rs`、`hotkeys.rs` 的 `cfg(windows)` 分支与 `main.rs` 的错误弹窗里。

---

## 3. 代码规范

- 统一使用 `cargo fmt`（rustfmt 默认风格）；提交前执行 `cargo fmt --all`。
- CI 以 `cargo clippy --all-targets -- -D warnings` 为门槛，零告警。
- 公共项写中文文档注释，解释「为什么这么做」；注释解释意图与坑，不复述代码。
- 魔法数字一律进 `constants.rs`，不要散落在函数里。
- 面向用户的文案集中在 `constants.rs` 与 `ui/`；颜色、圆角、间距集中在 `ui/theme.rs`。

---

## 4. 测试要求

- 新增或修改行为必须附带测试，优先写在对应模块的 `#[cfg(test)] mod tests` 里。
- **不要在单元测试里调用真实键盘注入**：用实现 `KeyboardBackend` / `WindowProbe` 的测试替身记录事件、模拟失败与前台窗口变化（见 `src/engine.rs` 的测试模块）。
- 涉及线程的断言用带超时的轮询，不要写固定 `sleep` 赌时序。
- 涉及真实键盘注入的手工验证（手感、目标程序兼容性）请在 PR 描述里写明环境（Windows 版本 + 目标程序 + 权限级别）。

```bash
cargo test --all-targets                 # 全量
cargo test engine::tests                 # 只跑某个模块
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

破坏兼容性的改动需在提交正文里加 `BREAKING CHANGE:` 说明。PR 合并后请删除远端分支。

---

## 6. Pull Request 清单

- [ ] `cargo fmt --all -- --check`、`cargo clippy --all-targets -- -D warnings`、`cargo test --all-targets` 均通过
- [ ] 新行为有对应测试；修 bug 的 PR 最好先补一个能复现的用例
- [ ] 更新了 `CHANGELOG.md`（用户可见的改动才需要）
- [ ] 更新了相关文档（README 等）
- [ ] PR 描述写清楚：改了什么、为什么改、怎么验证、有没有已知副作用
- [ ] 没有提交 `target/`、`.tmp/` 等本地产物

---

## 7. 版本与发布

版本号遵循语义化版本，唯一来源是 `Cargo.toml` 的 `version`（运行时经 `CARGO_PKG_VERSION` 注入标题、页面与 `--version`）。

1. 修改 `Cargo.toml` 的 `version`，并把 `CHANGELOG.md` 的 `[Unreleased]` 收进新版本段落；
2. 提交后打 tag `vX.Y.Z` 并推送；
3. `.github/workflows/release.yml` 在 `windows-latest` 上执行 fmt / clippy / 测试 / release 构建，生成 `dist/SHA256SUMS.txt` 并发布 GitHub Release（正文自动从 `CHANGELOG.md` 抽取对应版本段落）。

CI（`ci.yml`）在每次 push 与 PR 时运行同一套检查并上传 exe 产物。

---

## 8. 报告问题

提交 Issue 时请附上：Windows 版本、版本号（`keyboard-typer --version`）、复现步骤、目标程序类型，以及界面状态栏的提示。涉及按键异常时，说明「绕过输入法」是开还是关。

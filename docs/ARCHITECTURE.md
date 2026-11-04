# 架构说明

本文面向要改代码的人。目标是让「加一个功能应该改哪个文件」不再靠猜。

## 1. 设计目标

| 目标 | 落地方式 |
| --- | --- |
| 零第三方运行时依赖 | 只用标准库：`tkinter` 做界面，`ctypes` 调 Win32 |
| 核心逻辑可测 | 引擎依赖 `KeyboardBackend` 协议，测试注入假后端 |
| 系统调用只在一处 | 所有 `SendInput` / `GetAsyncKeyState` 集中在 `win32_input.py` |
| 界面可改而不动逻辑 | `app.py` 只做装配与事件转发，业务判断在 `engine` / `settings` |
| 配置不散落 | 默认值、取值范围集中在 `constants.py` |

## 2. 模块划分

```
                    ┌──────────────────────────┐
   用户操作 ───────► │ app.py                   │  tkinter 界面
   热键(F6/F7/ESC) ─┤  · 构建控件              │
                    │  · 把回调切回主线程       │
                    └───────┬──────────┬───────┘
                            │          │
              ┌─────────────▼──┐   ┌───▼─────────────┐
              │ settings.py    │   │ hotkeys.py      │
              │ 解析 & 夹取参数 │   │ 轮询 + 边沿检测  │
              └───────┬────────┘   └───┬─────────────┘
                      │ TypingJob      │ is_key_down()
              ┌───────▼────────────────▼───────┐
              │ engine.py                      │
              │ · build_strokes 展开击键序列    │
              │ · 后台线程按节奏投递            │
              │ · 状态机 + 回调                 │
              └───────┬────────────────────────┘
                      │ KeyboardBackend 协议
              ┌───────▼────────────┐
              │ win32_input.py     │  ← 唯一调用 Win32 的地方
              │ SendInput / VkKeyScanW / GetAsyncKeyState │
              └────────────────────┘
```

| 模块 | 职责 | 不做什么 |
| --- | --- | --- |
| `constants.py` | 默认参数、取值范围、字体配色、虚拟键码 | 不做逻辑 |
| `backend.py` | 定义 `KeyboardBackend` 协议与平台工厂 | 不实现具体注入 |
| `win32_input.py` | `ctypes` 结构体声明、`SendInput` 封装与按键序列构造 | 不知道「间隔」「重复」这些业务概念 |
| `engine.py` | 击键展开、节奏控制、暂停/停止、状态机 | 不碰 tkinter、不读界面 |
| `settings.py` | 把输入框字符串解析成 `TypingJob` | 不弹提示框 |
| `hotkeys.py` | 热键轮询与按下沿检测 | 不知道热键对应什么业务 |
| `widgets.py` | 带右键菜单的 `Text` | 不含业务 |
| `app.py` | 界面装配、按钮状态、错误提示 | 不直接调用 Win32 |
| `__main__.py` | 参数解析与启动 | 不含业务 |

**两条硬约束**（CI 里靠 code review 与 ruff 保证，未来可加 import-linter）：

1. `engine.py` / `settings.py` / `hotkeys.py` 不得 `import tkinter`。
2. 除 `win32_input.py` 外，不得出现 `ctypes.windll` 或 `SendInput`。

## 3. 一次录入的时序

```
用户点「开始录入」/ 按 F6
   │
   ├─ app.start_typing()        读文本框、解析参数 → TypingJob
   │                            engine.start(job)
   │                               └─ build_strokes(text, repeat) → [Stroke...]
   │                               └─ 启动 typing-worker 线程
   │
   ├─ 线程：COUNTDOWN  → on_countdown(5..1)  → app 切回主线程刷新红字
   │
   ├─ 线程：TYPING     → 逐个 Stroke：
   │                       CHAR  → backend.send_char(ch, bypass_ime=...)
   │                       ENTER → backend.send_enter()
   │                       → on_progress(i, total) → 状态栏显示 i/total
   │                       → 可中断休眠（20 ms 一片，便于快速响应停止）
   │
   └─ finally：STOPPED / FINISHED / FAILED → app 恢复按钮状态
```

跨线程规则：引擎回调在 `typing-worker` 线程里执行，`app._marshal()` 统一用 `root.after(0, ...)` 排进 Tk 事件队列，因此**只有主线程会碰控件**。`root.after` 在窗口销毁后抛 `TclError`，已被抑制。

## 4. 状态机

```
IDLE ──start──► COUNTDOWN ──倒计时结束──► TYPING ⇄ PAUSED
                                             │
                         ┌───────────────────┼───────────────────┐
                         ▼                   ▼                   ▼
                     FINISHED             STOPPED             FAILED
```

- `pause()` 只在 `TYPING` 状态生效，倒计时期间不可暂停（此时还没发任何按键）。
- 任何终止状态都会把按钮恢复到可用，并清空倒计时行。
- 同一实例可反复 `start()`；`start()` 内部会等待上一轮线程退出，避免并发发送。

## 5. 关键取舍

| 决策 | 原因 | 代价 |
| --- | --- | --- |
| 不用 `pynput` | 少一个第三方依赖；`pynput` 内部另有监听线程，节奏控制不精确 | 需要自己声明 `ctypes` 结构体 |
| 默认走 `KEYEVENTF_UNICODE` | 绕过输入法，中英文、符号、emoji 都能原样输出 | 少数只认真实按键的窗口需要关掉该选项 |
| 保留 `VkKeyScanW` 真实按键模式 | 游戏、部分远程桌面只响应硬件级按键 | 依赖键盘布局，`Ctrl`/`Alt` 组合字符会回退 Unicode |
| 热键用 `GetAsyncKeyState` 轮询 | 不注册系统热键、不抢别的程序的热键、实现简单 | 30 ms 轮询的固定开销；后台被节流时响应可能变慢 |
| 用 `threading.Event` 而不是布尔标志 | 停止能立即唤醒暂停中的等待，语义清晰 | 代码稍多几行 |
| `Stroke` 预先展开整段文本 | 进度可精确到「第 N / 总 M 次击键」，逻辑可单测 | 超长文本会多占一点内存 |
| 目前不做设置持久化 | 保持「拷走即用、不留痕迹」的便携特性 | 每次启动都是默认参数 |

## 6. 常见扩展怎么做

### 新增一个参数（例如「开始前延迟」）

1. `constants.py`：加默认值与取值范围。
2. `engine.py`：`TypingJob` 加字段，在 `_execute` 中使用。
3. `settings.py`：`TypingSettings` 加字段与解析。
4. `app.py`：加控件、在 `start_typing` 里传入。
5. `tests/`：补 `settings` 解析测试与 `engine` 行为测试。
6. `CHANGELOG.md` 的 `[Unreleased]` 记录一条。

### 新增一个热键

```python
# app.py 的 HotkeyMonitor 构造处
HotkeyBinding(VK_F8, "F8", self.clear_text),
```

`hotkeys.py` 只负责边沿检测，新增绑定不需要改它。

### 移植到其它平台

1. 新建 `macos_input.py`，实现 `send_char` / `send_enter` / `is_key_down` 三个方法（macOS 用 Quartz `CGEventCreateKeyboardEvent`，Linux 用 `uinput`）。
2. 在 `backend.create_backend()` 里按 `sys.platform` 分发。
3. 引擎、设置、热键逻辑无需改动。

## 7. 测试策略

- **纯函数**：`build_strokes`、`parse_int` 覆盖边界（空串、负数、超范围、换行变体、重复分隔）。
- **引擎**：用 `FakeBackend` + 0 延迟跑真实线程，验证顺序、暂停冻结、停止中断、失败计数、回调异常不影响主流程、可重复启动。
- **热键**：用假按键表验证按下沿只触发一次、松开再按可再次触发。
- **不测**：真实 `SendInput`。它依赖前台窗口与权限，不适合放进 CI；相关行为靠手动回归（见 `docs/RELEASE.md`）。

## 8. 代码约定

- 兼容 Python 3.9，统一 `from __future__ import annotations`。
- 中文文档字符串优先解释「为什么」；注释只写在有坑的地方。
- 数值常量不写在函数体里。
- 提交前 `ruff format .` + `ruff check .` + `pytest`。

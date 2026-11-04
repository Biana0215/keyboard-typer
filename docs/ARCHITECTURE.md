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
                    │  · 事件泵按批刷新界面     │
                    └───────┬──────────┬───────┘
                            │          │
              ┌─────────────▼──┐   ┌───▼─────────────┐
              │ settings.py    │   │ hotkeys.py      │
              │ 解析 & 夹取参数 │   │ 轮询 + 边沿检测  │
              └───────┬────────┘   └───┬─────────────┘
                      │ TypingJob      │ is_key_down()
              ┌───────▼────────────────▼───────┐
              │ engine.py                      │
              │ · count/iter_strokes 击键序列   │
              │ · estimate_seconds 预计耗时     │
              │ · 后台线程按节奏投递            │
              │ · 状态机 + 回调                 │
              └───────┬────────────────────────┘
                      │ KeyboardBackend / WindowProbe 协议
              ┌───────▼────────────────────┐
              │ win32_input.py   注入层     │  ← SendInput 只在这里
              │ win32_window.py  只读窗口信息│
              └────────────────────────────┘
```

| 模块 | 职责 | 不做什么 |
| --- | --- | --- |
| `constants.py` | 默认参数、取值范围、字体配色、虚拟键码 | 不做逻辑 |
| `backend.py` | 定义 `KeyboardBackend` / `WindowProbe` 协议与平台工厂 | 不实现具体注入 |
| `win32_input.py` | `ctypes` 结构体声明、`SendInput` 封装与按键序列构造 | 不知道「间隔」「重复」这些业务概念 |
| `win32_window.py` | 只读的窗口/进程查询（前台窗口、进程 ID、标题、完整性级别）与提权重启 | 不注入任何输入；「该不该暂停/拦截」的判断留在 engine |
| `engine.py` | 击键展开、节奏控制、暂停/停止、状态机 | 不碰 tkinter、不读界面 |
| `settings.py` | 把输入框字符串解析成 `TypingJob` | 不弹提示框 |
| `hotkeys.py` | 热键轮询与按下沿检测 | 不知道热键对应什么业务 |
| `pump.py` | 线程安全的事件队列：合并高频进度、按批分发、关闭即停 | 不碰 tkinter，由 app 定时驱动 |
| `widgets.py` | 带右键菜单的 `Text`（撤销/重做、只读切换） | 不含业务 |
| `app.py` | 界面装配、按钮状态、错误提示 | 不直接调用 Win32 |
| `__main__.py` | 参数解析与启动 | 不含业务 |

**两条硬约束**（CI 里靠 code review 与 ruff 保证，未来可加 import-linter）：

1. `engine.py` / `settings.py` / `hotkeys.py` / `pump.py` 不得 `import tkinter`——界面只存在于 `app.py` 与 `widgets.py`。
2. `ctypes` 只允许出现在 `win32_*.py`；`SendInput` 只允许出现在 `win32_input.py`，`win32_window.py` 只做只读查询（前台窗口、进程 ID、标题、完整性级别）。

## 3. 一次录入的时序

```
用户点「开始录入」/ 按 F6
   │
   ├─ app.start_typing()        读文本框、解析参数 → TypingJob
   │                            engine.start(job, offset=0)
   │                               └─ count_strokes(text, repeat) → 总数（不展开列表）
   │                               └─ 启动 typing-worker 线程
   │                            （续录时 offset=上次断点，只补发后缀）
   │
   ├─ 线程：COUNTDOWN  → on_countdown(5..1)  → 事件泵 → 主线程刷新红字
   │
   ├─ 线程：锁定目标   → probe 采样前台 hwnd + pid（此时才采样，给用户切窗时间）
   │                       目标就是本程序 → on_error → FAILED，一击不发
   │                       目标完整性级别更高 → on_privilege_blocked → FAILED，一击不发
   │
   ├─ 线程：TYPING     → iter_strokes(start=offset) 惰性产出 Stroke：
   │                       → 先查前台 pid；≠ 目标 pid 则 PAUSED + on_target_lost
   │                       CHAR  → backend.send_char(ch, bypass_ime=...)
   │                       ENTER → backend.send_enter()
   │                       → on_progress(绝对下标, total) → 状态栏显示 i/total 与约剩时间
   │                       → 每发一个击键推进 _cursor（断点位置）
   │                       → 可中断休眠（20 ms 一片，便于快速响应停止）
   │
   └─ finally：STOPPED / FINISHED / FAILED → app 恢复按钮状态
```

跨线程规则：引擎回调在 `typing-worker` 线程里执行，只做一件事——把事件 `put` 进
`pump.EventPump`。主线程每 `PUMP_INTERVAL_MS`（33 ms）`drain` 一次，因此**只有主线程会碰
控件，也从不从 worker 线程调用 `root.after`**。

### 3.1 事件泵

| 环节 | 做法 |
| --- | --- |
| 投递 | worker 侧回调只 `put(key, *args)`，不读控件、不捕获界面状态 |
| 分发 | 主线程按 key 查 `app._handlers`，异常在单个事件内吞掉，不影响同批其它事件 |
| 合并 | `latest_only=True` 的进度事件两次 drain 之间只留最新一条 |
| 顺序 | 非进度事件严格保序；攒下的进度在后续非进度事件之前补发，队尾的最后一条必发 |
| 关闭 | `pump.close()` 之后 `put` / `drain` 都是空操作，同时 `after_cancel` 掉定时器 |

进度合并让界面刷新频率与击键速度解耦：0 ms 间隔打两万字，实际只刷新个位数次。

## 4. 状态机

```
IDLE ──start──► COUNTDOWN ──倒计时结束──► TYPING ⇄ PAUSED
                                             │
                         ┌───────────────────┼───────────────────┐
                         ▼                   ▼                   ▼
                     FINISHED             STOPPED             FAILED
```

- `pause()` 只在 `TYPING` 状态生效，倒计时期间不可暂停（此时还没发任何按键）。
- 进入 `PAUSED` 有两个来由：用户按 F7 / 目标窗口失焦。后者不自动恢复；`resume()` 会先重新校验前台进程，没切回就保持暂停并再提示一次。
- 进入 `FAILED` 有三个来由：目标是本程序、目标完整性级别更高、只投递了一部分按键。前两个一击不发，最后一个已经进入系统队列，只能中止本轮。
- 任何终止状态都会把按钮恢复到可用，并清空倒计时行。
- 同一实例可反复 `start()`；`start()` 内部会等待上一轮线程退出，避免并发发送。
- 停止或失败后 `resume_offset` 指向下一个未处理的击键；`start(job, offset=断点)` 从那里继续，不会重放已发送的分隔回车。
- 倒计时 / 录入 / 暂停期间源文本只读、清空按钮禁用；进入终止状态后恢复，避免录到一半内容被改。

## 5. 关键取舍

| 决策 | 原因 | 代价 |
| --- | --- | --- |
| 不用 `pynput` | 少一个第三方依赖；`pynput` 内部另有监听线程，节奏控制不精确 | 需要自己声明 `ctypes` 结构体 |
| 默认走 `KEYEVENTF_UNICODE` | 绕过输入法，中英文、符号、emoji 都能原样输出 | 少数只认真实按键的窗口需要关掉该选项 |
| 保留 `VkKeyScanW` 真实按键模式 | 游戏、部分远程桌面只响应硬件级按键 | 依赖键盘布局，`Ctrl`/`Alt` 组合字符会回退 Unicode |
| 热键用 `GetAsyncKeyState` 轮询 | 不注册系统热键、不抢别的程序的热键、实现简单 | 30 ms 轮询的固定开销；后台被节流时响应可能变慢 |
| 目标窗口按进程 ID 锁定 | 同一个程序换窗口（对话框、UWP 重挂载）句柄会变、pid 不会 | 每次击键前多一次 `GetForegroundWindow`；同一进程的其它窗口无法区分 |
| 用 `threading.Event` 而不是布尔标志 | 停止能立即唤醒暂停中的等待，语义清晰 | 代码稍多几行 |
| `Stroke` 惰性生成 | 进度仍可精确到「第 N / 总 M 次击键」，逻辑可单测；内存只与文本长度相关，与重复次数无关 | 每次击键现场构造一个 `Stroke`（开销可忽略）；`build_strokes` 仍保留，但只建议给小任务或测试用 |
| 断点续录按击键下标 | 只补发后缀，不重放已发送的分隔回车；进度与断点共用一套下标 | 正文或参数一变，断点即作废，只能从头重来 |
| 只重试「完全没投递」 | 一个事件都没进队列时重发是安全的，偶发失败不该丢字 | 部分投递已进入系统队列，重发会重复输入，只能中止本轮 |
| 热键触发的提示不弹模态框 | 弹框会把用户已经切好的目标窗口顶掉，等于毁掉这次录入 | 主窗口不在前台时，空文本/引擎忙只能从状态栏看到 |
| 事件泵（`queue.Queue` + 33 ms 批量 drain） | worker 线程完全不碰 Tk；进度刷新频率与击键速度解耦，0 ms 间隔下也不会堆积几万条事件 | 状态变化最多晚一个周期（33 ms）；两次 drain 之间的中间进度不展示，只留最新一条 |
| 剩余时间按比例折算 | `on_progress` 里只做一次乘除，不在高频回调里扫正文 | 估算按标称间隔线性外推，暂停、重试、系统计时精度都会让它偏乐观 |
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

- **纯函数**：`build_strokes` / `count_strokes` / `estimate_seconds`、`parse_int` 覆盖边界（空串、负数、超范围、换行变体、重复分隔、0 延迟）。
- **事件泵**：手动 `drain`，验证进度只留最新一条、最后一次必达、非进度事件保序、关闭后不再分发。
- **引擎**：用 `FakeBackend` + 0 延迟跑真实线程，验证顺序、暂停冻结、停止中断、失败计数、回调异常不影响主流程、可重复启动。
- **界面**：`tests/test_ui.py` 用真实 Tk（无显示环境自动 skip）覆盖只读切换、清空确认、倒计时参数、事件泵分发与统计行防抖。
- **热键**：用假按键表验证按下沿只触发一次、松开再按可再次触发。
- **不测**：真实 `SendInput`。它依赖前台窗口与权限，不适合放进 CI；相关行为靠手动回归（见 `docs/RELEASE.md`）。

## 8. 代码约定

- 兼容 Python 3.9，统一 `from __future__ import annotations`。
- 中文文档字符串优先解释「为什么」；注释只写在有坑的地方。
- 数值常量不写在函数体里。
- 提交前 `ruff format .` + `ruff check .` + `pytest`。

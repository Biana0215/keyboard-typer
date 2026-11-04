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
              │ · iter_program 流式 Step 程序   │
              │ · count_strokes 规模与预计耗时  │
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
| `constants.py` | 默认参数、取值范围、字体配色、虚拟键码、修饰键按下顺序 | 不做逻辑 |
| `model.py` | `Stroke` / `Step` / `TypingJob` 数据结构，以及「正文 / 逐行 → Step 程序」的展开规则 | 不含状态机、不碰 tkinter / ctypes |
| `keymap.py` | 按键名 ↔ 虚拟键码（`resolve` / `display`） | 不判断「哪个键对应什么动作」 |
| `script.py` | `{TAB}` / `{CTRL+A}` / `{WAIT 500}` → Step 程序；无法识别一律按字面量保留并记 warning | 不发按键、不碰 tkinter |
| `preview.py` | 预览数据（截断、warning 汇总、预计耗时）与只读面板 | 纯数据层不导入 tkinter；面板不发按键 |
| `backend.py` | 定义 `KeyboardBackend` / `WindowProbe` 协议与平台工厂 | 不实现具体注入 |
| `win32_input.py` | `ctypes` 结构体声明、`SendInput` 封装、字符与组合键序列构造 | 不知道「间隔」「重复」这些业务概念 |
| `win32_window.py` | 只读的窗口/进程查询（前台窗口、进程 ID、标题、完整性级别）与提权重启 | 不注入任何输入；「该不该暂停/拦截」的判断留在 engine |
| `engine.py` | 消费 Step 程序、节奏控制、暂停/停止、状态机；逐行模式额外回调 `on_line` | 不碰 tkinter、不读界面、不认识「行」以外的业务概念 |
| `settings.py` | 把输入框字符串解析成 `TypingJob` | 不弹提示框 |
| `hotkeys.py` | 热键轮询与按下沿检测 | 不知道热键对应什么业务 |
| `pump.py` | 线程安全的事件队列：合并高频进度、按批分发、关闭即停 | 不碰 tkinter，由 app 定时驱动 |
| `widgets.py` | 带右键菜单的 `Text`（撤销/重做、只读切换） | 不含业务 |
| `app.py` | 界面装配、按钮状态、错误提示 | 不直接调用 Win32 |
| `__main__.py` | 参数解析与启动 | 不含业务 |

**两条硬约束**（CI 里靠 code review 与 ruff 保证，未来可加 import-linter）：

1. `engine.py` / `settings.py` / `hotkeys.py` / `pump.py` / `model.py` / `keymap.py` / `script.py` 不得 `import tkinter`——界面只存在于 `app.py` 与 `widgets.py`。`settings.py` 依赖的是 `model.py` 而不是 `engine.py`，避免「参数解析」反向拖进整个调度引擎。
2. `ctypes` 只允许出现在 `win32_*.py`；`SendInput` 只允许出现在 `win32_input.py`，`win32_window.py` 只做只读查询（前台窗口、进程 ID、标题、完整性级别）。

### 2.1 按键标记（`script.py`）

默认关闭；开启后正文里的花括号按下面的语法解释，其余字符原样输入。

| 写法 | 含义 |
| --- | --- |
| `{TAB}` / `{CTRL+A}` / `{CTRL+ALT+DEL}` | 按键或组合键；名字由 `keymap.resolve` 解析，大小写不敏感 |
| `{TAB 3}` / `{CTRL+A 2}` | 重复 1–100 次 |
| `{WAIT 500}` | 等待 500 毫秒（0–60000） |
| `{{` / `}}` | 字面量 `{` / `}` |
| `回车` `制表` `退格` `删除` `上` `下` `左` `右` `空格` | 中文别名，可作主键，如 `{CTRL+回车}` |

解析契约：

- **绝不静默丢字符**：未知标记、越界次数、未闭合 `{`、嵌套 `{` 都整段按字面量保留，并记一条 `ParseWarning(position, token, message)`；`position` 是原始文本下标。
- 连续文本合并成一个 `text` Step（预览省内存），执行时仍逐字符发送。
- 换行（`\n` / `\r\n` / `\r`）一律变成 `key` Step（`VK_RETURN`）。
- `ParseResult.action_count` 与引擎的进度总数同口径；`char_count` 只数文本字符；`has_actions` 表示「有动作可执行」（空文本为 `False`）。

**界面与引擎怎么接**

| 环节 | 做法 |
| --- | --- |
| 开关关闭 | `engine.start(job)` 不传 `program`，走旧的逐字展开，序列与旧版本逐项一致（有测试对拍 `build_strokes`） |
| 开关开启 | `app` 只解析一次，把 `ParseResult.steps` 作为 `program` 传给 `engine.start`；重复轮次由 `model.iter_repeated` 复用同一批 Step |
| warnings | 只留在界面层：开始前确认框列前 5 条、预览面板完整展示，引擎不关心 |
| 总数 | 公式计算（`count_strokes` / `count_repeated`），不遍历展开后的动作——否则 20 万字 × 9999 次会在「任务过大」拦截之前先卡十几分钟 |
| 预览 | `preview.build_preview` 是纯函数；`preview.show_preview` 内部才延迟导入 tkinter，保证无 Tk 的 CI 仍能测数据层 |

### 2.2 逐行模式（`model.build_line_program`）

| 环节 | 做法 |
| --- | --- |
| 切分 | `str.splitlines()`，`\n` / `\r\n` / `\r` 都按一行；参数也接受已经切好的行列表 |
| 过滤 | 默认跳过空白行与 `#` 开头的行（`lstrip` 后判断）；两个开关互相独立，关掉后这些行照常执行 |
| 行内容 | 每行调用 `script.parse_script`——**行模式不关闭按键语法**；warning 保留原始行号 |
| 行尾动作 | `none` 或键名；键名复用 `keymap.resolve`（含中文别名），最后一行由 `act_on_last` 决定是否执行 |
| 行间等待 | 非最后一行的动作之后插入 `wait_step`；最后一行的动作之后不再等待 |
| 行号 | `LineProgram.line_starts` 记录每行第一个动作的 0 基下标，长度等于处理过的行数 |
| 进度 | 引擎照旧按动作总数推进；提供 `line_starts` 时才回调 `on_line(index, total)`，续录时先跳到断点所在行再开始报 |
| 总数与预览 | 与整段模式共用 `count_repeated` / `build_preview_for_steps`，只是输入的 Steps 换成逐行程序 |

### 2.3 `model` / `keymap` / `script` 的职责边界

三个模块都在「正文 → Step」这条链上，但关注点不同。判断一段代码该写在哪里，看它回答的是哪个问题：

```
script.py ──查名字──► keymap.py      「这个键名对应哪个键码？」
    │
    └──造 Step──► model.py           「一个动作长什么样、轮次怎么展开？」
engine.py ──只消费──► model.Step     「按什么节奏发出去？」（不认识键名与语法）
```

| 模块 | 只负责 | 明确不做 | 要加东西时改哪 |
| --- | --- | --- | --- |
| `model.py` | `Step` / `Stroke` / `TypingJob` 的形状与构造器；`iter_program` / `iter_repeated` / `build_line_program` 的展开规则 | 不认识键名、不认识花括号语法、不判断某个键是否合法 | 新的动作类型（如鼠标）→ 加 `Step.kind` + 引擎执行 + backend 方法 |
| `keymap.py` | 按键名 → 虚拟键码的唯一一张表，`resolve` / `display` | 不知道 `Step`、不知道标记语法、不决定「这个键能不能重复」 | 新的键名或别名 → `NAME_TO_VK` / `ALIASES` |
| `script.py` | 花括号切词、转义、次数与等待范围、warning；把标记翻译成 `Step` | 不发按键、不碰 tkinter、不 import engine、不自己维护 VK 表 | 新的标记语法 → `_parse_token`；新键名仍放 `keymap` |

依赖方向（违反会形成环或把解析拖进引擎）：

1. `model.py` 不 import `script.py` / `keymap.py`。唯一例外是 `build_program(parse_keys=True)`——它在函数内延迟导入 `script` 以避免循环依赖；`iter_program` 这条主路径完全不碰解析器。
2. `script.py` 可以用 `model` 的构造器与 `keymap.resolve`，但不得 import `engine`：「语法能产出什么动作」与「动作怎么发出去」必须分开。
3. `engine.py` 只 import `model`，不知道 `script` / `keymap` 的存在；它执行的是 `Step`，不是标记文本。
4. 键码只允许出现在 `keymap.py` 与 `constants.py`（后者只保留业务代码直接引用的一小部分）；在 `script.py` 里写 `0x41` 这类字面量属于越界。

## 3. 一次录入的时序

```
用户点「开始录入」/ 按 F6
   │
   ├─ app.start_typing()        读文本框、解析参数 → TypingJob
   │                            整段 + 解析开启：parse_script → program + warnings
   │                            逐行：build_line_program → program + line_starts
   │                            engine.start(job, offset=0, program=program, line_starts=...)
   │                               └─ count_strokes / count_repeated → 总数（公式，不遍历）
   │                               └─ 启动 typing-worker 线程
   │                            （续录时 offset=上次断点，只补发后缀）
   │
   ├─ 线程：COUNTDOWN  → on_countdown(5..1)  → 事件泵 → 主线程刷新红字
   │
   ├─ 线程：锁定目标   → probe 采样前台 hwnd + pid（此时才采样，给用户切窗时间）
   │                       目标就是本程序 → on_error → FAILED，一击不发
   │                       目标完整性级别更高 → on_privilege_blocked → FAILED，一击不发
   │
   ├─ 线程：TYPING     → 有 program 时 iter_repeated(program)，否则 iter_program(text)
   │                     → 再拆成单动作：
   │                       → 先查前台 pid；≠ 目标 pid 则 PAUSED + on_target_lost
   │                       TEXT  → 逐字符 backend.send_char(ch, bypass_ime=...)
   │                       KEY   → backend.send_key(vk, mods)，repeat 拆成多次
   │                       WAIT  → 只睡 seconds，不产生任何按键
   │                       → on_progress(绝对下标, total) → 状态栏显示 i/total 与约剩时间
   │                       → 每处理一个动作推进 _cursor（断点位置）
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
| `Step` 程序惰性生成 | 进度仍可精确到「第 N / 总 M 个动作」，逻辑可单测；内存只与文本长度相关，与重复次数无关 | 每个动作现场构造一个 `Step`（开销可忽略）；总数必须用公式算（`count_strokes` / `count_repeated`），逐条数会在超大任务上假死 |
| 解析默认关闭、解析结果由界面传入引擎 | 不开启时引擎完全走旧路径，序列与旧版本逐项一致；开启时解析只在界面做一次，warnings 也留在界面，引擎只管执行 | `TypingJob` 不记录解析开关，断点是否可复用依赖 `TypingSettings.parse_keys` 参与比较 |
| 逐行模式复用 parser 与引擎 | 不新增执行路径：每行先 `parse_script`，再由同一个引擎消费 Step；行号只是额外的 `on_line` 回调 | `TypingJob` 不带行信息，`line_starts` 通过 `start()` 传入；`LineSettings` 参与断点匹配，改行尾动作会让断点作废 |
| 预览以 Step 为行、动作数为上限 | 一个合并的长文本片段只占一行，300 行能覆盖很长的正文，也不会把文本从中间切开 | 最后一行可能超过 300 个动作；面板要注明「已显示前 N 个动作」 |
| 文本仍逐字符注入 | 保持 3.1 的节奏与失败重试粒度：每个字符单独统计成功/失败、单独重试 | 一个 `text` Step 即使带多字符也要拆开，不能整段「粘贴」 |
| 断点续录按动作下标 | 只补发后缀，不重放已发送的分隔回车；进度与断点共用一套下标 | 下标是「第几个动作」而不是「第几个字符」，有 `wait` 时两者不同；正文或参数一变，断点即作废 |
| 只重试「完全没投递」 | 一个事件都没进队列时重发是安全的，偶发失败不该丢字 | 部分投递已进入系统队列，重发会重复输入，只能中止本轮 |
| 热键触发的提示不弹模态框 | 弹框会把用户已经切好的目标窗口顶掉，等于毁掉这次录入 | 主窗口不在前台时，空文本/引擎忙只能从状态栏看到 |
| 事件泵（`queue.Queue` + 33 ms 批量 drain） | worker 线程完全不碰 Tk；进度刷新频率与击键速度解耦，0 ms 间隔下也不会堆积几万条事件 | 状态变化最多晚一个周期（33 ms）；两次 drain 之间的中间进度不展示，只留最新一条 |
| 剩余时间按比例折算 | `on_progress` 里只做一次乘除，不在高频回调里扫正文 | 估算按标称间隔线性外推，暂停、重试、系统计时精度都会让它偏乐观 |
| 目前不做设置持久化 | 保持「拷走即用、不留痕迹」的便携特性 | 每次启动都是默认参数 |

## 6. 常见扩展怎么做

### 新增一个参数（例如「开始前延迟」）

1. `constants.py`：加默认值与取值范围。
2. `model.py`：`TypingJob` 加字段（`engine` 与 `settings` 共用这一份定义），并在 `engine._execute` 中使用。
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

1. 新建 `macos_input.py`，实现 `send_char` / `send_enter` / `send_key` / `is_key_down` 四个方法（macOS 用 Quartz `CGEventCreateKeyboardEvent`，Linux 用 `uinput`）。
2. 在 `backend.create_backend()` 里按 `sys.platform` 分发。
3. 引擎、设置、热键逻辑无需改动。

## 7. 测试策略

- **纯函数**：`build_strokes` / `build_program` / `count_strokes` / `count_steps` / `estimate_seconds`、`parse_int` 覆盖边界（空串、负数、超范围、换行变体、重复分隔、0 延迟）；纯文本程序与旧击键序列逐项比对。
- **按键名**：`keymap` 的键码逐个对 Win32 字面值，`NAME_TO_VK` 与 `VK_TO_NAME` 严格互逆，别名不与标准名撞车。
- **标记解析**：`script` 覆盖转义、未知、未闭合、嵌套、重复与 WAIT 边界、组合键顺序、中文别名，以及「段内每个字符都能还原」的 JSON 正文；异常输入（`²`、超长数字）只降级成 warning，不能让解析器抛异常。
- **逐行程序**：`build_line_program` 覆盖空行 / 注释开关、CRLF、行尾动作（回车 / Tab / 键名 / 中文别名）、末行动作、行间等待、行内标记与带行号的 warning；引擎侧覆盖 `on_line` 顺序、断点续录从断点所在行开始、未提供 `line_starts` 时不触发。
- **预览数据**：`preview.build_preview` 是纯函数，覆盖行文案、300 动作截断、warning 上限与溢出计数、含重复与分隔回车的预计耗时；并用子进程确认模块级不导入 tkinter。
- **事件泵**：手动 `drain`，验证进度只留最新一条、最后一次必达、非进度事件保序、关闭后不再分发。
- **引擎**：用 `FakeBackend` + 0 延迟跑真实线程，验证顺序、暂停冻结、停止中断、失败计数、回调异常不影响主流程、可重复启动；`wait` / `key repeat` 用显式 `program=` 验证，并有一组「不传 program 时与 `build_strokes` 逐项一致」的对拍。
- **组合键**：替换 `win32_input._send` 后检查 `send_key` 构造的 `INPUT` 顺序（修饰键 Ctrl → Alt → Shift → Win 按下、逆序松开）与返回值语义。
- **界面**：`tests/test_ui.py` 用真实 Tk（无显示环境自动 skip）覆盖只读切换、清空确认、倒计时参数、事件泵分发、统计行防抖，以及解析开关默认关闭、标记提示条显隐、开启解析后真的发送按键、未知标记的确认与取消、预览按钮的数据接线与面板可创建；逐行模式覆盖默认整段与控件禁用、按行发送与行尾动作、全被跳过时的提示、行号事件与逐行预览。
- **热键**：用假按键表验证按下沿只触发一次、松开再按可再次触发。
- **不测**：真实 `SendInput`。它依赖前台窗口与权限，不适合放进 CI；相关行为靠手动回归（见 `docs/RELEASE.md`）。

## 8. 代码约定

- 兼容 Python 3.9，统一 `from __future__ import annotations`。
- 中文文档字符串优先解释「为什么」；注释只写在有坑的地方。
- 数值常量不写在函数体里。
- 提交前 `ruff format .` + `ruff check .` + `pytest`。

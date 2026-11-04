# AI 迭代提示词：3.0.0 → 4.0.0

这份文档把 3.0.0 到 4.0.0 拆成 25 个可以独立交给 AI 执行的小步骤。每一步都是一段可直接复制的提示词；配合「通用上下文」一起粘贴即可。

## 先说明一件事

本项目零第三方运行时依赖，没有传统意义上的依赖漏洞面。这里说的「漏洞」主要指四类会真实伤害用户的缺陷：

- 数据被写到错误窗口，且无法撤回；
- 长文本或高重复次数导致崩溃、假死；
- 权限失败时只有一句「被拦截」，用户无法定位；
- 正文隐私泄漏（落盘、日志、剪贴板残留）。

阶段 0 的审计要用证据确认这些问题，不要为了凑数把设计取舍写成漏洞。

## 使用方式

1. 用能读写仓库、能跑 `pytest` 的 AI（WorkBuddy、Claude Code、Cursor 等），不要用只能聊天的窗口。
2. 一步一个对话。不要把多个步骤塞进同一次请求。
3. 每次粘贴顺序：**通用上下文 → 该步骤提示词**。
4. AI 改完后，让它跑验收命令并自评；再用文末「评审提示词」复查一遍。
5. 你确认后再自己 commit，提交信息用 Conventional Commits（如 `feat(engine): 锁定目标窗口，焦点漂移时自动暂停`）。
6. 测试不绿就不要进入下一步；用文末「故障回退提示词」收口。
7. 版本号只在 1.7、2.6、3.4、4.7 四个发布步骤里改，其余步骤只写 `[Unreleased]`。

分支建议：每个大版本一条分支，例如 `feat/3.1-safety`、`feat/3.2-input-model`。

## 步骤总览

| 步骤 | 版本 | 主题 | 改动面 | 依赖 | 状态 |
| --- | --- | --- | --- | --- | --- |
| 0 | — | 基线校准与缺陷审计 | 小 | — | 待做 |
| 1.1 | 3.1.0 | 流式击键 + 输入上限 | 中 | 0 | 待做 |
| 1.2 | 3.1.0 | 目标窗口锁定 + 切窗暂停 | 中 | 1.1 | 待做 |
| 1.3 | 3.1.0 | 断点续录 | 中 | 1.1 | 待做 |
| 1.4 | 3.1.0 | 失败重试 + 权限预检 | 中 | 1.2 | 待做 |
| 1.5 | 3.1.0 | 交互缺陷修复 | 小 | — | 待做 |
| 1.6 | 3.1.0 | ETA + 倒计时 + 事件泵 | 中 | 1.1 | 待做 |
| 1.7 | 3.1.0 | 发布 3.1.0 | 小 | 1.1–1.6 | 待做 |
| 2.1 | 3.2.0 | 抽出 model.py + keymap.py | 小 | 1.7 | 待做 |
| 2.2 | 3.2.0 | Step 模型 + send_key | 大 | 2.1 | 待做 |
| 2.3 | 3.2.0 | 按键标记解析器 | 中 | 2.2 | 待做 |
| 2.4 | 3.2.0 | 击键预览 + 开关 | 中 | 2.3 | 待做 |
| 2.5 | 3.2.0 | 逐行 / 批量模式 | 中 | 2.4 | 待做 |
| 2.6 | 3.2.0 | 发布 3.2.0 | 小 | 2.1–2.5 | 待做 |
| 3.1 | 3.3.0 | 参数持久化 + 预设 | 中 | 2.6 | 待做 |
| 3.2 | 3.3.0 | 自定义热键 + 可禁用 | 中 | 3.1 | 待做 |
| 3.3 | 3.3.0 | 节奏精度 + 拟人抖动 | 小 | 3.1 | 待做 |
| 3.4 | 3.3.0 | 发布 3.3.0 | 小 | 3.1–3.3 | 待做 |
| 4.1 | 4.0.0 | HiDPI + 图标 | 中 | 3.4 | 待做 |
| 4.2 | 4.0.0 | 剪贴板兼容模式 | 中 | 2.2 | 待做 |
| 4.3 | 4.0.0 | CLI + 双产物 | 中 | 2.5 | 待做 |
| 4.4 | 4.0.0 | 真托盘（可选，高风险） | 大 | 3.2 | 待做 |
| 4.5 | 4.0.0 | 签名 / winget / onedir | 中 | 4.3 | 待做 |
| 4.6 | 4.0.0 | 语法默认开启 + 文档收尾 | 小 | 2.4 | 待做 |
| 4.7 | 4.0.0 | 发布 4.0.0 | 小 | 全部 | 待做 |

---

## 通用上下文（每次必贴）

```text
【项目】keyboard-typer（键盘录入模拟器），Windows 10/11 桌面工具：把文本按设定节奏逐字注入任意前台窗口。当前版本 3.0.0，零第三方运行时依赖。

【仓库】当前工作目录就是仓库根目录。源码在 src/keyboard_typer/，测试在 tests/，文档在 docs/。先读 README.md、docs/ARCHITECTURE.md、docs/ROADMAP.md、CHANGELOG.md，再读你要改的模块和对应测试。不要凭猜测改代码。

【硬约束，必须遵守】
1. 兼容 Python 3.9+；不得引入第三方运行时依赖（标准库 + tkinter + ctypes）。
2. engine.py / settings.py / hotkeys.py / model.py / script.py / config.py 不得 import tkinter。
3. 只有 win32_*.py 允许调用 ctypes；SendInput 只允许出现在 win32_input.py。
4. 测试不得调用真实 SendInput、真实键盘、真实剪贴板；统一扩展 tests/support.py 里的 FakeBackend / FakeProbe / FakeClipboard。
5. 不启用 DPI 感知，直到步骤 4.1 明确要求。
6. 不记录、不上传、不持久化用户录入的正文。
7. 不尝试绕过 UIPI、UAC 安全桌面、反作弊或任何平台风控。
8. 不为了通过测试而修改已有断言；如果确实要改，先说明理由并单独列出。

【工程规范】
- 中文 docstring / 注释 / 文档，英文标识符。
- 新常量进 constants.py 或对应的 keymap.py / config.py，不要写在函数体里。
- 新文件统一 from __future__ import annotations。
- 每个用户可见改动在 CHANGELOG.md 的 [Unreleased] 记一条，站在用户视角写。
- 版本号唯一来源是 src/keyboard_typer/__init__.py 的 __version__。
- 提交信息用 Conventional Commits；但本步不要 commit、不要 tag、不要 push，由我 review 后操作。

【本步收尾】
1. 运行并贴出：python -m pytest、python -m ruff check .、python -m ruff format --check .
2. 汇报：变更文件清单、关键设计决定、新增/修改的测试及它们能捕获的失败、验收结果、遗留风险、需要我手工验证的项。
3. 如果发现需求与现状冲突，先停下来说明，不要自行扩大范围。
4. 只完成本步，不要顺手重构无关模块，不要提前实现后续步骤。
```

---

## 阶段 0：基线校准与缺陷审计

```text
你是本仓库的技术负责人。先不要改任何代码，也不要改版本号。

任务：通读 README.md、docs/ARCHITECTURE.md、docs/ROADMAP.md、CHANGELOG.md、pyproject.toml、src/keyboard_typer/ 全部模块、tests/ 全部测试；运行 pytest 与 ruff，确认基线。

产出 docs/AUDIT.md，包含四部分：
1. 现状摘要：模块与行数、测试数量、运行时依赖、构建与发布链路。
2. 缺陷表：编号 / 严重级别（P0–P3）/ 位置（file:line）/ 现象 / 复现步骤 / 影响 / 对应修复步骤号（见 docs/AI_PROMPTS.md）。
3. 安全与隐私核查：是否有网络调用、动态执行、日志落盘、正文外泄、剪贴板残留、UIPI 绕过。每条结论必须给证据（文件与行号），没有就写“未发现”。
4. 设计取舍清单：明确哪些是刻意选择（例如不做鼠标模拟、不做设置持久化），避免后续被当成缺陷改掉。

重点核查以下项，但不要预设结论，逐条验证：
- build_strokes 在 TypingEngine.start 里于 Tk 主线程全量构建 list[Stroke]，且无长度上限；1 万字 × 9999 次是否会 OOM 或冻结界面。
- 不持有目标窗口句柄：倒计时结束后切错窗口是否会静默误输入；点开始后忘记切窗是否会打进本程序自己的文本框。
- 按 F6 且文本为空时，messagebox 是否会把主窗口提到前台，打断用户已切好的目标窗口。
- 0ms 间隔下每个击键一次 root.after(0, ...)，是否压垮 Tk 事件队列；从 worker 线程调用 root.after 是否属于可靠的线程用法。
- on_close 里 stop() 后立即 destroy，daemon 线程是否可能继续发包。
- 纯空白文本是否被 content.strip() 拒绝；Text 开了 undo 却未绑定 Ctrl+Z/Y；运行中能否编辑或清空源文本。
- win32_input._send 只返回 bool，部分成功（0 < inserted < total）是否被当成完全失败。
- stop() 后立刻 start() 是否存在最长 0.2s 的“引擎正忙”竞态。
- \t 在 Unicode 模式与 VkKeyScanW 真实按键模式下的语义差异；输入法组词状态下的未定义行为。
- HotkeyMonitor.reset() 是否从未被调用，启动时按住 F6 是否会立即触发；热键轮询失败是否只提示一次。

要求：每条结论必须有文件与行号；无法复现的标“待确认”，不要猜测；不要修改代码、不要新增依赖、不要改版本号。最后给出一个“建议修复顺序”，说明为什么先做 1.1 再做 1.3。
```

---

## 阶段 1：3.1.0 安全阀

### 步骤 1.1 流式击键 + 输入上限

```text
目标：把击键序列从“全量列表”改为“可计算总数 + 惰性生成”，并加上输入上限，消除大文本 OOM 与主线程冻结。

现状：engine.build_strokes 在 TypingEngine.start 里被调用，而 start 运行在 Tk 主线程；它把整段文本展开成 list[Stroke]，没有任何长度上限；repeat 上限是 9999。

改动：
1. engine.py 新增 normalized_text(text)、count_strokes(text, repeat) -> int、iter_strokes(text, repeat, start=0) -> Iterator[Stroke]。
2. build_strokes(text, repeat) 行为必须完全不变（内部可改为 list(iter_strokes(...))），现有测试不得改断言。
3. count_strokes 必须与 len(build_strokes(...)) 在所有分支一致：空文本、repeat < 1、正文以换行结尾、CRLF / CR / LF。
4. constants.py 增加 MAX_INPUT_CHARS = 200_000、MAX_STROKES = 2_000_000。
5. app.start_typing 先用 count_strokes 计算总数；超过 MAX_STROKES 时弹确认框，显示字数、重复次数、预计击键数，用户取消则中止；超过 MAX_INPUT_CHARS 直接拒绝并说明原因。
6. engine.start 内部仍要硬校验总数，超限返回 False，不允许只靠 UI 拦截。
7. _execute 改为迭代 iter_strokes，total 由 count_strokes 提供；进度语义保持 on_progress(已处理数, 总数)。

测试：
- 参数化验证 count_strokes == len(build_strokes)，覆盖 "\r\n"、"\r"、结尾换行、repeat 0/1/2/9999。
- 生成器序列与 build_strokes 完全一致。
- start=offset 时只产出后缀。
- 超限时 start 返回 False 且不启动线程。

不要做：不要改 on_progress 签名；不要引入新依赖；不要删掉 build_strokes；不要在测试里构造超大真实列表，用公式断言。
```

### 步骤 1.2 目标窗口锁定 + 切窗暂停

```text
目标：录入期间锁定开始时的目标窗口，焦点漂移到其它进程时自动暂停，避免把文本打进错误窗口。

现状：engine 不知道任何窗口信息；倒计时结束后打到当前前台窗口。点开始后忘记切窗，文本会打进本程序自己的文本框；切到聊天窗口则直接发出。

改动：
1. 新建 win32_window.py（允许 ctypes，但不得出现 SendInput）：foreground_window() -> int、window_process_id(hwnd) -> int、window_title(hwnd) -> str。
2. backend.py 增加 WindowProbe 协议（foreground_window / window_process_id）；Win32KeyboardBackend 同时满足 KeyboardBackend 与 WindowProbe。
3. TypingJob 增加 lock_target: bool = True；TypingEngine 构造参数增加 probe: WindowProbe | None = None。
4. 采样时机：倒计时结束、第一击键之前。记录 hwnd 与 pid。
5. 每次击键前检查当前前台 pid；与目标 pid 不同则立即暂停（复用 PAUSED），并且只触发一次新回调 on_target_lost(current_title)，不要每字符重复触发。
6. 目标 pid 等于当前进程 pid 时不开始，触发 on_error("目标窗口是本程序，请先切换到目标输入框")，状态 FAILED。
7. 恢复：用户切回目标窗口后按 F7；resume 时重新检查，仍不匹配则保持暂停并再次提示。
8. probe 为 None 或 lock_target=False 时，行为与现在完全一致。
9. app：状态栏显示“已暂停：目标窗口已切换”；参数区加“锁定目标窗口（推荐）”开关，默认开启。

测试（FakeProbe）：
- 同 pid 不同 hwnd 不暂停（对话框属于同一程序）。
- 中途切到其它 pid → PAUSED，且 on_target_lost 只调用一次。
- 切回后 resume → FINISHED。
- lock_target=False → 不暂停。
- 目标为本进程 → FAILED 且没有击键。

不要做：不要用 HWND 相等做判断（UWP、对话框会变）；不要试图绕过 UIPI；不要在 engine 里 import tkinter；检查点不要引入 sleep。
```

### 步骤 1.3 断点续录

```text
目标：停止或失败后可以从断点继续，而不是整段重来。

现状：stop 后只能重新 start 全文，目标窗口会出现重复内容。

改动：
1. engine 维护 _cursor（下一个待处理击键的全局下标），每次尝试后推进；完成时等于 total。
2. start(job, offset=0)：校验 0 <= offset < total；使用 iter_strokes(..., start=offset)；on_progress 报告绝对下标（offset + local）。
3. 暴露 resume_offset 属性（0 表示从头）。
4. app 保存上一次任务的 (text, settings, offset)；停止或失败后若 0 < offset < total，显示“从第 N 个击键继续（共 M）”按钮；点击时校验文本框内容与参数未变，变了就提示并改为从头开始。
5. 用户编辑文本或修改参数 → offset 归零。
6. 完成或重新开始后清空断点。

测试：
- 中途 stop，resume_offset 正确；用同 job + offset 重新 start，FakeBackend 只收到后缀。
- repeat > 1 时 offset 落在轮次分隔符上不会重复发送。
- offset 越界或等于 total → start 返回 False。
- 文本变化后 resume 被拒绝（把 UI 判断抽成纯函数测试）。

不要做：不要在续录时重放已发送的回车分隔符；不要自动猜测目标内容；不要持久化正文。
```

### 步骤 1.4 失败重试 + 权限预检

```text
目标：区分“完全没投递”和“部分投递”，只对前者重试；开始前预检目标进程权限，提前给出可行动提示。

现状：_send 只返回 bool（sent == len），部分成功被当成失败；失败只计数、不重试；用户只看到“N 次被拦截”。

改动：
1. win32_input._send 返回实际插入数 int；send_char / send_enter 仍返回 bool，但：
   - inserted == 0 → False
   - 0 < inserted < len → 抛 PartialInjectionError（在 backend.py 定义），消息包含 inserted / total。
2. engine：send 返回 False 时按 retries（默认 2）重试，间隔 retry_delay（默认 20ms，可注入 sleep）；仍失败则 failed_count++ 并继续。PartialInjectionError 直接冒泡到 _run → FAILED，不再重试，错误文案说明“部分按键已投递，已停止以避免重复”。
3. win32_window.py 增加 integrity_level(pid) -> int | None：OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION) → OpenProcessToken(TOKEN_QUERY) → GetTokenInformation(TokenIntegrityLevel=25) → GetSidSubAuthority(0)；任一步失败返回 None。
4. 纯函数 compare_integrity(self_rid, target_rid) -> "ok" | "blocked" | "unknown"，放 engine 或 win32_window，并单测。
5. 倒计时结束取样时预检：blocked → 不开始，提示“目标以更高权限运行，请右键以管理员身份运行本程序”，并提供“以管理员重启”按钮（ShellExecuteW runas，参数只允许白名单）。
6. unknown → 照常开始，不阻断。
7. constants.py 增加 DEFAULT_RETRIES 与 DEFAULT_RETRY_DELAY_MS。

测试：
- FakeBackend 支持“前 N 次失败后成功”，断言重试次数与最终 sent。
- FakeBackend 支持抛 PartialInjectionError，断言 FAILED 且没有重复发送。
- compare_integrity 的 6 种组合。
- 重试耗尽后继续后续字符，failed_count 正确。

不要做：不要尝试绕过 UIPI；不要改安全桌面行为；不要在重试时重复发送整段；不要出现第二个 SendInput 调用点。
```

### 步骤 1.5 交互缺陷修复

```text
目标：修掉一批会直接影响信任的小缺陷。

现状：Text 开了 undo=True 但只绑定了 Ctrl+A/C/V/X；清空文本无确认；运行中仍可编辑或清空；纯空白文本被 content.strip() 拒绝；关闭窗口时 daemon 线程可能继续发包；按 F6 且文本为空时 messagebox 会把主窗口提到前台，打断用户已经切好的目标窗口。

改动：
1. ContextText 绑定 <Control-z> / <Control-y>；新增 set_readonly(bool)，同时禁用右键菜单里的剪切与粘贴。
2. start_typing 的空判断从 content.strip() 改为 content == ""；纯空白和纯换行允许发送。
3. clear_text 在 len(content) > 200 时用 askyesno 二次确认。
4. 运行中（COUNTDOWN / TYPING / PAUSED）文本框只读、清空按钮禁用；终止状态恢复。
5. engine 增加 wait(timeout)；app.on_close 先 stop()，再 wait(0.5)，最后 destroy。
6. 热键路径不弹模态框：文本为空或引擎忙时改用状态栏与倒计时行提示；只有 self.root.focus_displayof() 非空（主窗口确实在前台）时才允许 messagebox。

测试：
- 纯空白文本可启动，FakeBackend 收到空格。
- wait() 在停止后 0.5s 内返回。
- 只读切换后 insert 无效（Tk 测试，无显示环境 skip）。

不要做：不要改布局；不要把提示改成日志；不要在 worker 线程弹窗。
```

### 步骤 1.6 ETA + 倒计时 + 事件泵

```text
目标：长任务可预期，且高频进度回调不再压垮 Tk。

现状：每个击键都 root.after(0, ...) 一次；0ms 间隔下每秒上万次事件，Tk 队列会堆积；从 worker 线程调用 root.after 也不是官方保证的线程安全用法。

改动：
1. app 用 queue.Queue 做事件泵：worker 回调只 put；主线程每 33ms drain 一次，on_progress 只保留最新一条，其余事件按序分发；取代 _marshal 里直接 root.after(0, ...) 的写法。
2. 关闭窗口后事件泵停止（标志位 + after_cancel）。
3. engine.estimate_seconds(text, repeat, char_delay, enter_delay) 纯函数，基于 count_strokes。
4. 参数区显示“共 N 字 · 预计 M 分 S 秒”，文本或参数变化时 250ms 防抖刷新。
5. 倒计时改为 Spinbox 0–30（默认 5），TypingSettings 增加字段并透传；INFO_TEXT 不再写死“5 秒”。
6. 运行中状态栏显示“录入中… 120/540 · 约剩 1 分 10 秒”；完成或停止后清空。

测试：
- estimate_seconds 参数化：0 延迟、纯回车、repeat > 1。
- 事件泵用可注入时钟或手动 pump 单测：进度合并、最后一次必达、关闭后不再分发。

不要做：不要改 on_progress 签名；不要在 drain 里做 O(n) 文本处理；不要用 root.update()。
```

### 步骤 1.7 发布 3.1.0

```text
目标：发布 3.1.0。

1. 跑全部验收：pytest、ruff check、ruff format --check、python scripts/build.py。
2. 更新 README（功能表、快捷键、已知限制）、docs/ARCHITECTURE.md（新增模块、状态机、约束变化）、CHANGELOG 的 [Unreleased]。
3. 更新 docs/ROADMAP.md，把已完成项移出计划。
4. 运行 python scripts/bump_version.py minor（3.0.0 → 3.1.0），检查 CHANGELOG 段落是否收进正确版本。
5. 输出发布说明草稿，包含：新增能力、行为变化、已知限制、手工验证结果。
6. 手工冒烟：切窗暂停、续录、管理员窗口、大文本、纯空白、关闭窗口、F6 不抢焦点。

不要做：不要 git tag、不要 push、不要改许可证、不要改作者署名。
```

---

## 阶段 2：3.2.0 输入模型

### 步骤 2.1 抽出 model.py + keymap.py

```text
目标：为 Step 模型做无行为变更的准备。

1. 新建 model.py：把 Stroke、TypingJob 从 engine.py 移过去；TypingState 留在 engine（状态机归属不变）。
2. engine.py 重新导出 Stroke / TypingJob（from .model import ...），保证现有 import 与测试不变。
3. settings.py 改为从 model 导入 TypingJob，消除 settings → engine 的反向依赖。
4. 新建 keymap.py：NAME_TO_VK / VK_TO_NAME；覆盖 A-Z、0-9、F1-F24、TAB、ENTER、ESC、SPACE、BACKSPACE、DELETE、INSERT、HOME、END、PAGEUP、PAGEDOWN、UP/DOWN/LEFT/RIGHT、CTRL/ALT/SHIFT/WIN；提供 resolve(name)（大小写不敏感）与 display(vk)。
5. constants.py 里的 VK_* 保留，keymap 引用它们，避免重复定义。

测试：model 导入路径、settings 不再 import engine（可用子进程导入检查）、keymap 无重复 VK、resolve 大小写与别名、未知返回 None。

不要做：这一步不要改任何运行时行为；不要新增 Step；不要动 win32_input。
```

### 步骤 2.2 Step 模型 + send_key

```text
目标：引入 Step（TEXT / KEY / WAIT），让引擎能执行按键动作，但纯文本行为与现在逐字节等价。

1. model.py 增加 Step：kind ∈ {"text","key","wait"}；字段 text、vk、mods: tuple[int,...]、repeat、seconds；提供 text_step / key_step / wait_step 构造器；action_count 属性（text 为 len(text)，key 为 repeat，wait 为 1）。
2. 增加 build_program(text, repeat, parse_keys=False) -> list[Step]：parse_keys=False 时每个字符一个 text Step、换行一个 key Step(VK_RETURN)，行为与 build_strokes 等价。
3. backend.py 协议增加 send_key(vk: int, mods: Sequence[int] = ()) -> bool；FakeBackend 记录 (vk, mods) 列表。
4. win32_input.send_key：按 Ctrl / Alt / Shift / Win 顺序按下 → 按主键 → 松开主键 → 逆序松开修饰键，整批一次 SendInput；沿用 _send 的返回值与 PartialInjectionError 语义。
5. engine._execute 改为消费 Step：text 逐字符（char_delay）、key（ENTER 用 enter_delay，其它用 char_delay）、wait（seconds）；key 的 repeat 按 char_delay 循环。
6. 保留 build_strokes 与现有测试全部通过；进度总数用 count_steps(program)。

测试：纯文本 program 与 build_strokes 的击键序列一致；send_key 的修饰键顺序；key repeat；Partial 语义；wait 不产生击键。

不要做：不要接解析器（下一步）；不要让 text Step 一次发多字符；不要改热键。
```

### 步骤 2.3 按键标记解析器

```text
目标：实现 {TAB} / {CTRL+A} / {WAIT 500} 语法，默认不影响现有文本。

1. 新建 script.py（不得 import tkinter）：parse_script(text) -> ParseResult(steps, warnings)。
2. 规则：
   - {{ → 字面 {，}} → 字面 }。
   - {NAME}：NAME 为 keymap 中已注册的按键。
   - {MOD+KEY}：MOD ∈ CTRL / ALT / SHIFT / WIN，可组合；KEY 同上。
   - {KEY n}：重复 n 次（1–100）。
   - {WAIT n}：等待 n 毫秒（0–60000）。
   - 未知 {FOO} 保留原文字面量并记一条 warning（带位置）；未闭合 { 同样按字面量处理并记 warning。
   - 大小写不敏感；提供少量中文别名（回车、制表、退格、删除、上、下、左、右、空格）。
3. 换行仍转 ENTER Step；连续文本合并成一个 text Step（提升预览性能），但发送时仍逐字符。
4. ParseResult 提供 action_count、char_count、has_actions。

测试：转义、未知、未闭合、嵌套、重复、组合键、WAIT 边界、中文别名、包含 JSON 花括号的正文。

不要做：不要在 parser 里发按键；不要静默丢弃无法识别的标记。
```

### 步骤 2.4 击键预览 + 开关

```text
目标：把语法做成可发现、可预览、可回退的开关。

1. 参数区新增 Checkbutton“解析按键标记”（默认关闭），文案带一个示例。
2. “预览击键”按钮：解析当前文本，弹出只读面板，显示前 300 个动作（文本片段 / 按键 / 等待）、warning 列表、总动作数与预计耗时；超出时截断并提示。
3. 开启解析时，开始前若 warnings 非空，弹一次确认（列出前 5 条），用户可取消。
4. 未开启解析但检测到 {…} 模式时，在文本框下方显示提示条“检测到 N 个按键标记，当前按原样输入”。
5. README 增加“高级用法”章节，附 5 个示例（Tab 跳字段、Ctrl+A 覆盖、退格、等待、组合键）。

测试：预览数据构建的纯函数（截断、warning 汇总）；开关关闭时程序与旧行为一致。

不要做：不要默认开启；不要把预览面板塞进 app.py，可新建 preview.py（允许 tkinter）。
```

### 步骤 2.5 逐行 / 批量模式

```text
目标：逐行批量录入。

1. model.py 增加 build_line_program(lines, per_line_action, skip_blank, skip_comment, line_wait_ms) 纯函数。
2. 规则：splitlines 切分；默认跳过空行与 # 开头行（开关可关）；每行 parse_script 后追加动作（无 / 回车 / Tab / 自定义按键 + 等待）；行间等待可配；最后一行是否执行动作可配。
3. engine 不变，继续消费 Step；进度按动作总数，另提供 on_line(index, total)（可选）。
4. UI：模式单选“整段 / 逐行”；逐行动作配置（下拉 + 毫秒）；显示“N 行 / M 个动作”。
5. 断点续录在逐行模式下仍然有效（offset 是动作下标）。

测试：空行、注释、CRLF、末行动作、每行含按键标记、行数统计。

不要做：不要另写一套引擎；不要在行模式里禁用按键语法，复用 parser。
```

### 步骤 2.6 发布 3.2.0

```text
目标：发布 3.2.0。

1. 全量验收 + 构建。
2. README 增加语法表与逐行模式说明；ARCHITECTURE 增加 model / keymap / script 的职责边界。
3. CHANGELOG [Unreleased] 收口；运行 python scripts/bump_version.py minor（3.1.0 → 3.2.0）。
4. 手工冒烟：纯文本行为不变、{TAB} 跳字段、{CTRL+A} 覆盖、未知标记按原文、逐行模式、断点续录。
5. 输出发布说明草稿。

不要做：不要默认开启解析；不要自动 tag / push。
```

---

## 阶段 3：3.3.0 日常化

### 步骤 3.1 参数持久化 + 预设

```text
目标：参数持久化 + 预设 + 便携模式，绝不落盘正文。

1. 新建 config.py（不得 import tkinter）：AppConfig（schema_version、TypingSettings 字段、窗口 geometry、parse_keys、mode、per_line_action、hotkeys、presets）。
2. 路径：默认 %APPDATA%\keyboard-typer\settings.json；若 exe 同目录存在 settings.json 或启动参数带 --portable，则用便携路径。
3. 原子写：临时文件 + os.replace；损坏 JSON 重命名为 .bak 并用默认值，状态栏提示一次。
4. 只保存参数与预设，不保存正文。presets 名称限制长度与字符集。
5. UI：启动加载；关闭保存；参数变化 1s 防抖保存；“恢复默认”按钮；预设下拉（保存 / 删除 / 应用）。
6. 兼容：无配置文件用默认；未知字段忽略；schema_version 预留迁移。

测试：round-trip、损坏、缺字段、类型错误、只读目录保存失败不崩溃、断言文件里不含正文。

不要做：不要把正文写进配置、日志或临时文件；不要 import tkinter；不要用 pickle。
```

### 步骤 3.2 自定义热键 + 可禁用

```text
目标：热键可配置、可禁用、冲突可见。

1. HotkeyBinding 增加 mods: tuple[int,...]；HotkeyMonitor 支持组合键（所有键同时按下才算触发），保持按下沿语义。
2. config 保存热键；UI 增加“热键”设置区：开始 / 暂停 / 停止三个录制按钮（按键捕获对话框），Esc 取消、Backspace 清除。
3. 冲突检测：应用内重复绑定直接拒绝；对 Alt+F4、Ctrl+Alt+Del 等不可捕获组合给出提示，不做全局探测。
4. 增加“启用全局热键”开关（关闭后不轮询），解决与 IDE、游戏冲突。
5. 启动首帧不误触发：创建 monitor 后先 poll 一次并 reset，或首次 poll 只记录状态。

测试：组合键边沿、重复绑定拒绝、禁用后不触发、启动首帧不误触发。

不要做：不要用 RegisterHotKey（会抢占）；不要改 30ms 轮询常量而不评估 CPU；不要在热键回调里弹模态框。
```

### 步骤 3.3 节奏精度 + 拟人抖动

```text
目标：让“设定 10ms 就是 10ms”，并提供可选的拟人节奏。

1. win32 侧增加 time_begin_period(1) / time_end_period(1)（winmm），在 _execute 的 try/finally 中成对调用；失败静默，不影响录入。
2. engine 增加 delay_strategy：fixed（默认）/ jitter(ratio, pause_probability, pause_ms)，使用注入的 random 函数保证可测。
3. UI 高级区增加“节奏抖动 0–50%”和“偶发停顿”开关，默认关闭；文案写明“仅用于演示拟真”。
4. ETA 使用期望值计算，抖动时标注“约”。

测试：固定策略返回原值；抖动落在 [1-r, 1+r]；注入 rng 的确定性；time period 成对调用的 fake 测试。

不要做：不要默认开启抖动；不要在文档里暗示可用于规避平台风控；不要每次 sleep 都调用 timeBeginPeriod。
```

### 步骤 3.4 发布 3.3.0

```text
目标：发布 3.3.0。

1. 全量验收 + 构建。
2. README 增加配置路径、便携模式、预设、热键、抖动说明；ARCHITECTURE 增加 config 与托盘/热键边界。
3. CHANGELOG 收口；python scripts/bump_version.py minor（3.2.0 → 3.3.0）。
4. 手工冒烟：配置重启保留、损坏配置回退、热键修改与禁用、启动首帧、抖动关闭时节奏不变。
5. 输出发布说明草稿。

不要做：不要自动 tag / push；不要把配置写进仓库。
```

---

## 阶段 4：4.0.0 体验与分发

### 步骤 4.1 HiDPI + 图标

```text
目标：高 DPI 下清晰、不挤爆布局。注意：本步正式解除“不启用 DPI 感知”的旧约束，完成后同步更新 ARCHITECTURE 与项目记忆。

1. __main__.py 在 tk.Tk() 之前设置 Per-Monitor V2：优先 SetProcessDpiAwarenessContext(-4)，回退 SetProcessDpiAwareness(2)（shcore），再回退 SetProcessDPIAware()；失败静默。
2. 新建 ui_scale.py（允许 tkinter）：scale = root.winfo_fpixels("1i") / 96；提供 sp(px) 与 font(base) 缩放函数；WINDOW_SIZE、minsize、padding、字体全部走缩放。
3. 初始窗口尺寸按屏幕可用区域 clamp（不超过 90%），避免 150% 下超出屏幕。
4. 布局复核：参数区在窄窗口下换行或分组；说明区改为可折叠（默认折叠为一行“使用说明 ▸”），给文本框让出空间。
5. 图标：若 packaging/app.ico 存在则接入（spec 已支持），并调用 SetCurrentProcessExplicitAppUserModelID；不要生成占位图标。若未提供，跳过并在报告里提醒。

测试：缩放函数纯逻辑；无显示环境 skip；手工在 100% / 150% / 200% 下截图对比。

不要做：不要在 tk.Tk() 之后才设置 DPI 感知；不要写死新的像素常量；不要让说明区默认展开占满屏幕。
```

### 步骤 4.2 剪贴板兼容模式

```text
目标：可选的剪贴板粘贴通道，用于长文本加速，且不破坏用户剪贴板。

1. 新增 clipboard.py 抽象：Clipboard 协议（get_text / set_text / has_non_text / snapshot / restore）+ Win32Clipboard 实现（放 win32_clipboard.py，允许 ctypes；OpenClipboard 失败重试 5×20ms）。
2. engine 不变；新增 paste 模式执行器：倒计时结束后 snapshot → set_text(正文) → send_key(V, [CTRL]) → 等待 paste_delay（默认 300ms，可配）→ finally restore。
3. 剪贴板含非文本内容时默认拒绝并提示（“剪贴板含图片或文件，粘贴模式会丢失，是否继续？”），用户确认后明确告知不可恢复。
4. 恢复失败必须提示，不能静默。
5. UI：模式“逐字注入 / 剪贴板粘贴”，默认逐字；粘贴模式禁用逐字延迟相关控件；说明适用与限制。
6. Ctrl+V 走 send_key，不依赖 parser。

测试：FakeClipboard 验证成功与异常都恢复；非文本拒绝；paste_delay 可注入 fake sleep。

不要做：不要在失败时清空剪贴板；不要把剪贴板内容写日志；不要默认启用。
```

### 步骤 4.3 CLI + 双产物

```text
目标：可脚本化执行，并产出 CLI 专用可执行文件。

1. 新建 cli.py（不 import tkinter）：--file / --text / --delay / --enter-delay / --repeat / --countdown / --mode / --parse-keys / --dry-run / --yes / --log。
2. 复用 engine + win32 backend；Ctrl+C 触发 engine.stop()；退出码 0 成功 / 1 参数错 / 2 被拦截 / 3 用户停止 / 4 权限不足。
3. --dry-run 输出动作总数、预计耗时、前 50 个动作；不发送任何按键。
4. 大任务（超过 MAX_STROKES 或文件超过 1MB）必须带 --yes 才执行。
5. packaging：新增 console 版 spec 或 build.py --cli；Release 同时产出 keyboard-typer.exe 与 keyboard-typer-cli.exe，后者 console=True。
6. README 增加 CLI 章节与示例。

测试：argparse 映射、dry-run 输出、退出码、文件编码探测（utf-8 / utf-8-sig / gbk）、不触发真实 SendInput（注入 fake）。

不要做：不要让 GUI 版输出到 stdout（windowed 无控制台）；不要在 CLI 里弹任何窗口。
```

### 步骤 4.4 真托盘（可选，高风险）

```text
目标：最小化到系统托盘。如果 3.3 的“最小化 + 热键常驻”已满足需求，可以跳过本步。

1. 新建 tray.py（允许 ctypes）：独立线程创建隐藏顶层窗口 + Shell_NotifyIconW；菜单项“显示主窗口 / 开始 / 暂停 / 退出”。
2. 必须处理：TaskbarCreated 消息（Explorer 重启后重新添加图标）、NIM_DELETE 清理、线程退出、初始化失败回退为普通最小化。
3. 托盘线程不得直接操作 Tk；通过 root.after(0, ...) 回主线程。
4. 关闭窗口行为改为“最小化到托盘”，退出菜单才真正退出；设置里可改回“直接退出”。

测试：CI 无法测真实托盘，把图标数据与菜单命令映射抽成纯函数测试；手工验证 Explorer 重启与退出清理。

不要做：不要引入 pystray 等第三方依赖；不要在托盘线程里碰 Tk；不要吞掉退出异常。
```

### 步骤 4.5 签名 / winget / onedir

```text
目标：降低安装阻力。

1. build.py 增加 --onedir；产出 dist/keyboard-typer/ 并打 zip；Release 同时上传 onefile、onedir.zip、SHA256SUMS.txt。
2. 代码签名：release.yml 读取 secrets.WINDOWS_CERT_PFX_BASE64 / WINDOWS_CERT_PASSWORD；存在则用 signtool 签名并加时间戳，缺失则跳过并输出警告（fork 不失败）。
3. 生成 winget manifest（YAML：version、installer URL、SHA256、ProductCode 可空），放 packaging/winget/；提交 PR 需要我本人操作。
4. README 增加“校验 SHA256”和“杀软误报”说明。

不要做：不要把证书写进仓库；不要在无 secrets 时让 CI 失败；不要自动化提交 winget PR。
```

### 步骤 4.6 语法默认开启 + 文档收尾

```text
目标：完成 4.0 的破坏性变更与文档收尾。

1. “解析按键标记”默认改为开启；首次启动若检测到 {…} 且从未确认过，显示一次说明（可“不再提示”）。
2. README 重写功能表、语法表、限制；更新 100% 与 150% 两张截图。
3. CHANGELOG 增加 Breaking Changes：默认解析按键标记、配置路径、托盘行为。
4. 写迁移说明：如何关闭解析、如何保持旧行为。

测试：默认值变更的 UI 逻辑；旧配置缺字段的兼容。

不要做：不要在未写迁移说明的情况下直接改默认值。
```

### 步骤 4.7 发布 4.0.0

```text
目标：发布 4.0.0。

1. python scripts/bump_version.py major（3.3.0 → 4.0.0）。
2. 全量回归：pytest、ruff、build.py、onedir 构建、CLI dry-run。
3. 手工矩阵：Win10 / Win11 × 100% / 150% / 200% × 管理员 / 非管理员 × 中文输入法开 / 关 × 本地 / 远程桌面。
4. 输出 Release Notes：Breaking Changes、下载哪个文件、SHA256、已知限制。
5. 发布后自查：干净虚拟机跑一次；核对附件 SHA256；确认 README 版本描述准确。

不要做：不要自动 tag / push；不要手工往旧 Release 上传新文件。
```

---

## 评审提示词（每步完成后使用）

```text
你是严格的代码评审者，只读不改。请审查当前未提交的 diff（git diff 与新增文件），按以下维度输出问题，每条必须带 file:line：

1. 正确性：边界、空值、异常路径、状态机是否会卡死或停在中间态。
2. 并发：Tk 主线程 / worker 线程 / 托盘线程之间是否有跨线程碰控件；queue / Event / after 的用法是否可靠。
3. 架构约束：engine / settings / hotkeys / model / script / config 是否 import tkinter；SendInput 是否只在 win32_input.py。
4. 测试：新增测试是否真的覆盖失败路径；有没有为了通过而放宽断言；是否依赖真实系统 API。
5. 兼容：Python 3.9 语法；旧配置、旧 API、旧文本行为是否被破坏。
6. 隐私：正文是否可能落盘、进日志、留在剪贴板。
7. 文档：README / ARCHITECTURE / CHANGELOG 是否同步。

输出分三级：Blocking（必须改）/ Non-blocking（建议）/ Nit（可选）。不要给泛泛而谈的建议，不要重复我已经知道的信息。
```

## 故障回退提示词

```text
上一步之后 pytest 或界面出现异常。停止加功能，按顺序处理：

1. 复现并给出最小失败用例；
2. 用 git diff 定位最后一次改动；
3. 只做让测试恢复绿灯的最小修改；
4. 如果两次尝试仍失败，回退该步的全部改动（git checkout -- <files>），并在报告里说明原因与建议方案。

不要顺手重构，不要改无关文件，不要通过修改测试预期来“修复”。
```

## 验收命令

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m keyboard_typer --version
python scripts/build.py
```

## 手工冒烟清单（每次发布前）

| 项目 | 3.1 | 3.2 | 3.3 | 4.0 |
| --- | --- | --- | --- | --- |
| 中文 + 英文 + emoji 混排输入到记事本 | 必测 | 必测 | 必测 | 必测 |
| 换行不产生多余空行 | 必测 | 必测 | 必测 | 必测 |
| 重复次数 > 1 时段落之间只隔一个回车 | 必测 | 必测 | 必测 | 必测 |
| F6 / F7 / 停止热键可用 | 必测 | 必测 | 必测 | 必测 |
| 倒计时期间切窗，按键落在目标窗口 | 必测 | 必测 | 必测 | 必测 |
| 中途切到其它窗口 → 自动暂停，切回可继续 | 必测 | 必测 | 必测 | 必测 |
| 停止后从断点继续，目标不出现重复内容 | 必测 | 必测 | 必测 | 必测 |
| 管理员窗口 → 提前提示，而不是静默失败 | 必测 | 必测 | 必测 | 必测 |
| 大文本（10 万字）不冻结界面、不 OOM | 必测 | 必测 | 必测 | 必测 |
| 关闭窗口后不再继续发包 | 必测 | 必测 | 必测 | 必测 |
| 纯空白文本可录入 | 必测 | 必测 | 必测 | 必测 |
| {TAB} 跳字段、{CTRL+A} 覆盖、未知标记按原文 | — | 必测 | 必测 | 必测 |
| 逐行模式：空行与 # 注释被跳过 | — | 必测 | 必测 | 必测 |
| 配置重启保留、损坏配置回退默认 | — | — | 必测 | 必测 |
| 自定义热键修改、禁用、启动首帧不误触发 | — | — | 必测 | 必测 |
| 100% / 150% / 200% 缩放布局不溢出 | — | — | — | 必测 |
| 剪贴板模式后原剪贴板恢复 | — | — | — | 必测 |
| CLI dry-run 与退出码 | — | — | — | 必测 |

## 需要你本人完成、AI 替代不了的三件事

1. **应用图标**：设计并导出 `packaging/app.ico`（16 / 32 / 48 / 256）。步骤 4.1 只负责接入，不负责设计。
2. **代码签名证书**：OV / EV 证书的采购、私钥保管、CI secrets 配置。步骤 4.5 只写签名流程。
3. **winget 提交**：需要你的 GitHub 账号向 `microsoft/winget-pkgs` 提 PR。步骤 4.5 只生成 manifest。

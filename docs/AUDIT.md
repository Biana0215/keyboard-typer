# 缺陷审计 · keyboard-typer 3.0.0

本文件是 **阶段 0（基线校准与缺陷审计）** 的产出。审计期间没有修改任何代码、没有改版本号、没有新增依赖。

| 项目 | 值 |
| --- | --- |
| 审计对象 | `main` @ `b282f9c`，`__version__ = "3.0.0"`（`src/keyboard_typer/__init__.py:15`） |
| 审计日期 | 2026-11-04 |
| 解释器 | Python 3.10.11 + pytest 9.2.0 + ruff 0.17.3 |
| 未使用的解释器 | PATH 上的 `python` 是 3.13.12，未安装 pytest / ruff，直接跑会 `No module named pytest` |
| 方法 | 通读全部源码与测试 + 静态检索 + 可复现探针（不调用真实 `SendInput`、不写入仓库） |

> 探针脚本放在系统临时目录，未纳入仓库；关键数字与复现方法见附录 A。

---

## 1. 现状摘要

### 1.1 模块与行数

`src/keyboard_typer/` 共 **10 个模块、1155 行**。

| 模块 | 行数 | 职责 | import tkinter | 调用 ctypes |
| --- | ---: | --- | :---: | :---: |
| `__init__.py` | 16 | 版本号唯一来源 | 否 | 否 |
| `__main__.py` | 61 | argparse 入口、创建 root | 是（函数内） | 否 |
| `app.py` | 315 | 界面装配、按钮状态、回调切主线程 | 是 | 否 |
| `engine.py` | 278 | 击键展开、线程调度、状态机 | 否 | 否 |
| `win32_input.py` | 187 | `SendInput` / `VkKeyScanW` / `GetAsyncKeyState` | 否 | 是 |
| `widgets.py` | 72 | 带右键菜单的 `Text` | 是 | 否 |
| `settings.py` | 69 | 字符串 → `TypingJob` | 否 | 否 |
| `hotkeys.py` | 62 | 热键轮询与按下沿检测 | 否 | 否 |
| `constants.py` | 52 | 默认值、取值范围、配色、VK 码 | 否 | 否 |
| `backend.py` | 43 | `KeyboardBackend` 协议 + 工厂 | 否 | 否（惰性导入 `win32_input`） |

两条硬约束当前**成立**：

1. `engine.py` / `settings.py` / `hotkeys.py` 均未 import tkinter（只有 `app.py:10`、`widgets.py:5`、`__main__.py:41` 导入）。
2. `ctypes` 只出现在 `win32_input.py:18`；`SendInput` 只出现在 `win32_input.py:92,97,128`。

> 提示：硬约束里点名的 `model.py` / `script.py` / `config.py` 目前**不存在**，属于 2.1 / 2.3 / 3.1 的产物；`tests/support.py` 里也只有 `FakeBackend`，没有 `FakeProbe` / `FakeClipboard`。本步不创建它们。

### 1.2 测试

**46 个用例，全部通过**（`python -m pytest` → `46 passed in 10.90s`）。

| 文件 | 用例数 | 覆盖 |
| --- | ---: | --- |
| `tests/test_engine.py` | 19 | 线程调度、顺序、暂停冻结、停止中断、失败计数、回调异常隔离、重复启动、倒计时 |
| `tests/test_settings.py` | 13 | `parse_int` 边界参数化（9）、默认值回退、夹取、ms→s |
| `tests/test_strokes.py` | 8 | 换行归一、重复分隔、结尾换行、空白保留 |
| `tests/test_hotkeys.py` | 6 | 按下沿只触发一次、松开再按、多键同轮、`reset()` |

**盲区**：`app.py`（315 行）、`widgets.py`（72 行）、`win32_input.py`（187 行）、`__main__.py`（61 行）没有任何自动化测试，合计 635 行。`ROADMAP.md:34` 承认「没有自动化 UI 测试」。

### 1.3 运行时依赖

- `pyproject.toml:30` → `dependencies = []`。
- 运行时只用标准库：`tkinter`、`ctypes`、`threading`、`time`、`dataclasses`、`enum`、`typing`、`argparse`、`sys`、`pathlib`、`contextlib`、`collections.abc`。
- 开发依赖（`pyproject.toml:33`）：`pytest>=7.4`、`ruff>=0.5`、`pyinstaller>=6.0`。
- Python 3.9+：全部模块带 `from __future__ import annotations`；`ruff` 的 `target-version = "py39"`（`pyproject.toml:57`）通过；未发现运行期求值的 `X | Y`、`match`、`dict[str, int]()` 等 3.10+ 语法。

### 1.4 构建与发布链路

```
src/keyboard_typer/__init__.py:15  __version__
        │
        ├── hatchling（pyproject.toml:45-49）读 __version__ 打包
        ├── scripts/build.py:28 导入 __version__ → 渲染 packaging/version_info.txt.in
        │        → build/version_info.txt（build.py:66-82）
        │        → PyInstaller --onefile（build.py:112-134，spec 见 packaging/keyboard_typer.spec）
        │        → dist/keyboard-typer.exe（实测 9,627,830 B ≈ 9.2 MiB）
        └── scripts/bump_version.py:94-95 改写 __version__ + 收拢 CHANGELOG
```

- 构建前置：仅 Windows（`build.py:101-103`）、需 PyInstaller（`build.py:105-109`）。
- 单文件、无控制台：`packaging/keyboard_typer.spec:55` `console=False`；`upx=False`（`:52`）；`excludes` 排除 pytest/ruff/PIL 等（`:35`）。
- CI（`.github/workflows/ci.yml`）：`ubuntu-latest` + `windows-latest` × Python 3.9/3.12/3.13，跑 `ruff check` / `ruff format --check` / `pytest`（`:13-40`）；另有 windows 打包 job，校验 exe 的 `ProductVersion`（`:42-73`）。
- 发布（`.github/workflows/release.yml`）：tag `v*` / `V*`（`:4-8`）→ pytest → build → `SHA256SUMS.txt` → `softprops/action-gh-release`（`:44-52`）。
- `dist/` 与 `build/` 都在 `.gitignore` 里；仓库里的 `dist/keyboard-typer.exe` 是本地构建产物。

### 1.5 基线验收

| 命令 | 结果 |
| --- | --- |
| `python -m pytest` | **46 passed in 10.90s** |
| `python -m ruff check .` | **All checks passed!** |
| `python -m ruff format --check .` | **19 files already formatted** |

> 注意：`docs/AI_PROMPTS.md` 当前未被 git 跟踪（`git status` 显示 `?? docs/AI_PROMPTS.md`），本次新增的 `docs/AUDIT.md` 同理。

---

## 2. 缺陷表

### 2.1 严重级别定义

| 级别 | 含义 |
| --- | --- |
| **P0** | 会把正文写到错误窗口、或不可撤回地破坏用户数据 |
| **P1** | 在可构造的输入/时序下崩溃、假死、内存爆炸；或无法完全控制注入（停止/关闭后仍可能发出按键） |
| **P2** | 行为错误或反馈失真，有规避路径 |
| **P3** | 体验、文档、一致性瑕疵 |

### 2.2 缺陷总表

| 编号 | 级别 | 位置（file:line） | 现象 | 复现 | 影响 | 步骤 |
| --- | :---: | --- | --- | --- | --- | :---: |
| AU-01 | **P0** | `engine.py:225-233`、`app.py:212-227` | 从不持有目标窗口，倒计时结束向「当时的前台窗口」无条件注入 | 粘贴 `hello` → 点开始 → 倒计时内点回本程序文本框 → 5 秒后 `hello` 被敲进自己的输入框 | 正文进入错误应用，无法撤回；高重复次数会把后果放大到灾难级 | 1.2 |
| AU-02 | P1 | `engine.py:157`（在 `start()` 里持锁构建）、`engine.py:72-77`、`app.py:227` | 击键序列全量展开、无任何长度上限；构建发生在 Tk 主线程 | 粘贴 1 万字、重复次数 9999、点开始；窗口 1–2 秒无响应，内存 +约 0.8 GiB | 主线程冻结（热键同期失效）；低配机 `MemoryError` 抛在 Tk 回调里，windowed exe 无控制台，用户只看到「点了没反应」 | 1.1 |
| AU-03 | P1 | `app.py:215-218`、`app.py:79` | 文本为空时用 `messagebox.showinfo(parent=root)` 提示；F6 也走这条路径 | 焦点放在记事本 → 按 F6（文本为空）→ 前台被对话框夺走（实测 t=0.45s 前台变成 `#32770`「提示」） | 打断用户已切好的目标窗口；用户误以为已开始；关闭对话框后主窗口被提到前台，而不是回到原窗口 | 1.5 |
| AU-04 | P1 | `app.py:313-315`、`engine.py:225-243` | `on_close` 先 `stop()` 立即 `destroy()`，不等待 worker | 20 万字符 0ms 运行中关闭窗口；实测 destroy 后 0.5s 内未再增加字符，但 `typing-worker` 仍存活、`state` 停在 `TYPING` | 关闭后仍可能有 1 次击键落在目标窗口（代码路径上限，本次实测 0 次）；worker 卡在跨线程 Tcl 调用，`finally` 永不执行，daemon 线程在解释器退出时被强杀 | 1.5 |
| AU-05 | P2 | `win32_input.py:98`、`win32_input.py:171` | `VkKeyScanW.argtypes` 是单个 `WCHAR`，传非 BMP 字符（emoji）时 ctypes 直接拒绝 | 关闭「绕过输入法」→ 文本含 `😀` → 点开始；`send_char` 抛 `ArgumentError: argument 1: TypeError: wrong type` | 录入在第一个 emoji 处中断，前面已输入的正文不可撤回；错误文案对用户不可读（`engine.py:205` 只拼 `type: msg`） | 1.4（建议） |
| AU-06 | P2 | `win32_input.py:123-133` | `_send` 只返回 `sent == len(events)`，`0 < sent < len` 被当成完全失败 | **待确认**：需构造权限/桌面切换瞬间的部分插入；代码路径确定，触发条件本次未复现 | 失败计数失真；可能已投递 keydown 而未投递 keyup（Shift 卡住）；用户看到「被拦截」但部分字符其实已输入 | 1.4 |
| AU-07 | P2 | `engine.py:150-155`、`app.py:213-214`、`app.py:228` | `stop()` 后立刻 `start()` 会因 `is_active` 为真直接返回 `False`；`join(timeout=0.2)` 只在线程已死时执行，实际不会等待 | 0ms 间隔运行中 `stop()` 后立即 `start()` → `False`；再轮询 16ms 后成功。GUI 侧同样情形在 `app.py:213` 静默 return | 连按 ESC→F6 时第二次按键无反应也无提示；`app.py:228` 的「引擎正忙」提示实际不可达，是死代码 | 1.5 |
| AU-08 | P2 | `app.py:251-259`、`engine.py:239` | 每个击键都做一次跨线程 `root.after(0, ...)`，worker 会阻塞等主线程处理 | 5 万字符 0ms：总耗时 2.05s（≈24.4k 击键/s），全部 5 万条进度都被处理，`after info` 只剩 2 项，主循环最大间隔 16ms | **未复现「压垮事件队列」**；真实代价是吞吐被 UI 限死、节奏精度与主线程耦合（主线程一停，发送就停） | 1.6 |
| AU-09 | P2 | `app.py:216` | `if not content.strip()` 把纯空白文本判为空 | 文本只输入空格/制表/换行 → 点开始 → 弹「请先在文本框中粘贴要录入的内容」 | 需要录入空白（表单对齐、缩进）的用户无法使用；与 `tests/test_strokes.py:43-45` 的行为预期矛盾 | 1.5 |
| AU-10 | P2 | `app.py:180-181`、`app.py:202`、`app.py:236-237` | 运行中文本域始终可编辑，「清空文本」始终可点且无二次确认 | 运行中全选删除、或点「清空文本」 | 用户以为已停止；正文丢失（`undo=True` 但撤销不可用，见 AU-11）；1.3 的续录将失去依据 | 1.5 |
| AU-11 | P2 | `widgets.py:22-28`、`app.py:202` | `Text(undo=True)` 但只绑定了 `Ctrl+A/C/V/X`，没有 `Ctrl+Z/Y` | 在文本框输入 `abc` → 按 `Ctrl+Z` → 内容仍为 `abc`（Tk 8.6.12 下 `bind_class("Text", "<Control-z>")` 为空） | 误删/误清空无法撤销，放大 AU-10 | 1.5 |
| AU-12 | P2 | `app.py:240-248`、`hotkeys.py:50-56` | 轮询异常只在第一次改成「热键不可用」，之后不再提示也不恢复；某个 binding 的 action 抛异常会中断整个 for 循环 | F6 的 action 抛 `RuntimeError` 后，F7 的 `_pressed` 仍为 `False`，第二轮依旧在 F6 处抛出，F7/ESC 永远轮不到 | 一旦 `start_typing` 抛异常，ESC 停止热键彻底失效；状态栏永久停在「热键不可用」 | 1.5 / 3.2 |
| AU-13 | P2 | `app.py:76-86`、`hotkeys.py:41,53-56` | `HotkeyMonitor.reset()` 从未被生产代码调用（全仓库仅 `tests/test_hotkeys.py:77` 调用） | 构造 `is_key_down` 恒为 `True` 的 monitor，首次 `poll()` 即返回 `["F6"]`；等价于启动瞬间按住 F6 | 程序启动即执行 `start_typing`，文本为空时直接弹模态框（AU-03），且发生在主窗口显示之前 | 3.2 |
| AU-14 | P2 | `win32_input.py:91`、`win32_input.py:123-133`、`engine.py:235-238`、`app.py:308-311` | `use_last_error=True` 却从不读取错误码，失败只有计数 | 向管理员权限窗口注入 → 状态栏「完成（N 次成功，M 次被拦截）」 | 无法区分 UIPI 拦截、窗口无焦点、桌面切换、驱动丢弃；用户不知道该怎么办 | 1.4 |
| AU-15 | P3 | `win32_input.py:156-168` 与 `170-187` | `\t` 在两种模式下走完全不同的注入语义 | 实测 `VkKeyScanW('\t') = 9`（VK_TAB，shift=0）；Unicode 模式发的是 `wVk=0 + KEYEVENTF_UNICODE` | Unicode 模式下系统合成 `VK_PACKET` + `WM_CHAR 0x09`，未必触发对话框的焦点切换；物理模式是真正的 Tab 键。具体表现**待确认**（取决于目标控件） | 2.2 |
| AU-16 | P3 | `win32_input.py:142-168` | 没有任何 IME 状态判断（无 `ImmGetContext` / `ImmAssociateContext`） | 目标窗口处于中文组词状态时录入含中文的文本 | **待确认**：注入的 `WM_CHAR` 可能被输入法吞掉、或先提交组词再插入，取决于 IME 与目标程序 | 无（文档） |
| AU-17 | P3 | `settings.py:58` | `countdown=max(0, int(countdown))` 对非数字抛 `ValueError` | `from_strings("50","150","1", countdown="abc")` → `ValueError: invalid literal for int()` | 当前唯一调用点 `app.py:225` 传常量，**不可达**；1.6 把倒计时改成可编辑 Spinbox 后会变成真实缺陷 | 1.6 |
| AU-18 | P3 | 见右列 | 文档与实际不符 | `ARCHITECTURE.md:94` 称「start() 内部会等待上一轮线程退出」，实际 join 是死代码；`ARCHITECTURE.md:105` 称「多占一点内存」，实测 1e8 击键约 810 MiB；`README.md:23` 称 emoji 不受影响（仅默认模式成立，见 AU-05）；`README.md:29` 称 exe 约 11 MB，实测 9.2 MiB | 维护者按文档做决策会低估风险 | 1.7 |
| AU-19 | P2 | `engine.py:228-233`、`app.py:233-234` | `send_char`/`send_enter` 同步调用、无超时；`stop()` 只置 Event | **待确认**：`SendInput` 在目标线程 hung 时会阻塞，此时 ESC 无效、按钮保持禁用 | 用户无法停止，只能杀进程；关闭窗口后线程仍卡在系统调用里。**若复现应升级为 P1** | 1.5 |
| AU-20 | P3 | `tests/` | 635 行界面/系统层代码零自动化覆盖 | 现有 46 个用例只覆盖 engine/settings/hotkeys/strokes | AU-05 这类缺陷 CI 永远发现不了；1.5 的交互修复没有回归网 | 1.5 补测 |

合计 **20 条**：P0 × 1、P1 × 3、P2 × 11、P3 × 5。其中 4 条标注「待确认」（AU-06 / AU-15 / AU-16 / AU-19），不计入确定性结论。

### 2.3 重点核查项逐条结论

逐条验证，不预设结论。

**① `build_strokes` 在 Tk 主线程全量构建、无长度上限 → 结论：部分成立，但数字要修正。**

- 调用链确认：`app.start_typing`（`app.py:227`，主线程）→ `TypingEngine.start`（`engine.py:150` 持 `self._lock`）→ `build_strokes`（`engine.py:157`）。
- **不是**每个 `Stroke` 占 152 B：`build_strokes` 的 `body` 列表在重复轮次间被 `extend` 复用（`engine.py:73-76`），同一批 `Stroke` 对象只创建一次。实测 1 万字的文本只产生 1 万个 `Stroke` 对象，其余 9900 万个元素都是指向它们的指针。
- 真正的成本是**列表指针**：20,001,999 个击键实测 162.4 MiB / 0.41s（`tracemalloc`），合 8.51 B/击键。
- 外推 1 万字 × 9999 次 = 99,999,998 个击键 → **约 810 MiB、约 1–2 秒主线程冻结**。
- 因此：64 位、8 GB 内存的机器**不会立即 OOM**，但会明显假死；4 GB 机器、或文本更长时才会 `MemoryError`。真正致命的是「1 亿次击键」本身——50 ms 间隔需要 **57.9 天**，0 ms 间隔按实测 24.4k/s 也需要 **69 分钟**，全程打进当前前台窗口。
- 附加问题：`MemoryError` 发生在 `start()` 里（Tk 回调中），`app.start_typing` 没有 try，`console=False`（`keyboard_typer.spec:55`）没有控制台可打印 → 用户只看到「点了没反应」。

**② 不持有目标窗口句柄 → 结论：成立，且比描述的更糟。**

- 注入时不校验前台窗口：`engine.py:225-233` 只调 `backend.send_char`；`win32_input.py:123-133` 直接 `SendInput` 到当前前台。
- 「忘记切窗」时，目标就是本程序自己的 `Text`——它既能接收键盘、又始终可编辑（`app.py:202`，无只读），所以正文会被自己的输入框完整吃掉（AU-01 + AU-10）。
- 「切错窗口」不会被发现，也不会有任何提示；停止只能靠 ESC（`app.py:81`）。

**③ F6 且文本为空时 messagebox 抢前台 → 结论：成立，已实测。**

- 代码：`app.py:215-218`（空判断 + `parent=self.root`），F6 绑定在 `app.py:79`。
- 实测：目标窗口 `TARGET-NOTEPAD` 在前台 → 触发同一代码路径 → 0.45 s 后前台变为对话框（class `#32770`、标题「提示」）；对话框关闭后父窗口成为前台（另一轮实测 t=0.94 s）。
- 影响链路：用户按 F6 → 以为已开始 → 实际焦点被对话框拿走 → 之后输入的字符进了对话框/主窗口，而不是目标窗口。

**④ 0 ms 间隔下每击键一次 `root.after(0, ...)` → 结论：队列雪崩不成立，吞吐与耦合问题成立。**

- 实测（5 万字符、0 ms、真实 Tk 主循环）：总耗时 2.05 s，≈24.4k 击键/s；5 万条进度回调**全部**被处理，结束时 `after info` 只剩 2 项，主循环 tick 最大间隔 16 ms。
- 原因：tkinter 官方线程模型说明「来自其它线程的调用会把事件投递到解释器事件队列，并在结果返回前阻塞调用方」。也就是说 worker **一次只能有一个在途 `after`**，队列天然不可能堆积。
- 所以「压垮 Tk 事件队列」这条假设**未复现**；真实代价是：吞吐上限 ~24k/s、发送节奏被主线程响应速度绑架（主线程一停，录入就停）、以及主循环退出后调用失败（`TclError` 被 `app.py:256` 吞掉，见 AU-04）。
- 补充：这不是「不可靠的线程用法」——文档明确支持跨线程调用；但在非 threaded 的 Tcl 构建（现已罕见）或主循环未运行时，调用会失败。

**⑤ `on_close` 里 `stop()` 后立即 `destroy` → 结论：部分成立。**

- 代码：`app.py:313-315`，无 `join`、无 `wait`。
- 实测：20 万字符 0 ms 运行中 destroy → 0.5 s 内字符数**没有增加**；但 `typing-worker` 仍 `is_alive()`，`engine.state` 停在 `TYPING`，说明 worker 卡在跨线程 Tcl 调用里，`_run` 的 `finally` 没跑。
- 代码路径上的理论上限是「destroy 后仍有 1 次击键」（`engine.py:226` 检查 stop 之后、`228-233` 发送之前存在窗口），本次实测为 0 次。
- 进程能正常退出（daemon 线程被强杀），但这是「碰巧没卡住」，不是设计保证。

**⑥ 纯空白被 `content.strip()` 拒绝；`undo=True` 但未绑 `Ctrl+Z/Y`；运行中可编辑/清空 → 结论：三条全部成立。**

- `app.py:216` → `strip()` 把 `"   "`、`"\n"` 判为空。
- `widgets.py:22-28` 只绑 `Control-a/v/c/x`；实测 Tk 8.6.12 `bind_class("Text", "<Control-z>")` 返回空串，`event_generate("<Control-z>")` 后内容不变。
- `app.py:202` 建 Text 时没有只读机制；`app.py:261-288` 的状态切换只动按钮，不动 Text；`app.py:180-181` 的清空按钮始终 `normal`，`app.py:236-237` 直接 `delete`，无确认。

**⑦ `_send` 只返回 bool，部分成功被当完全失败 → 结论：成立。**

- `win32_input.py:133` `return sent == len(events)`。`SendInput` 的返回值是「成功插入的事件数」，`0 < sent < len` 时会走 `else` 分支记 `failed_count`（`engine.py:237-238`），但前一部分事件已经进入系统输入队列。
- 危害不止统计失真：物理模式下一次发送是 `[Shift down, VK down, VK up, Shift up]`（`win32_input.py:180-186`），只插入前两个事件就会留下「Shift 还按着」的状态。
- 触发条件需要权限/桌面切换的瞬间，本次未复现 → 标「待确认」。

**⑧ `stop()` 后立刻 `start()` 是否存在最长 0.2 s 的「引擎正忙」竞态 → 结论：不成立，真实症状不同。**

- `engine.py:151-152` 只要 `is_active` 为真就立刻返回 `False`，根本走不到 `join(timeout=0.2)`；而 `join` 只在线程已死时才执行，等于死代码。
- 实测：`stop()` 后立即 `start()` → `False`；16 ms 后重试成功（0 ms 间隔、`_sleep_interruptible` 20 ms 分片）。
- GUI 侧真正的问题在 `app.py:213-214`：`is_active` 为真时**静默 return**，既没有提示也不会重试；`app.py:228` 的「引擎正忙」提示在现有控制流下不可达（主线程是唯一的启动者，`is_active` 不可能从假变真）。
- 所以用户感知是「连按 ESC→F6 没反应」，不是「弹窗说引擎正忙」。

**⑨ `\t` 的两种模式语义差异；输入法组词状态 → 结论：差异成立，组词行为待确认。**

- 实测 `VkKeyScanW('\t') = 9`（VK_TAB，shift=0）→ 物理模式发真实 Tab 键；Unicode 模式发 `wVk=0 + KEYEVENTF_UNICODE`，系统合成 `VK_PACKET` 的 `WM_KEYDOWN` 与 `WM_CHAR 0x09`。
- 对话框的焦点切换由 `IsDialogMessage` 处理按键消息，对 `VK_PACKET` 一般不做 Tab 导航 → **可能**出现「物理模式能跳字段、Unicode 模式只插入一个制表符」。具体表现依赖目标控件 → 待确认。
- 组词状态：`win32_input.py` 全程没有 IME 相关调用，注入的 `WM_CHAR` 与输入法组词窗口的交互没有定义。无法在无人值守下稳定复现 → 待确认。

**⑩ `HotkeyMonitor.reset()` 从未被调用；启动时按住 F6；轮询失败只提示一次 → 结论：三条全部成立。**

- `reset()` 只出现在 `hotkeys.py:59`（定义）与 `tests/test_hotkeys.py:77`（测试）；`app.py:76-86` 构造后直接 `_poll_hotkeys()`，没有预热。
- 首次 `poll()` 时 `_pressed` 全为 `False`（`hotkeys.py:41`），只要键是按下状态就触发（`hotkeys.py:53-55`）→ 启动瞬间按住 F6 会立即开始。
- `app.py:243-247`：异常只在 `_hotkey_errors == 1` 时改状态栏，之后不再提示，也**不会恢复**；更糟的是 `hotkeys.py:51-56` 的 action 抛异常会中断整个 for 循环，后续热键的 `_pressed` 不更新，形成「一个坏 action 饿死所有后续热键」。

### 2.4 待确认清单

以下结论无法在当前环境稳定复现，**未计入确定性结论**：

| 编号 | 待确认内容 | 需要的验证条件 |
| --- | --- | --- |
| AU-06 | `0 < inserted < total` 的实际触发条件与后果 | 权限边界/桌面切换瞬间，或可注入的假 `SendInput` |
| AU-15 | Unicode 模式下 `\t` 在对话框/表格控件中的表现 | 记事本、Excel、标准对话框各测一次 |
| AU-16 | IME 组词状态下的丢字/串字 | 微软拼音 + 记事本/浏览器，组词中开始录入 |
| AU-19 | 目标线程 hung 时 `SendInput` 是否阻塞、能否被停止 | 需要构造 hung 窗口（如挂起的进程） |

---

## 3. 安全与隐私核查

每条结论都给了证据；没有发现的写「未发现」。

| 检查项 | 结论 | 证据 |
| --- | --- | --- |
| 网络调用 | **未发现** | 对 `socket` / `urllib` / `requests` / `http` 做全仓检索无命中；`src/` 的 import 只有标准库与自身模块 |
| 动态执行 | **未发现** | 无 `eval` / `exec` / `compile` / `pickle` / `__import__`；唯一的 `subprocess` 在 `scripts/build.py:20,134`，只在构建期调用 PyInstaller，不进 exe 运行时 |
| 日志落盘 | **未发现** | `src/` 内无 `logging`、无 `open(`、无 `write(`、无 `tempfile`；异常只进状态栏与 `messagebox` 文案（`app.py:301-305`） |
| 正文外泄（文件/网络） | **未发现** | 正文只存在于 `Text` 控件、`TypingJob.text`、`strokes` 与 `SendInput` 参数中；进程退出即消失 |
| 正文外泄（剪贴板） | **存在，但仅限用户主动操作** | `widgets.py:36-37`（剪切）、`widgets.py:45-46`（复制）把选中文本写入系统剪贴板；`widgets.py:50-53`（粘贴）只读。程序不会自动写剪贴板，也不会在退出时清理 → 可能被 Windows 剪贴板历史/云同步保留 |
| 剪贴板残留 | **存在（同上）** | 同上；粘贴模式要到 4.2 才做，当前不涉及 |
| UIPI 绕过 | **未发现** | 无 `ShellExecute` / `runas` / `AdjustTokenPrivileges` / `UIAccess`；`packaging/keyboard_typer.spec:42-63` 未设 `uac_admin`，默认 asInvoker；失败只计数（`engine.py:235-238`） |
| UAC 安全桌面 / 锁屏 | **未涉及** | 无相关 API 调用 |
| 键盘监听范围 | **仅 3 个虚拟键，无钩子** | `constants.py:50-52`（VK_ESCAPE/VK_F6/VK_F7）+ `app.py:79-82`；`win32_input.py:152-153` 只用 `GetAsyncKeyState` 查询，未安装 `SetWindowsHookEx` |
| 设置持久化 | **未发现** | 无配置文件读写；`ROADMAP.md:9` 把持久化列为 3.x 计划 |
| 崩溃信息含正文 | **未发现** | `engine.py:205` 只拼 `f"{type(exc).__name__}: {exc}"`，来源是异常而非正文 |
| 单文件 exe 解包 | 运行时解包到 `%TEMP%` | PyInstaller onefile 的固有行为，解包内容是程序本身，不含用户正文 |

补充两条值得记录的观察：

1. `use_last_error=True`（`win32_input.py:91`）说明作者本来打算读错误码，但 `ctypes.get_last_error()` 从未被调用——这是 AU-14 的根因，也是 1.4 权限预检的入口。
2. 正文的隐私边界本质上是「逐字发给当前前台窗口」。AU-01（不锁窗口）既是安全问题也是隐私问题：切错窗口时，正文会被完整写进另一个应用（聊天框、工单系统、终端）。

---

## 4. 设计取舍清单

以下都是**刻意选择**，后续不要当成缺陷顺手改掉。要改的话，先改文档和 CHANGELOG。

| 决策 | 依据 | 代价 | 为什么不是缺陷 |
| --- | --- | --- | --- |
| 不做鼠标模拟 | `ROADMAP.md:26` | 无法操作需要点击的流程 | 产品定位是「文本录入」，加鼠标会让界面与状态机复杂度翻倍 |
| 不做云端同步 / 账号体系 | `ROADMAP.md:27` | 换机要重新配置 | 离线、无痕是隐私承诺的一部分 |
| 当前不做设置持久化 | `ARCHITECTURE.md:106`、`ROADMAP.md:9` | 每次启动都是默认参数 | 「拷走即用、不留痕迹」；3.1 会做，但要求绝不落盘正文 |
| 不用 `pynput`，零第三方依赖 | `README.md:100`、`ARCHITECTURE.md:100` | 自己声明 `ctypes` 结构体 | 少一个依赖、少一个监听线程、节奏更可控 |
| 默认走 `KEYEVENTF_UNICODE` | `ARCHITECTURE.md:101` | 少数只认真实按键的窗口要手动关掉 | 绕过输入法、支持中英文/符号/emoji |
| 保留 `VkKeyScanW` 真实按键模式 | `README.md:158`、`win32_input.py:176-178` | 依赖键盘布局；Ctrl/Alt 组合字符回退 Unicode | 游戏、远程桌面只响应硬件级按键 |
| 热键用 `GetAsyncKeyState` 轮询 | `hotkeys.py:1-8`、`ARCHITECTURE.md:103` | 30 ms 固定开销；后台节流时变慢 | 不注册系统热键，不抢别的程序的热键 |
| `ESC` 是全局停止键 | `app.py:81` | 在任何程序里按 ESC 都会停止录入 | 明确的安全阀，不是误触 |
| 当前不做 DPI 感知 | 硬约束 5、`ROADMAP.md:32` | 150% 缩放下界面由系统位图放大，略糊 | 开了会让 700×620 的固定尺寸挤爆布局；4.1 才解禁 |
| 窗口尺寸固定 700×620 | `constants.py:33` | 不能记住用户调整后的尺寸 | 配合「不做持久化」的便携定位 |
| 单文件 exe、无控制台 | `keyboard_typer.spec:55` | 出错时没有 stderr 可看 | 双击即用的分发形态；也是 AU-02「点了没反应」的背景 |
| 当前全量展开 `strokes` | `ARCHITECTURE.md:105` | 长文本内存与冻结（AU-02） | 现阶段的实现选择，1.1 会改成「可计算总数 + 惰性生成」 |
| 当前每击键一次 `root.after` | `ARCHITECTURE.md:80` | 吞吐上限 ~24k/s（AU-08） | 现阶段的实现选择，1.6 会改成队列 + 事件泵 |
| 当前不做失败重试 | `engine.py:235-238` | 一次失败就丢一个字符 | 1.4 会区分「完全没投递」和「部分投递」后再重试 |
| 测试不碰真实 `SendInput` | `ARCHITECTURE.md:139`、硬约束 4 | 系统层无自动化覆盖（AU-20） | 依赖前台窗口与权限，不适合进 CI；靠手工冒烟 |
| 没有 UI 自动化测试 | `ROADMAP.md:34` | 界面回归靠人 | 已登记为已知问题，不是遗漏 |
| 热键硬编码 F6/F7/ESC | `ROADMAP.md:10` | 可能与其它软件冲突 | 3.2 做可配置 |
| 不引入 import-linter | `ARCHITECTURE.md:54` | 约束靠 review | 目前模块少，CI 里加检查的成本 > 收益 |
| 不做游戏反作弊适配 | `ROADMAP.md:28` | —— | 属于规避技术保护措施，明确不做 |

**需要单独说明的一项：当前不锁定目标窗口。** 它现在被写进使用说明（`README.md:39`、`README.md:167`「倒计时期间切换到目标输入框」）当成使用约定，但和其他条目不同——这是 AU-01（P0）的成因，属于**计划内的能力缺口**（1.2 会改成技术保障），不是可以长期保留的取舍。把它列在这里，只是提醒：不要用「反正文档写了要自己切窗」来关掉相关 issue。

---

## 5. 建议修复顺序

### 5.1 推荐顺序

```
1.1  →  1.2  →  1.5  →  1.4  →  1.3  →  1.6
```

| 顺序 | 步骤 | 一句话理由 |
| :---: | --- | --- |
| 1 | 1.1 流式击键 + 输入上限 | 纯机械重构、46 个用例兜底，同时解锁 1.2 / 1.3 / 1.6 |
| 2 | 1.2 目标窗口锁定 + 切窗暂停 | 唯一的 P0：会把正文写进错误窗口 |
| 3 | 1.5 交互缺陷修复 | 每条几行代码，信任收益最高；也是 1.3 的前置 |
| 4 | 1.4 失败重试 + 权限预检 | 复用 1.2 的 probe；决定 1.3 的 offset 是否可信 |
| 5 | 1.3 断点续录 | 依赖 1.1 的 offset 语义 + 1.5 的只读/校验 |
| 6 | 1.6 ETA + 倒计时 + 事件泵 | 实测「压垮队列」不成立，紧迫性低于原计划 |

理由：

1. **1.1 先做**：它是唯一一个「纯机械重构 + 有 46 个既有用例兜底」的步骤，风险最低，却同时解锁 1.2 / 1.3 / 1.6 三条线（都要用 `count_strokes` / `iter_strokes`）。做完之后，主线程不再有 1–2 秒冻结，后面所有涉及长文本的验证才有意义。
2. **1.2 第二**：AU-01 是唯一的 P0。它不依赖 1.5，但依赖 1.1 定下的循环结构（在每次击键前插入前台检查点最自然）。
3. **1.5 第三**：`on_close` 等待、只读、空白文本、撤销、热键不弹模态框——每条都是几行代码，但直接决定用户信不信这个工具；而且「运行中文本只读」是 1.3「文本未变才允许续录」的前置条件。
4. **1.4 在 1.3 之前**：这是本审计与 `AI_PROMPTS.md` 依赖表的一处**建议偏离**。1.3 的核心是 `offset`（下一个待处理击键的全局下标）；如果「部分投递」仍被记成「完全失败」（AU-06），offset 就不可信，续录会重复或漏字。必须先把注入结果的三态（全成 / 部分 / 全败）定清楚，再让 offset 推进。
5. **1.6 最后**：本审计实测表明「0 ms 压垮事件队列」不成立，1.6 的紧迫性低于计划里的描述；它真正的价值是解开「节奏精度被 UI 绑架」，可以在 1.3 之后从容做。

### 5.2 为什么先做 1.1 再做 1.3

- **1.3 的产物是 `offset` 语义**，而 offset 只有在「序列可计算、可从中途开始」时才有定义。1.1 交付 `count_strokes` / `iter_strokes(start=...)` 之后，`start(job, offset)` 只是把 `start=offset` 透传下去；如果不先做 1.1，1.3 只能对 `build_strokes` 的返回值切片——**切片的前提仍然是先把整段展开成 list**，1.1 要消除的内存峰值原封不动，长文本仍然是「先冻结 2 秒，再续录」。
- **offset 与 `repeat` 分隔符的对应关系藏在列表里最容易错位**。`build_strokes` 在轮次之间按需补 `ENTER`（`engine.py:73-76`），`repeat > 1` 时「第 N 个击键」到底落在正文还是分隔符上，只有用统一的生成器 + `count_strokes` 才能保证一致；1.1 的验收项「`count_strokes == len(build_strokes)` 覆盖所有分支」正好把这个不变式锁死，1.3 才能安全地做 `0 <= offset < total` 的校验。
- **风险不对称**：1.1 不改任何用户可见行为（`build_strokes` 结果不变），失败会被 46 个用例立刻抓住；1.3 要动 UI 状态（保存上次任务、参数变化归零、按钮显隐）和引擎状态（cursor），联动面大得多。把低风险的地基先浇好，再盖有状态的楼层。
- **收益顺序**：1.1 让「1 万字 × 9999 次」从「冻结 + 0.8 GB」变成「立刻可算、按需生成」；1.3 的收益只在长任务中途停止时才体现。先让长任务可用，再让长任务可续。

### 5.3 不建议现在做的事

- 不要为了「顺手」把 1.2 的 `WindowProbe` 和 1.4 的 `integrity_level` 合并成一步：前者是「切窗就暂停」，后者是「开始前预检权限」，失败模式完全不同（一个是运行时状态，一个是启动前判定），合并后测试很难定位。
- 不要在 1.1 里顺手改 `on_progress` 签名或引入 Step 模型（那是 2.2）。
- 不要在 1.5 里改布局或把提示改成日志。

---

## 附录 A：实测环境与原始数据

**环境**：Windows 10/11，Python 3.10.11，Tcl/Tk 8.6.12（`tcl_platform(threaded) = 1`）。

**A.1 击键列表的规模成本**（`tracemalloc`，只读探针，不注入按键）

| 文本长度 | 重复 | 击键总数 | 构建耗时 | 峰值内存 | 每击键 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 200 | 2,000,199 | 0.04 s | 18.4 MiB | 9.59 B |
| 10,000 | 2,000 | 20,001,999 | 0.41 s | 162.4 MiB | 8.51 B |
| 100,000 | 20 | 2,000,019 | 0.12 s | 31.7 MiB | 16.15 B |
| 10,000 | 9,999 | 99,999,998 | ~1–2 s（外推） | ~810 MiB（外推） | 8.51 B |

结论：成本主要是列表指针（约 8 B/击键），不是 `Stroke` 对象本身（`sizeof(Stroke) = 48`，但重复轮次复用同一批对象）。

**A.2 跨线程 `root.after` 的压力**

- 5 万字符、0 ms：引擎 2.05 s 跑完（≈24.4k 击键/s），5 万条进度全部处理，结束时 `after info` 只剩 2 项，主循环 tick 最大间隔 16 ms，无积压。
- worker 线程里单次 `root.after(0, ...)`：中位 17 µs、p95 175 µs（阻塞等主线程）。
- 结论：队列不会雪崩，worker 被主线程节流。

**A.3 关闭窗口**

- 20 万字符、0 ms 运行中 `stop()` + `destroy()`：0.5 s 后字符数无增加；`typing-worker` 仍存活，`engine.state` 仍为 `TYPING`。

**A.4 焦点抢占**

- `TARGET-NOTEPAD` 在前台 → 触发 `start_typing` 的空文本分支 → 0.45 s 后前台变为 `#32770`「提示」；另一轮观测到对话框关闭后父窗口成为前台。

**A.5 其他**

- `ctypes.sizeof(_INPUT) = 40`（64 位下正确，`_MOUSEINPUT` 联合体声明完整）。
- `VkKeyScanW`：`'a'`→0x41/0x00，`'A'`→0x41/0x01，`'\t'`→0x09/0x00，`'中'`→-1，`'😀'`→ 不能作为单个 `WCHAR` 传入。
- `send_char("😀", bypass_ime=False)` → `ArgumentError: argument 1: TypeError: wrong type`。
- `HotkeyMonitor` 首帧 `poll()` 在键按住时立即触发；某个 action 抛异常后，后续 binding 的 `_pressed` 不更新。
- `TypingSettings.from_strings(..., countdown="abc")` → `ValueError`。

## 附录 B：与现状冲突、需要确认的事项

1. **硬约束里点名的模块与测试替身尚不存在**：`model.py` / `script.py` / `config.py`、`FakeProbe` / `FakeClipboard` 都是后续步骤（2.1 / 2.3 / 3.1 / 1.2 / 4.2）的产物。本步没有创建它们，也没有为了让约束「看起来成立」而留空文件。
2. **验收命令的解释器**：仓库没有虚拟环境，PATH 上的 `python`（3.13.12）缺 pytest/ruff，直接执行 `python -m pytest` 会报 `No module named pytest`。本步用 `C:/Users/zhuos/AppData/Local/Programs/Python/Python310/python.exe`（装有 pytest 9.2.0 / ruff 0.17.3）执行；三个命令的结果见 1.5。若需要在 3.9 / 3.12 / 3.13 上复验，交给 CI 矩阵。
3. **`docs/AI_PROMPTS.md` 未入库**：它当前是未跟踪文件，`docs/AUDIT.md` 同样是新增未跟踪文件。按本步要求没有 commit。
4. **本步没有修改任何代码、没有改版本号、没有新增依赖**，唯一新增文件是 `docs/AUDIT.md`。

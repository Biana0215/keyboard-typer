"""集中存放的常量：默认参数、取值范围、界面样式与 Win32 虚拟键码。

把数值集中到一处，后续做「设置持久化」「自定义热键」时只需改这里。
"""

from __future__ import annotations

# ---------------------------------------------------------------- 应用标识
APP_NAME = "keyboard-typer"
APP_DISPLAY_NAME = "键盘录入模拟器"
APP_SUMMARY = "把文本按设定节奏逐字输入到任意 Windows 窗口的桌面小工具"
APP_AUTHOR = "Biana_Zheshe"
APP_COPYRIGHT_YEAR = "2026"

# ---------------------------------------------------------------- 默认参数
#: 每个字符之间的间隔（毫秒）
DEFAULT_CHAR_DELAY_MS = 50
#: 回车 / 换行之间的间隔（毫秒）
DEFAULT_ENTER_DELAY_MS = 150
#: 重复录入次数
DEFAULT_REPEAT = 1
#: 点击开始后的倒计时秒数（留出切换窗口的时间）
DEFAULT_COUNTDOWN_SECONDS = 5
#: 单次击键完全没投递时的重试次数（部分投递不重试）
DEFAULT_RETRIES = 2
#: 重试之间的等待（毫秒）
DEFAULT_RETRY_DELAY_MS = 20
#: 全局热键轮询周期（毫秒），越小越跟手、CPU 占用略高
HOTKEY_POLL_INTERVAL_MS = 30

# ---------------------------------------------------------------- 取值范围
CHAR_DELAY_RANGE_MS = (0, 2000)
ENTER_DELAY_RANGE_MS = (0, 5000)
REPEAT_RANGE = (1, 9999)
COUNTDOWN_RANGE = (0, 30)
LINE_WAIT_RANGE_MS = (0, 60_000)

# ---------------------------------------------------------------- 输入上限
#: 单次录入的正文上限（归一化后的字符数），超过直接拒绝
MAX_INPUT_CHARS = 200_000
#: 单次录入的击键总数上限；超过时界面二次确认，引擎默认拒绝
MAX_STROKES = 2_000_000

# ---------------------------------------------------------------- 交互
#: 清空文本前需要二次确认的字数阈值（低于它直接清空，免得打扰）
CLEAR_CONFIRM_CHARS = 200
#: 事件泵的攒批周期（毫秒）：进度刷新频率的上限，33ms 约等于 30 帧/秒
PUMP_INTERVAL_MS = 33
#: 字数 / 预计耗时一行的防抖时间（毫秒），避免每个按键都重算整段文本
ESTIMATE_DEBOUNCE_MS = 250

# ---------------------------------------------------------------- 目标窗口
#: 读取窗口标题时的缓冲区长度（字符）
WINDOW_TITLE_MAX_CHARS = 256
#: 目标窗口是本程序时的提示文案
TARGET_IS_SELF_MESSAGE = "目标窗口是本程序，请先切换到目标输入框"
#: 目标进程完整性级别更高、注入必被拦截时的提示文案
TARGET_INTEGRITY_MESSAGE = "目标以更高权限运行，请右键以管理员身份运行本程序"

# ---------------------------------------------------------------- 窗口尺寸
#: 高度在 3.2 增加逐行参数后由 620 调到 660，否则正文区只剩 7 行
WINDOW_SIZE = (700, 660)
WINDOW_MIN_SIZE = (480, 400)

# ---------------------------------------------------------------- 字体配色
FONT_UI = ("Microsoft YaHei", 11)
FONT_MONO = ("Consolas", 11)
FONT_COUNTDOWN = ("Microsoft YaHei", 16, "bold")
FONT_FOOTER = ("Microsoft YaHei", 9)

COLOR_HINT = "#555555"
COLOR_STATUS = "#227744"
COLOR_COUNTDOWN = "#cc2222"
COLOR_FOOTER = "#999999"

# ---------------------------------------------------------------- 虚拟键码
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_LWIN = 0x5B
VK_F6 = 0x75
VK_F7 = 0x76

#: 组合键修饰键的按下顺序；松开时按相反顺序，避免目标窗口收到「半截」组合
VK_MODIFIER_ORDER = (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN)

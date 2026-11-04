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
#: 全局热键轮询周期（毫秒），越小越跟手、CPU 占用略高
HOTKEY_POLL_INTERVAL_MS = 30

# ---------------------------------------------------------------- 取值范围
CHAR_DELAY_RANGE_MS = (0, 2000)
ENTER_DELAY_RANGE_MS = (0, 5000)
REPEAT_RANGE = (1, 9999)

# ---------------------------------------------------------------- 窗口尺寸
WINDOW_SIZE = (700, 620)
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
VK_ESCAPE = 0x1B
VK_F6 = 0x75
VK_F7 = 0x76

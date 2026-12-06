"""全局主题：设计 token + Fusion 风格 + 深色 Palette + 集中 QSS + 内置字体。

只改观感不改逻辑：`apply_theme(app)` 在 `QApplication` 创建后调用一次即可。
所有颜色/尺寸/字体常量集中在这里（design tokens），其它 UI 文件引用本模块，
不再散落硬编码色值。

视觉基调（参照 Unicorn Studio 线上版，2026-12 重做）：
中性近黑 #101010 + 1px 发丝边框 + 衬线大标题（Noto Serif SC）+ 靛蓝仅用于
选中/焦点/循环区；主操作按钮为白底黑字。不用玻璃模糊、不用发光光斑。
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

# ---------------------------------------------------------------- 颜色 ----
BG_WINDOW = "#0E0E0E"        # 窗口底（菜单栏/状态栏/画布）
BG_PANEL = "#121212"         # 卡片/面板实底
BG_ELEVATED = "#171717"      # 菜单、弹层、悬停填充
BG_INPUT = "#141414"         # 输入框/下拉框
BG_HOVER = "#1B1B1B"

LINE = "#262626"             # 1px 发丝边框（卡片/控件）
LINE_SOFT = "#1C1C1C"        # 更弱的分隔线（行分隔）
LINE_STRONG = "#343434"      # 悬停时描边

TEXT = "#E6E6E6"             # 主文字
TEXT_MUTED = "#8C8C8C"       # 次要文字/说明
TEXT_FAINT = "#5C5C5C"       # 弱化/禁用
TEXT_ON_LIGHT = "#0A0A0A"    # 白底按钮上的文字

ICON = "#B4B4B4"
ICON_HOVER = "#FFFFFF"
ICON_DISABLED = "#4A4A4A"

ACCENT = "#6E6BFF"           # 靛蓝：只用于选中/焦点/循环区（占比 <5%）
ACCENT_SOFT = "rgba(110, 107, 255, 0.16)"
ACCENT_LINE = "rgba(110, 107, 255, 0.55)"
WHITE = "#FCFEFF"            # 主按钮底（参照站点的白色 CTA）

MUTE = "#E5484D"
SOLO = "#E0B24A"
OK = "#4CAF50"
WARN = "#D9A536"
FAIL = "#E5484D"
PLAYHEAD = "#FF6B6B"

# ---------------------------------------------------------------- 尺寸 ----
RADIUS = "3px"               # 按钮/输入框（站点 CTA 是 3px）
RADIUS_CHIP = "4px"          # M/S 芯片、A/B 小按钮
RADIUS_CARD = "10px"         # 面板卡片

ROW_HEIGHT = 30              # 轨道行高
TOOLBAR_HEIGHT = 40
TRANSPORT_HEIGHT = 60

# 动效（毫秒）：节奏集中在这里，整体调快/调慢只改这一组
MOTION_BASE = 260            # 单个区块淡入
MOTION_STAGGER = 55          # 区块之间的错峰
MOTION_DELAY = 90            # 第一块延迟
MOTION_FOCUS = 720           # 入场结束后把焦点交给工作区
MOTION_SPLASH_HOLD = 1500    # 启动窗最短停留
MOTION_SPLASH_FADE = 220     # 启动窗淡出

# 字号（px）
SIZE_DISPLAY = 30            # 空状态/启动窗衬线大标题
SIZE_TITLE = 17
SIZE_BODY = 13
SIZE_SMALL = 12
SIZE_CAPTION = 11
SIZE_TINY = 10

# ---------------------------------------------------------------- 字体 ----
FONT_DISPLAY = '"Noto Serif SC"'
FONT_UI = '"Inter", "Microsoft YaHei UI", "Segoe UI"'
FONT_MONO = '"Consolas", "Cascadia Mono", "Courier New", monospace'

FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
ASSET_DIR = (Path(__file__).resolve().parent / "assets").as_posix()
_FONT_FILES = ("Inter-VF.ttf", "NotoSerifSC-VF.ttf")
_loaded_families: list[str] = []


def load_fonts() -> list[str]:
    """注册随应用内嵌的字体（Inter 与 Noto Serif SC，均为 OFL 许可）。

    重复调用无副作用；字体缺失时静默跳过，界面退回系统字体栈。
    """
    global _loaded_families
    if _loaded_families:
        return list(_loaded_families)
    families: list[str] = []
    for name in _FONT_FILES:
        path = FONT_DIR / name
        if not path.exists():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            families.extend(QFontDatabase.applicationFontFamilies(font_id))
    _loaded_families = families
    return list(families)


def display_font(size: int = SIZE_DISPLAY,
                 weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """衬线展示字体（标题/启动窗）：负字距，贴近参考的大标题观感。"""
    font = QFont("Noto Serif SC")
    font.setPixelSize(int(size))
    font.setWeight(weight)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.02 * size)
    return font


def micro_font(size: int = SIZE_TINY) -> QFont:
    """小号宽字距标签（等宽大写感）：启动窗副标题、状态栏分组名。"""
    font = QFont()
    font.setPixelSize(int(size))
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.16 * size)
    return font


def _palette() -> QPalette:
    """深色 Palette：QMessageBox / QFileDialog / 未被 QSS 覆盖的原生部件用它兜底。"""
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(BG_WINDOW))
    p.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Base, QColor(BG_INPUT))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(BG_ELEVATED))
    p.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Button, QColor(BG_PANEL))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor(BG_ELEVATED))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.LinkVisited, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_FAINT))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(TEXT_FAINT))
    return p


def build_qss() -> str:
    """集中管理的全局样式表。段落注释对应界面的一个区域。"""
    return f"""
/* ================= 全局 ================= */
QWidget {{ font-family: {FONT_UI}; font-size: {SIZE_SMALL}px; color: {TEXT}; }}
QMainWindow {{ background: {BG_WINDOW}; }}
QDialog {{ background: {BG_WINDOW}; }}
QLabel {{ background: transparent; color: {TEXT}; }}
QLabel:disabled {{ color: {TEXT_FAINT}; }}

QToolTip {{
    background: {BG_ELEVATED}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 5px 8px; font-size: {SIZE_CAPTION}px;
}}

/* ================= 菜单栏 / 菜单 ================= */
QMenuBar {{
    background: {BG_WINDOW};
    border-bottom: 1px solid {LINE};
    padding: 2px 6px;
}}
QMenuBar::item {{
    padding: 5px 10px; border-radius: {RADIUS};
    color: {TEXT_MUTED}; background: transparent;
}}
QMenuBar::item:selected {{ background: {BG_ELEVATED}; color: {TEXT}; }}
QMenuBar::item:pressed {{ background: {BG_HOVER}; }}
QMenu {{
    background: {BG_ELEVATED}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: 6px; padding: 5px;
}}
QMenu::item {{
    padding: 6px 26px 6px 12px; border-radius: {RADIUS}; background: transparent;
}}
QMenu::item:selected {{ background: {BG_HOVER}; color: {TEXT}; }}
QMenu::item:disabled {{ color: {TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 6px; }}

/* ================= 工具栏 ================= */
QToolBar {{
    background: {BG_WINDOW};
    border: none; border-bottom: 1px solid {LINE};
    padding: 3px 8px; spacing: 1px;
}}
QToolBar::separator {{ width: 1px; background: {LINE}; margin: 8px 8px; }}
QToolButton {{
    background: transparent; color: #CFCFCF; border: none;
    border-radius: {RADIUS}; padding: 5px 10px; font-size: {SIZE_SMALL}px;
}}
QToolButton:hover {{ background: {BG_ELEVATED}; color: {TEXT}; }}
QToolButton:pressed {{ background: {BG_HOVER}; }}
QToolButton:disabled {{ color: {TEXT_FAINT}; }}
/* 主操作（分离）：白底黑字，和空状态的主按钮同一套语言 */
QToolButton#primaryAction {{
    background: {WHITE}; color: {TEXT_ON_LIGHT}; font-weight: 600;
    padding: 5px 12px;
}}
QToolButton#primaryAction:hover {{ background: #FFFFFF; color: {TEXT_ON_LIGHT}; }}
QToolButton#primaryAction:pressed {{ background: #E8EAEC; }}
QToolButton#primaryAction:disabled {{
    background: transparent; color: {TEXT_FAINT};
}}

/* ================= 状态栏 ================= */
QStatusBar {{
    background: {BG_WINDOW}; color: #B0B0B0;
    border-top: 1px solid {LINE};
    font-size: {SIZE_CAPTION}px;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {TEXT_MUTED}; font-size: {SIZE_CAPTION}px; }}

/* ================= 按钮 ================= */
QPushButton {{
    background: transparent; color: {TEXT};
    border: 1px solid {LINE_STRONG}; border-radius: {RADIUS};
    padding: 5px 14px; font-size: {SIZE_SMALL}px;
}}
QPushButton:hover {{ background: {BG_ELEVATED}; border-color: #4A4A4A; color: #FFFFFF; }}
QPushButton:pressed {{ background: {BG_HOVER}; }}
QPushButton:focus {{ border-color: {ACCENT_LINE}; }}
QPushButton:disabled {{
    background: transparent; border-color: {LINE}; color: {TEXT_FAINT};
}}
/* 主按钮：白底黑字（参照站点的 CTA），用于确认/主操作 */
QPushButton:default, QPushButton#primaryButton {{
    background: {WHITE}; border: 1px solid {WHITE};
    color: {TEXT_ON_LIGHT}; font-weight: 600;
}}
QPushButton:default:hover, QPushButton#primaryButton:hover {{
    background: #FFFFFF; border-color: #FFFFFF; color: {TEXT_ON_LIGHT};
}}
QPushButton:default:pressed, QPushButton#primaryButton:pressed {{
    background: #E8EAEC; border-color: #E8EAEC;
}}
QPushButton:default:disabled, QPushButton#primaryButton:disabled {{
    background: #2A2A2A; border-color: #2A2A2A; color: {TEXT_FAINT};
}}

/* ================= 输入框 / 下拉框 ================= */
QLineEdit {{
    background: {BG_INPUT}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 5px 9px; selection-background-color: {ACCENT};
}}
QLineEdit:hover {{ border-color: {LINE_STRONG}; }}
QLineEdit:focus {{ border-color: {ACCENT_LINE}; }}
QLineEdit:disabled {{ color: {TEXT_FAINT}; background: {BG_PANEL}; }}

QComboBox {{
    background: {BG_INPUT}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 4px 9px 4px 10px; min-height: 18px;
}}
QComboBox:hover {{ border-color: {LINE_STRONG}; }}
QComboBox:focus {{ border-color: {ACCENT_LINE}; }}
QComboBox:disabled {{ color: {TEXT_FAINT}; background: {BG_PANEL}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    image: url("{ASSET_DIR}/chevron-down.svg");
    width: 10px; height: 10px;
}}
QComboBox QAbstractItemView {{
    background: {BG_ELEVATED}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: 6px;
    padding: 4px; outline: 0;
    selection-background-color: {BG_HOVER}; selection-color: #FFFFFF;
}}

/* ================= 复选框 ================= */
QCheckBox {{ color: {TEXT}; spacing: 8px; padding: 2px 0; background: transparent; }}
QCheckBox:disabled {{ color: {TEXT_FAINT}; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border-radius: 2px;
    border: 1px solid #3A3A3A; background: {BG_INPUT};
}}
QCheckBox::indicator:hover {{ border-color: #5A5A5A; }}
QCheckBox::indicator:checked {{
    background: {WHITE}; border-color: {WHITE};
    image: url("{ASSET_DIR}/check.svg");
}}
QCheckBox::indicator:disabled {{ border-color: {LINE}; background: {BG_PANEL}; }}

/* ================= 滑块 ================= */
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{
    height: 3px; border-radius: 1px; background: #2A2A2A;
}}
QSlider::sub-page:horizontal {{ background: #8C8C8C; border-radius: 1px; }}
QSlider::add-page:horizontal {{ background: #2A2A2A; border-radius: 1px; }}
QSlider::handle:horizontal {{
    width: 10px; height: 10px; margin: -4px 0; border-radius: 5px;
    background: {WHITE}; border: none;
}}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; }}
QSlider::handle:horizontal:pressed {{ background: {ACCENT}; }}
QSlider::handle:horizontal:disabled {{ background: #3A3A3A; }}
QSlider:disabled::sub-page:horizontal {{ background: #2A2A2A; }}

/* 传输条定位滑块：悬停时整条加粗，手感更明确 */
QSlider#positionSlider::groove:horizontal {{ height: 4px; }}
QSlider#positionSlider::groove:horizontal:hover {{ height: 6px; }}
QSlider#positionSlider::sub-page:horizontal {{ background: {TEXT}; }}
QSlider#positionSlider::handle:horizontal {{ width: 11px; height: 11px; margin: -4px 0; border-radius: 6px; }}

/* ================= 进度条（状态栏：细条 + 独立百分比） ================= */
QProgressBar {{
    background: #242424; border: none; border-radius: 4px;
    min-height: 8px; max-height: 8px;
}}
QProgressBar::chunk {{ background: {TEXT}; border-radius: 4px; }}
QLabel#progressPercent {{
    font-family: {FONT_MONO}; font-size: {SIZE_CAPTION}px; color: {TEXT_MUTED};
    background: transparent;
}}

/* ================= 表格 / 列表 / 选项卡 ================= */
QTableWidget, QTableView {{
    background: transparent; color: {TEXT};
    border: 1px solid {LINE}; border-radius: 6px;
    gridline-color: {LINE_SOFT};
    alternate-background-color: transparent;
    selection-background-color: {ACCENT_SOFT}; selection-color: #FFFFFF;
}}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border: none; }}
QHeaderView::section {{
    background: transparent; color: {TEXT_MUTED};
    border: none; border-bottom: 1px solid {LINE};
    padding: 7px 10px; font-size: {SIZE_CAPTION}px;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

QTabWidget::pane {{
    border: 1px solid {LINE}; border-radius: 6px;
    background: transparent; top: -1px;
}}
QTabBar::tab {{
    background: transparent; color: {TEXT_MUTED};
    padding: 6px 14px; border-radius: {RADIUS}; margin: 3px 2px 0 2px;
}}
QTabBar::tab:selected {{ background: {BG_ELEVATED}; color: {TEXT}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}

QListWidget {{
    background: {BG_PANEL}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: 6px; padding: 4px;
    outline: 0;
}}
QListWidget::item {{ padding: 6px 9px; border-radius: {RADIUS}; }}
QListWidget::item:hover {{ background: {BG_ELEVATED}; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: #FFFFFF; }}
QListWidget::indicator {{ width: 14px; height: 14px; border-radius: 2px;
    border: 1px solid #3A3A3A; background: {BG_INPUT}; }}
QListWidget::indicator:checked {{
    background: {WHITE}; border-color: {WHITE};
    image: url("{ASSET_DIR}/check.svg");
}}

/* ================= 滚动条 / 分割器 ================= */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2E2E2E; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #454545; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2E2E2E; border-radius: 3px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: #454545; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {ACCENT}; }}

/* ================= 主窗口结构 ================= */
QFrame#card {{
    background: {BG_PANEL};
    border: 1px solid {LINE};
    border-radius: {RADIUS_CARD};
}}
TransportBar#transportBar {{
    background: {BG_PANEL};
    border: 1px solid {LINE};
    border-radius: {RADIUS_CARD};
}}

/* ---- 传输条内部 ---- */
QPushButton#playButton {{
    background: {WHITE}; border: none; border-radius: 20px; padding: 0;
}}
QPushButton#playButton:hover {{ background: #FFFFFF; }}
QPushButton#playButton:pressed {{ background: #D8DADD; }}
QPushButton#playButton:disabled {{ background: #2A2A2A; }}
QPushButton#stopButton {{
    background: transparent; border: 1px solid {LINE_STRONG};
    border-radius: 16px; padding: 0;
}}
QPushButton#stopButton:hover {{ background: {BG_ELEVATED}; border-color: #4A4A4A; }}
QPushButton#stopButton:disabled {{ border-color: {LINE}; }}
QLabel#timeLabel {{ font-family: {FONT_MONO}; font-size: {SIZE_SMALL}px; color: {TEXT}; background: transparent; }}
QLabel#volumeValue {{ font-family: {FONT_MONO}; font-size: {SIZE_CAPTION}px; color: {TEXT_MUTED}; background: transparent; }}
QLabel#transportCaption {{ color: {TEXT_MUTED}; font-size: {SIZE_CAPTION}px; background: transparent; }}
QPushButton#loopChip {{
    background: transparent; color: {TEXT_MUTED};
    border: 1px solid {LINE}; border-radius: {RADIUS_CHIP};
    padding: 2px 6px; font-size: {SIZE_CAPTION}px; font-weight: 600;
}}
QPushButton#loopChip:hover {{ border-color: {LINE_STRONG}; color: {TEXT}; }}
QPushButton#loopChip:checked {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton#loopToggle {{
    background: transparent; color: {TEXT_MUTED};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 4px 12px; font-size: {SIZE_CAPTION}px;
}}
QPushButton#loopToggle:hover {{ border-color: {LINE_STRONG}; color: {TEXT}; }}
QPushButton#loopToggle:checked {{
    background: {ACCENT_SOFT}; border-color: {ACCENT_LINE}; color: #C9C7FF;
}}
QPushButton#loopToggle:disabled {{ color: {TEXT_FAINT}; border-color: {LINE}; }}
QLabel#loopRange {{ font-family: {FONT_MONO}; font-size: {SIZE_CAPTION}px; color: {TEXT_MUTED}; background: transparent; }}

/* ---- 轨道面板内部 ---- */
QWidget#trackHeader {{ background: transparent; }}
QLabel#panelCaption {{ color: {TEXT_MUTED}; font-size: {SIZE_CAPTION}px; background: transparent; }}
QLabel#panelHint {{
    color: {TEXT_MUTED}; font-size: {SIZE_CAPTION}px; background: transparent;
}}
QWidget#trackRow {{
    background: transparent;
    border: none; border-bottom: 1px solid #242424;
    border-left: 2px solid transparent;
}}
QWidget#trackRow:hover {{ background: #161616; }}
QWidget#trackRow[selected="true"] {{
    background: #171717;
    border-left: 2px solid {ACCENT};
}}
QWidget#trackRow QLabel#trackName {{ color: {TEXT}; background: transparent; }}
QWidget#trackRow QLabel#trackName:checked {{ color: #FFFFFF; }}
QPushButton#chipM, QPushButton#chipS {{
    background: transparent; color: #CFCFCF;
    border: 1px solid {LINE}; border-radius: {RADIUS_CHIP};
    padding: 0; font-size: {SIZE_CAPTION}px; font-weight: 600;
}}
QPushButton#chipM:hover, QPushButton#chipS:hover {{
    background: {BG_ELEVATED}; border-color: {LINE_STRONG}; color: {TEXT};
}}
QPushButton#chipM:checked {{ background: {MUTE}; border-color: {MUTE}; color: #FFFFFF; }}
QPushButton#chipS:checked {{ background: {SOLO}; border-color: {SOLO}; color: #17120A; }}
QPushButton#chipM:disabled, QPushButton#chipS:disabled {{ color: {TEXT_FAINT}; border-color: {LINE}; }}
QLabel#gainValue {{ font-family: {FONT_MONO}; font-size: {SIZE_CAPTION}px; color: {TEXT_MUTED}; background: transparent; }}

/* ---- EQ：行尾芯片、行内展开区、段芯片、数值框 ---- */
QPushButton#eqChip {{
    background: transparent; color: {TEXT_FAINT};
    border: 1px solid {LINE}; border-radius: {RADIUS_CHIP};
    padding: 0; font-size: {SIZE_TINY}px; font-weight: 600;
    letter-spacing: 0.04em;
}}
QPushButton#eqChip:hover {{ border-color: {LINE_STRONG}; color: {TEXT}; }}
QPushButton#eqChip[active="true"] {{ color: #C9C7FF; border-color: {ACCENT_LINE}; }}
QPushButton#eqChip[bypassed="true"] {{ color: #4A4A4A; border-color: {LINE}; }}
QPushButton#eqChip[expanded="true"] {{
    background: {ACCENT_SOFT}; color: #FFFFFF; border-color: {ACCENT};
}}
QWidget#eqEditor {{
    background: #131313;
    border-left: 2px solid {ACCENT};
    border-bottom: 1px solid #242424;
}}
QPushButton#bandChip {{
    background: transparent; color: {TEXT_MUTED};
    border: 1px solid {LINE}; border-radius: 3px;
    padding: 0; font-size: {SIZE_TINY}px; font-weight: 600;
}}
QPushButton#bandChip:hover {{ border-color: {LINE_STRONG}; color: {TEXT}; }}
QPushButton#bandChip[active="true"] {{ color: {TEXT}; border-color: #3E3E3E; }}
QPushButton#bandChip:checked {{
    background: {ACCENT_SOFT}; border-color: {ACCENT}; color: #FFFFFF;
}}
QPushButton#eqAction {{
    background: transparent; color: {TEXT_MUTED};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 2px 8px; font-size: {SIZE_TINY}px;
}}
QPushButton#eqAction:hover {{ border-color: {LINE_STRONG}; color: {TEXT}; }}
QPushButton#eqAction:checked {{
    background: {ACCENT_SOFT}; border-color: {ACCENT_LINE}; color: #C9C7FF;
}}
QPushButton#eqAction:disabled {{ color: #3F3F3F; border-color: {LINE_SOFT}; }}
QDoubleSpinBox {{
    background: {BG_INPUT}; color: {TEXT};
    border: 1px solid {LINE}; border-radius: {RADIUS};
    padding: 2px 5px; font-family: {FONT_MONO}; font-size: {SIZE_CAPTION}px;
    selection-background-color: {ACCENT};
}}
QDoubleSpinBox:hover {{ border-color: {LINE_STRONG}; }}
QDoubleSpinBox:focus {{ border-color: {ACCENT_LINE}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 0; border: none; background: transparent;
}}

/* ---- 空状态（衬线大标题） ---- */
QLabel#emptyTitle {{
    color: {TEXT}; font-family: {FONT_DISPLAY}; font-size: {SIZE_DISPLAY}px;
    background: transparent;
}}
QLabel#aboutTitle {{
    color: {TEXT}; font-family: {FONT_DISPLAY}; font-size: 26px;
    background: transparent;
}}
QLabel#emptyHint {{ color: {TEXT_MUTED}; font-size: {SIZE_BODY}px; background: transparent; }}
QLabel#emptyFoot {{ color: {TEXT_FAINT}; font-size: {SIZE_TINY}px; background: transparent; }}
"""


def _install_translations(app: QApplication) -> None:
    """加载 Qt 自带的中文翻译：把 OK/Cancel、文件对话框等系统串换成中文。"""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    translator = QTranslator(app)
    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(QLocale("zh_CN"), "qtbase", "_", path):
        app.installTranslator(translator)
        app._qt_translator = translator          # 保持引用，避免被 GC


def _set_dark_title_bar(widget: QWidget) -> None:
    """把 Windows 原生标题栏切成深色（失败就保持系统默认，不影响使用）。"""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        enabled = ctypes.c_int(1)
        for attribute in (20, 19):               # 20: Win10 20H1+ / 19: 更早的预览版
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(   # type: ignore[attr-defined]
                    hwnd, attribute, ctypes.byref(enabled),
                    ctypes.sizeof(enabled)) == 0:
                break
    except Exception:
        pass


class _DarkTitleBarFilter(QObject):
    """给主窗口与对话框在显示时套用深色标题栏（菜单/提示气泡不动）。"""

    _TYPES = (Qt.WindowType.Window, Qt.WindowType.Dialog)

    def eventFilter(self, obj, event) -> bool:      # noqa: N802
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) \
                and obj.isWindow() and obj.windowType() in self._TYPES:
            _set_dark_title_bar(obj)
        return False


def _install_dark_title_bars(app: QApplication) -> None:
    if sys.platform != "win32":
        return
    filter_ = _DarkTitleBarFilter(app)
    app.installEventFilter(filter_)
    app._title_bar_filter = filter_                  # 保持引用，避免被 GC


def apply_theme(app: QApplication) -> None:
    """一次性应用：字体注册 + 中文翻译 + Fusion 风格 + 深色 Palette + 全局 QSS。"""
    load_fonts()
    _install_translations(app)
    _install_dark_title_bars(app)
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Inter", "Microsoft YaHei UI", "Segoe UI"])
    font.setPixelSize(SIZE_SMALL)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)
    app.setPalette(_palette())
    app.setStyleSheet(build_qss())

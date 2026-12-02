"""全局主题：设计 token + Fusion 风格 + 深色 Palette + 集中 QSS。

只改观感不改逻辑：`apply_theme(app)` 在 `QApplication` 创建后调用一次即可。
所有颜色/尺寸常量集中在这里（design tokens），其它 UI 文件引用本模块，
不再散落硬编码色值。

视觉基调：深色渐变底 + 玻璃质感面板 + 靛蓝点缀（docs/08-frontend-redesign-plan.md）。
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

# ---------------------------------------------------------------- 设计 token ----
ACCENT = "#6E9BFF"          # 靛蓝主色（点缀：滑块/选中/主按钮/循环区）
ACCENT_HI = "#7B97FF"       # 主色悬停
ACCENT_DEEP = "#4E63D8"     # 主色渐变深端
ACCENT_SOFT = "rgba(110, 155, 255, 0.16)"    # 主色 16% 填充（选中/激活底）

BG_WINDOW = "#0B0E13"       # 窗口基底（菜单栏/状态栏区域）
BG_DIALOG_TOP = "#0F1220"   # 对话框渐变上端
BG_DIALOG_BOTTOM = "#0A0C10"
BG_PANEL = "#12151D"        # 玻璃卡片实底（轨道面板/波形/传输条内部）

SURFACE = "rgba(255, 255, 255, 0.05)"        # 控件默认填充
SURFACE_HOVER = "rgba(255, 255, 255, 0.08)"
SURFACE_PRESS = "rgba(255, 255, 255, 0.04)"
SURFACE_DISABLED = "rgba(255, 255, 255, 0.02)"

BORDER = "rgba(255, 255, 255, 0.10)"         # 控件描边
BORDER_HOVER = "rgba(255, 255, 255, 0.20)"
BORDER_DISABLED = "rgba(255, 255, 255, 0.05)"
HAIRLINE = "rgba(255, 255, 255, 0.07)"       # 发丝分隔线

TEXT = "#D6DBE4"            # 主文字
TEXT_MUTED = "#8A93A6"      # 次要文字/表头
TEXT_FAINT = "#5C6474"      # 弱化/禁用文字
ICON = "#B7C0D4"            # 图标常色
ICON_HOVER = "#E8ECF4"      # 图标悬停
ICON_DISABLED = "#4A5160"   # 图标禁用

MUTE = "#E5484D"            # 静音 M
SOLO = "#E8B33D"            # 独奏 S
OK = "#3FB950"
WARN = "#D9A536"
FAIL = "#E5484D"

RADIUS = "8px"              # 控件圆角
RADIUS_CARD = "12px"        # 卡片圆角

FONT_UI = '"Microsoft YaHei UI", "Segoe UI"'
FONT_MONO = '"Consolas", "Cascadia Mono", "Courier New", monospace'


def _palette() -> QPalette:
    """深色 Palette：QMessageBox / QFileDialog / 未被 QSS 覆盖的原生部件用它兜底。"""
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(BG_WINDOW))
    p.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Base, QColor("#12161E"))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor("#161B24"))
    p.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Button, QColor("#171B24"))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1A1F29"))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.LinkVisited, QColor(ACCENT_DEEP))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_FAINT))
    for group in (QPalette.ColorGroup.Disabled,):
        p.setColor(group, QPalette.ColorRole.WindowText, QColor(TEXT_FAINT))
        p.setColor(group, QPalette.ColorRole.Text, QColor(TEXT_FAINT))
        p.setColor(group, QPalette.ColorRole.ButtonText, QColor(TEXT_FAINT))
    return p


def build_qss() -> str:
    """集中管理的全局样式表。段落注释对应界面的一个区域。"""
    return f"""
/* ================= 全局 ================= */
QWidget {{ font-family: {FONT_UI}; }}
QMainWindow {{ background: {BG_WINDOW}; }}
QDialog {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 {BG_DIALOG_TOP}, stop:1 {BG_DIALOG_BOTTOM});
}}
QLabel {{ background: transparent; color: {TEXT}; }}
QLabel:disabled {{ color: {TEXT_FAINT}; }}

QToolTip {{
    background: #1A1F29; color: {TEXT};
    border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 6px;
    padding: 5px 9px; font-size: 11px;
}}

/* ================= 菜单栏 / 菜单 ================= */
QMenuBar {{
    background: {BG_WINDOW};
    border-bottom: 1px solid {HAIRLINE};
    padding: 3px 8px;
}}
QMenuBar::item {{ padding: 5px 12px; border-radius: 6px; color: #C5CCDA; background: transparent; }}
QMenuBar::item:selected {{ background: rgba(255, 255, 255, 0.07); color: {ICON_HOVER}; }}
QMenuBar::item:pressed {{ background: rgba(255, 255, 255, 0.09); }}
QMenu {{
    background: #151922; color: #C5CCDA;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px; padding: 6px;
}}
QMenu::item {{
    padding: 6px 28px 6px 12px; border-radius: 6px; background: transparent;
}}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ICON_HOVER}; }}
QMenu::item:disabled {{ color: {TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: rgba(255, 255, 255, 0.08); margin: 6px 10px; }}
QMenu::icon {{ padding-left: 6px; }}

/* ================= 工具栏 ================= */
QToolBar {{
    background: rgba(255, 255, 255, 0.03);
    border: none; border-bottom: 1px solid {HAIRLINE};
    padding: 4px 10px; spacing: 2px;
}}
QToolBar::separator {{ width: 1px; background: rgba(255, 255, 255, 0.10); margin: 7px 8px; }}
QToolButton {{
    background: transparent; color: #C5CCDA; border: none;
    border-radius: {RADIUS}; padding: 5px 11px; font-size: 12px;
}}
QToolButton:hover {{ background: rgba(255, 255, 255, 0.06); color: {ICON_HOVER}; }}
QToolButton:pressed {{ background: rgba(255, 255, 255, 0.09); }}
QToolButton:disabled {{ color: {TEXT_FAINT}; }}

/* ================= 状态栏 ================= */
QStatusBar {{
    background: transparent; color: #9AA3B4;
    border-top: 1px solid {HAIRLINE};
    font-size: 11px;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: #9AA3B4; font-size: 11px; }}

/* ================= 按钮 ================= */
QPushButton {{
    background: {SURFACE}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: {RADIUS};
    padding: 5px 16px; font-size: 12px;
}}
QPushButton:hover {{ background: {SURFACE_HOVER}; border-color: {BORDER_HOVER}; color: {ICON_HOVER}; }}
QPushButton:pressed {{ background: {SURFACE_PRESS}; }}
QPushButton:focus {{ border-color: rgba(110, 155, 255, 0.45); }}
QPushButton:disabled {{ background: {SURFACE_DISABLED}; border-color: {BORDER_DISABLED}; color: {TEXT_FAINT}; }}
/* 对话框默认按钮（确认键）= 主按钮 */
QPushButton:default {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 {ACCENT_HI}, stop:1 {ACCENT_DEEP});
    border: 1px solid rgba(255, 255, 255, 0.20);
    color: #FFFFFF; font-weight: 600;
}}
QPushButton:default:hover {{ background: {ACCENT_HI}; border-color: rgba(255, 255, 255, 0.28); }}
QPushButton:default:pressed {{ background: {ACCENT_DEEP}; }}
QPushButton:default:disabled {{
    background: rgba(110, 155, 255, 0.22); border-color: transparent; color: rgba(255, 255, 255, 0.45);
}}
/* 空状态主按钮（非对话框默认键，用 objectName 指定） */
QPushButton#primaryButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 {ACCENT_HI}, stop:1 {ACCENT_DEEP});
    border: 1px solid rgba(255, 255, 255, 0.20);
    color: #FFFFFF; font-weight: 600;
}}
QPushButton#primaryButton:hover {{ background: {ACCENT_HI}; border-color: rgba(255, 255, 255, 0.28); }}
QPushButton#primaryButton:pressed {{ background: {ACCENT_DEEP}; }}
QPushButton#primaryButton:disabled {{
    background: rgba(110, 155, 255, 0.22); border-color: transparent; color: rgba(255, 255, 255, 0.45);
}}

/* ================= 输入框 / 下拉框 ================= */
QLineEdit {{
    background: rgba(255, 255, 255, 0.04); color: {TEXT};
    border: 1px solid {BORDER}; border-radius: {RADIUS};
    padding: 5px 10px; selection-background-color: rgba(110, 155, 255, 0.35);
}}
QLineEdit:hover {{ border-color: {BORDER_HOVER}; }}
QLineEdit:focus {{ border-color: rgba(110, 155, 255, 0.55); background: rgba(255, 255, 255, 0.06); }}
QLineEdit:disabled {{ color: {TEXT_FAINT}; background: {SURFACE_DISABLED}; }}

QComboBox {{
    background: {SURFACE}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: {RADIUS};
    padding: 4px 10px 4px 12px; min-height: 20px;
}}
QComboBox:hover {{ background: {SURFACE_HOVER}; border-color: {BORDER_HOVER}; }}
QComboBox:focus {{ border-color: rgba(110, 155, 255, 0.55); }}
QComboBox:disabled {{ color: {TEXT_FAINT}; background: {SURFACE_DISABLED}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: #151922; color: {TEXT};
    border: 1px solid rgba(255, 255, 255, 0.12); border-radius: 8px;
    padding: 4px; outline: 0;
    selection-background-color: {ACCENT_SOFT}; selection-color: {ICON_HOVER};
}}

/* ================= 复选框 ================= */
QCheckBox {{ color: #C5CCDA; spacing: 8px; padding: 2px 0; background: transparent; }}
QCheckBox:disabled {{ color: {TEXT_FAINT}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background: rgba(255, 255, 255, 0.04);
}}
QCheckBox::indicator:hover {{ border-color: rgba(255, 255, 255, 0.40); }}
QCheckBox::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT};
}}
QCheckBox::indicator:disabled {{
    border-color: {BORDER_DISABLED}; background: {SURFACE_DISABLED};
}}

/* ================= 滑块 ================= */
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{
    height: 4px; border-radius: 2px; background: rgba(255, 255, 255, 0.10);
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(110, 155, 255, 0.55), stop:1 {ACCENT});
    border-radius: 2px;
}}
QSlider::add-page:horizontal {{ background: rgba(255, 255, 255, 0.07); border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
    background: #E8ECF4; border: 1px solid rgba(255, 255, 255, 0.25);
}}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; border-color: {ACCENT}; }}
QSlider::handle:horizontal:pressed {{ background: {ACCENT}; border-color: {ACCENT}; }}
QSlider::handle:horizontal:disabled {{ background: #3A3F4A; border-color: {BORDER_DISABLED}; }}
QSlider:disabled::sub-page:horizontal {{ background: rgba(255, 255, 255, 0.06); }}

/* 传输条定位滑块：悬停时整条加粗，手感更明确 */
QSlider#positionSlider::groove:horizontal {{ height: 5px; border-radius: 2px; }}
QSlider#positionSlider::groove:horizontal:hover {{ height: 7px; }}
QSlider#positionSlider::handle:horizontal {{ width: 13px; height: 13px; margin: -4px 0; border-radius: 6px; }}

/* ================= 进度条 ================= */
QProgressBar {{
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 7px;
    color: #C5CCDA; text-align: center; font-size: 10px; font-weight: 600;
    min-height: 14px; max-height: 14px;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 {ACCENT_DEEP}, stop:1 {ACCENT});
    border-radius: 6px;
}}

/* ================= 表格 / 列表 / 选项卡 ================= */
QTableWidget, QTableView {{
    background: transparent; color: #C5CCDA;
    border: 1px solid {BORDER}; border-radius: 10px;
    gridline-color: rgba(255, 255, 255, 0.05);
    alternate-background-color: rgba(255, 255, 255, 0.02);
    selection-background-color: {ACCENT_SOFT}; selection-color: {ICON_HOVER};
}}
QTableWidget::item, QTableView::item {{ padding: 4px 8px; border: none; }}
QHeaderView::section {{
    background: rgba(255, 255, 255, 0.04); color: {TEXT_MUTED};
    border: none; border-bottom: 1px solid {BORDER};
    padding: 7px 10px; font-size: 11px;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

QTabWidget::pane {{
    border: 1px solid {BORDER}; border-radius: 8px;
    background: rgba(255, 255, 255, 0.02);
    top: -1px;
}}
QTabBar::tab {{
    background: transparent; color: {TEXT_MUTED};
    padding: 6px 16px; border-radius: 6px; margin: 3px 2px 0 2px;
}}
QTabBar::tab:selected {{ background: {ACCENT_SOFT}; color: {ICON_HOVER}; }}
QTabBar::tab:hover:!selected {{ color: #C5CCDA; }}

QListWidget {{
    background: rgba(255, 255, 255, 0.03); color: #C5CCDA;
    border: 1px solid {BORDER}; border-radius: 10px; padding: 4px;
    outline: 0;
}}
QListWidget::item {{ padding: 6px 10px; border-radius: 6px; }}
QListWidget::item:hover {{ background: rgba(255, 255, 255, 0.05); }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {ICON_HOVER}; }}
QListWidget::indicator {{ width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 0.22); background: rgba(255, 255, 255, 0.04); }}
QListWidget::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

/* ================= 滚动条 / 分割器 ================= */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255, 255, 255, 0.12); border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(255, 255, 255, 0.22); }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: rgba(255, 255, 255, 0.12); border-radius: 4px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: rgba(255, 255, 255, 0.22); }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: rgba(110, 155, 255, 0.22); }}

/* ================= 主窗口结构 ================= */
QFrame#card {{
    background: {BG_PANEL};
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
}}
TransportBar#transportBar {{
    background: {BG_PANEL};
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: {RADIUS_CARD};
}}

/* ---- 传输条内部 ---- */
QPushButton#playButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 {ACCENT_HI}, stop:1 {ACCENT_DEEP});
    border: none; border-radius: 20px; padding: 0;
}}
QPushButton#playButton:hover {{ background: {ACCENT_HI}; }}
QPushButton#playButton:pressed {{ background: {ACCENT_DEEP}; }}
QPushButton#playButton:disabled {{ background: rgba(110, 155, 255, 0.20); }}
QPushButton#stopButton {{
    background: transparent; border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 16px; padding: 0;
}}
QPushButton#stopButton:hover {{ background: rgba(255, 255, 255, 0.07); border-color: {BORDER_HOVER}; }}
QPushButton#stopButton:disabled {{ border-color: {BORDER_DISABLED}; }}
QLabel#timeLabel {{ font-family: {FONT_MONO}; font-size: 12px; color: {TEXT}; background: transparent; }}
QLabel#volumeValue {{ font-family: {FONT_MONO}; font-size: 11px; color: {TEXT_MUTED}; background: transparent; }}
QLabel#transportCaption {{ color: {TEXT_MUTED}; font-size: 11px; background: transparent; }}
QPushButton#loopChip {{
    background: transparent; color: #C5CCDA;
    border: 1px dashed rgba(255, 255, 255, 0.22); border-radius: 6px;
    padding: 3px 8px; font-size: 11px; font-weight: 600;
}}
QPushButton#loopChip:hover {{ border-color: rgba(255, 255, 255, 0.42); color: {ICON_HOVER}; }}
QPushButton#loopToggle {{
    background: transparent; color: #C5CCDA;
    border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 8px;
    padding: 4px 14px; font-size: 12px;
}}
QPushButton#loopToggle:hover {{ border-color: {BORDER_HOVER}; color: {ICON_HOVER}; }}
QPushButton#loopToggle:checked {{
    background: {ACCENT_SOFT}; border-color: rgba(110, 155, 255, 0.55); color: #AFC4FF;
}}
QPushButton#loopToggle:disabled {{ color: {TEXT_FAINT}; border-color: {BORDER_DISABLED}; }}
QLabel#loopRange {{ font-family: {FONT_MONO}; font-size: 11px; color: {TEXT_MUTED}; background: transparent; }}

/* ---- 轨道面板内部 ---- */
QWidget#trackHeader {{ background: transparent; }}
QLabel#panelCaption {{ color: {TEXT_MUTED}; font-size: 11px; background: transparent; }}
QWidget#trackRow {{
    background: transparent;
    border-left: 2px solid transparent; border-radius: 6px;
}}
QWidget#trackRow:hover {{ background: rgba(255, 255, 255, 0.03); }}
QWidget#trackRow[selected="true"] {{
    background: {ACCENT_SOFT};
    border-left: 2px solid {ACCENT};
}}
QWidget#trackRow QLabel#trackName {{ color: {TEXT}; background: transparent; }}
QWidget#trackRow QLabel#trackName:checked {{ color: #C7D2FF; }}
QPushButton#chipM, QPushButton#chipS {{
    background: transparent; color: #C5CCDA;
    border: 1px solid rgba(255, 255, 255, 0.16); border-radius: 6px;
    padding: 0; font-size: 11px; font-weight: 600;
}}
QPushButton#chipM:hover, QPushButton#chipS:hover {{
    background: rgba(255, 255, 255, 0.05); border-color: rgba(255, 255, 255, 0.30);
}}
QPushButton#chipM:checked {{ background: {MUTE}; border-color: {MUTE}; color: #FFFFFF; }}
QPushButton#chipS:checked {{ background: {SOLO}; border-color: {SOLO}; color: #1A1408; }}
QPushButton#chipM:disabled, QPushButton#chipS:disabled {{ color: {TEXT_FAINT}; border-color: {BORDER_DISABLED}; }}
QLabel#gainValue {{ font-family: {FONT_MONO}; font-size: 11px; color: #C5CCDA; background: transparent; }}
QLabel#emptyTitle {{ color: {TEXT}; font-size: 13px; font-weight: 600; background: transparent; }}
QLabel#emptyHint {{ color: {TEXT_MUTED}; font-size: 11px; background: transparent; }}
QLabel#emptyFoot {{ color: {TEXT_FAINT}; font-size: 10px; background: transparent; }}
"""


def apply_theme(app: QApplication) -> None:
    """一次性应用：Fusion 风格（QSS 生效前提）+ 深色 Palette + 全局 QSS + 界面字体。"""
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI", 9)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)
    app.setPalette(_palette())
    app.setStyleSheet(build_qss())

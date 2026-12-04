"""设计 token / 字体 / QSS 的契约测试（不依赖具体像素，只锁行为）。"""
from __future__ import annotations

from PySide6.QtGui import QFont

from app.ui import theme


def test_fonts_are_bundled_and_loaded():
    families = theme.load_fonts()
    assert "Noto Serif SC" in families
    assert "Inter" in families


def test_display_font_is_serif_with_tight_tracking():
    font = theme.display_font(30)
    assert font.family() == "Noto Serif SC"
    assert font.pixelSize() == 30
    assert font.letterSpacing() < 0          # 参考站的大标题是负字距
    assert font.weight() == QFont.Weight.Normal


def test_qss_covers_core_widgets_and_uses_assets():
    qss = theme.build_qss()
    for selector in ("QToolBar", "QMenu", "QSlider", "QProgressBar",
                     "QPushButton#primaryButton", "QLabel#emptyTitle"):
        assert selector in qss
    assert "check.svg" in qss               # 复选框对勾（QSS 自绘）
    assert "chevron-down.svg" in qss        # 下拉箭头
    assert theme.ACCENT in qss


def test_primary_button_is_white_with_dark_text():
    qss = theme.build_qss()
    assert theme.WHITE in qss
    assert theme.TEXT_ON_LIGHT in qss


def test_palette_is_dark():
    palette = theme._palette()
    assert palette.window().color().name().lower() == theme.BG_WINDOW.lower()
    assert palette.windowText().color().name().lower() == theme.TEXT.lower()

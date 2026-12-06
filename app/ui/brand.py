"""品牌资源：应用名、图标，以及启动窗/关于页共用的 R 标记。

这里是图标的**唯一源**：`scripts/make_icon.py` 也从这里取 SVG 生成 .ico/.png，
所以启动窗画的标记和任务栏图标不会长歪。

标记几何（512×512 画布）：
- 圆角方块底（半径 112）+ 一条 8% 白的发丝边；
- 白色几何 R（笔画 82，两端圆头）；
- R 的空腔里三条电平条，应用主色靛蓝。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSET_DIR = Path(__file__).resolve().parent / "assets"
ICON_PATH = ASSET_DIR / "app.ico"
PNG_PATH = ASSET_DIR / "app.png"
MARK_PATH = ASSET_DIR / "app_mark.svg"

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

MARK_FG = "#F4F4F4"
MARK_ACCENT = "#6E6BFF"
MARK_BG_TOP = "#1A1A1A"
MARK_BG_BOTTOM = "#0B0B0B"

# (x, y, 宽, 高)：三条电平在 512 画布上的位置
BAR_RECTS = ((219.0, 180.0, 18.0, 64.0),
             (257.0, 166.0, 18.0, 92.0),
             (295.0, 188.0, 18.0, 48.0))

_TILE = """
<defs>
  <linearGradient id="tile" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>
  </linearGradient>
</defs>
<rect width="512" height="512" rx="112" fill="url(#tile)"/>
<rect x="2" y="2" width="508" height="508" rx="110" fill="none"
      stroke="#FFFFFF" stroke-opacity="0.08" stroke-width="4"/>
"""

_R_PATHS = """
<path d="M152 380 V124 H292 a88 88 0 0 1 0 176 H152" fill="none"
      stroke="{fg}" stroke-width="{stroke}" stroke-linecap="round"
      stroke-linejoin="round"/>
<path d="M252 300 L360 400" fill="none" stroke="{fg}"
      stroke-width="{stroke}" stroke-linecap="round"/>
"""

_THREE_BARS = """
<g fill="{accent}">
  <rect x="219" y="180" width="18" height="64" rx="9"/>
  <rect x="257" y="166" width="18" height="92" rx="9"/>
  <rect x="295" y="188" width="18" height="48" rx="9"/>
</g>
"""

_ONE_BAR = """
<g fill="{accent}"><rect x="240" y="164" width="40" height="96" rx="20"/></g>
"""


def svg_for(size: int, *, bars: bool = True, stroke: int | None = None) -> str:
    """按目标尺寸挑细节档位：16/24 px 去掉细电平、笔画加粗，否则会糊。"""
    if stroke is None:
        stroke = 94 if size <= 16 else (88 if size <= 24 else 82)
    body = _TILE.format(top=MARK_BG_TOP, bottom=MARK_BG_BOTTOM)
    body += _R_PATHS.format(fg=MARK_FG, stroke=stroke)
    if bars:
        if size <= 16:
            pass
        elif size <= 24:
            body += _ONE_BAR.format(accent=MARK_ACCENT)
        else:
            body += _THREE_BARS.format(accent=MARK_ACCENT)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            f'{body}</svg>')


def svg_master() -> str:
    """512 母版（保存成 app_mark.svg，也用于大尺寸预览）。"""
    return svg_for(512)


def app_icon() -> QIcon:
    """任务栏/窗口图标：优先多尺寸 .ico，Qt 不支持时退回 PNG。"""
    icon = QIcon(str(ICON_PATH))
    if icon.isNull() and PNG_PATH.exists():
        icon = QIcon(str(PNG_PATH))
    return icon


def mark_pixmap(size: int, *, bars: bool = True, dpr: float = 1.0) -> QPixmap:
    """把标记渲染成位图；`bars=False` 只画 R（启动窗自己动画画电平条）。"""
    pixel = max(8, int(round(size * max(1.0, dpr))))
    renderer = QSvgRenderer(QByteArray(svg_for(size, bars=bars).encode("utf-8")))
    pixmap = QPixmap(pixel, pixel)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, pixel, pixel))
    painter.end()
    pixmap.setDevicePixelRatio(max(1.0, dpr))
    return pixmap


def draw_bars(painter: QPainter, rect: QRectF, scales=(1.0, 1.0, 1.0)) -> None:
    """在 `rect`（512 画布坐标系）里画三条电平，`scales` 是各自的高度比例。"""
    scale = rect.width() / 512.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(MARK_ACCENT))
    for (x, y, width, height), factor in zip(BAR_RECTS, scales):
        factor = max(0.0, min(1.0, float(factor)))
        if factor <= 0.001:
            continue
        bar_height = height * factor
        painter.drawRoundedRect(
            QRectF(rect.x() + x * scale,
                   rect.y() + (y + height - bar_height) * scale,
                   width * scale, bar_height * scale),
            width * scale / 2, bar_height * scale / 2)
    painter.restore()


__all__ = ["ASSET_DIR", "ICON_PATH", "PNG_PATH", "MARK_PATH", "ICO_SIZES",
           "BAR_RECTS", "svg_for", "svg_master", "app_icon", "mark_pixmap",
           "draw_bars"]

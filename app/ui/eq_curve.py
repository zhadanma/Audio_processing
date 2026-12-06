"""EQ 曲线编辑器：对数频率轴（20 Hz–20 kHz）+ ±15 dB，5 个可拖节点。

自绘（不引入 pyqtgraph 的第二个 PlotWidget）：曲线用与音频**同一套系数**算频响
（`app/core/eq.py` 的 `response_db`），所以看到的形状就是听到的形状。

交互（docs/09 §5.2）：
- 拖动节点：横向改频率（对数），纵向改增益；按住 Shift 只改增益、Ctrl 只改频率；
- 滚轮悬停节点：改 Q（架式段是斜率 S）；
- 双击节点：该段增益归零；
- 单击空白：取消选中；
- 键盘（Tab 聚焦后）：←/→ 改频率，↑/↓ 改增益，Esc 取消选中。
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.core.eq import (
    BandParams,
    EqParams,
    clamp_freq,
    clamp_gain,
    clamp_q,
    response_db,
    sanitize,
)
from app.ui import theme

F_MIN, F_MAX = 20.0, 20000.0
DB_VIEW = 15.0                       # 纵向显示范围 ±15 dB
GRID_FREQS = (20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0,
              10000.0, 20000.0)
LABEL_FREQS = (20.0, 100.0, 1000.0, 10000.0)
GRID_DBS = (-15.0, -10.0, -5.0, 5.0, 10.0, 15.0)

PAD_L, PAD_R, PAD_T, PAD_B = 30, 10, 9, 17
NODE_RADIUS = 4.0
NODE_RADIUS_SELECTED = 5.0
HIT_RADIUS = 10.0
CURVE_POINTS = 220


def _fmt_hz(freq: float) -> str:
    if freq >= 1000.0:
        value = freq / 1000.0
        return f"{value:.0f}k" if abs(value - round(value)) < 0.05 else f"{value:.1f}k"
    return f"{freq:.0f}"


class EqCurve(QWidget):
    """一条轨 EQ 的频响曲线 + 5 个可拖节点。"""

    bandEdited = Signal(int, float, float, float)   # index, freq, gain, q
    bandSelected = Signal(int)                      # -1 = 没有选中

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bands: list[BandParams] = list(sanitize(EqParams()).bands)
        self._enabled = True
        self._selected = 0
        self._drag: int | None = None
        self._hover: int | None = None
        self._color = QColor("#9FB5D6")
        self._sample_rate = 44100
        self.setMinimumHeight(96)
        self.setMinimumWidth(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAccessibleName("轨道 EQ 曲线")
        self.setToolTip(
            "拖动节点：改频率 / 增益（Shift 只改增益，Ctrl 只改频率）\n"
            "滚轮悬停节点：改 Q（架式段为斜率）\n"
            "双击节点：该段归零 · 方向键：微调选中段")

    # ---------- 数据 ----------
    def set_bands(self, bands) -> None:
        self._bands = list(sanitize(EqParams(bands=tuple(bands))).bands)
        self._selected = max(0, min(self._selected, len(self._bands) - 1))
        self.update()

    def bands(self) -> tuple[BandParams, ...]:
        return tuple(self._bands)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.update()

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def set_sample_rate(self, sample_rate: int) -> None:
        self._sample_rate = int(sample_rate) or 44100
        self.update()

    @property
    def selected(self) -> int:
        return self._selected

    def set_selected(self, index: int) -> None:
        index = max(-1, min(int(index), len(self._bands) - 1))
        if index == self._selected:
            return
        self._selected = index
        self.update()
        self.bandSelected.emit(index)

    def select_band(self, index: int) -> None:
        self.set_selected(index)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    # ---------- 坐标换算 ----------
    def _plot_rect(self) -> QRectF:
        return QRectF(PAD_L, PAD_T,
                      max(1.0, self.width() - PAD_L - PAD_R),
                      max(1.0, self.height() - PAD_T - PAD_B))

    def _x_of(self, freq: float) -> float:
        rect = self._plot_rect()
        span = math.log10(F_MAX / F_MIN)
        ratio = math.log10(max(freq, F_MIN) / F_MIN) / span
        return rect.left() + ratio * rect.width()

    def _freq_at(self, x: float) -> float:
        rect = self._plot_rect()
        ratio = (x - rect.left()) / max(1.0, rect.width())
        ratio = min(max(ratio, 0.0), 1.0)
        span = math.log10(F_MAX / F_MIN)
        return F_MIN * (10.0 ** (ratio * span))

    def _y_of(self, gain_db: float) -> float:
        rect = self._plot_rect()
        clipped = min(max(gain_db, -DB_VIEW), DB_VIEW)
        return rect.top() + (DB_VIEW - clipped) / (2 * DB_VIEW) * rect.height()

    def _gain_at(self, y: float) -> float:
        rect = self._plot_rect()
        ratio = (y - rect.top()) / max(1.0, rect.height())
        ratio = min(max(ratio, 0.0), 1.0)
        return DB_VIEW - ratio * 2 * DB_VIEW

    # ---------- 绘制 ----------
    def paintEvent(self, event) -> None:            # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(theme.LINE), 1))
        painter.setBrush(QColor("#0D0D0D"))
        painter.drawRoundedRect(frame, 6, 6)

        plot = self._plot_rect()
        if plot.width() < 8 or plot.height() < 8:
            return
        painter.setOpacity(0.45 if not self._enabled else 1.0)
        self._draw_grid(painter, plot)
        painter.save()
        painter.setClipRect(plot)
        self._draw_curve(painter, plot)
        if 0 <= self._selected < len(self._bands):
            x = self._x_of(self._bands[self._selected].freq_hz)
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        self._draw_nodes(painter, plot)
        painter.restore()

        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.ACCENT_LINE), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(frame.adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)

    def _draw_grid(self, painter: QPainter, plot: QRectF) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(QColor("#1E1E1E"), 1))
        for freq in GRID_FREQS:
            x = self._x_of(freq)
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        for db in GRID_DBS:
            y = self._y_of(db)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        y0 = self._y_of(0.0)
        painter.setPen(QPen(QColor("#3A3A3A"), 1))
        painter.drawLine(QPointF(plot.left(), y0), QPointF(plot.right(), y0))

        font = QFont(self.font())
        font.setPixelSize(9)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_FAINT))
        for freq in LABEL_FREQS:
            x = self._x_of(freq)
            text = _fmt_hz(freq)
            width = painter.fontMetrics().horizontalAdvance(text)
            painter.drawText(QPointF(x - width / 2, plot.bottom() + 12), text)
        for db, text in ((DB_VIEW, "+15"), (0.0, "0"), (-DB_VIEW, "-15")):
            y = self._y_of(db)
            painter.drawText(QPointF(4, y + 3), text)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    def _draw_curve(self, painter: QPainter, plot: QRectF) -> None:
        freqs = np.logspace(math.log10(F_MIN), math.log10(F_MAX), CURVE_POINTS)
        db = response_db(self._bands, freqs, self._sample_rate)
        db = np.clip(db, -DB_VIEW, DB_VIEW)
        points = [QPointF(self._x_of(float(f)), self._y_of(float(g)))
                  for f, g in zip(freqs, db)]
        if len(points) < 2:
            return

        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        zero_y = self._y_of(0.0)
        area = QPainterPath(line)
        area.lineTo(QPointF(points[-1].x(), zero_y))
        area.lineTo(QPointF(points[0].x(), zero_y))
        area.closeSubpath()

        fill = QColor(self._color)
        fill.setAlpha(42)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(area)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self._color, 1.6))
        painter.drawPath(line)

    def _draw_nodes(self, painter: QPainter, plot: QRectF) -> None:
        for index, band in enumerate(self._bands):
            x = self._x_of(band.freq_hz)
            y = self._y_of(band.gain_db)
            selected = index == self._selected
            radius = NODE_RADIUS_SELECTED if selected else NODE_RADIUS
            painter.setPen(QPen(self._color, 1.4))
            painter.setBrush(self._color if selected else QColor("#0D0D0D"))
            painter.drawEllipse(QPointF(x, y), radius, radius)
            if selected:
                painter.setBrush(QColor("#0D0D0D"))
                painter.setPen(QPen(QColor("#0D0D0D"), 1))
                painter.drawEllipse(QPointF(x, y), 1.6, 1.6)

    # ---------- 交互 ----------
    def _node_at(self, pos: QPointF) -> int | None:
        best: tuple[float, int] | None = None
        for index, band in enumerate(self._bands):
            dx = pos.x() - self._x_of(band.freq_hz)
            dy = pos.y() - self._y_of(band.gain_db)
            distance = math.hypot(dx, dy)
            if distance <= HIT_RADIUS and (best is None or distance < best[0]):
                best = (distance, index)
        return None if best is None else best[1]

    def _emit_band(self, index: int, freq: float | None = None,
                   gain: float | None = None, q: float | None = None) -> None:
        band = self._bands[index]
        new = BandParams(
            kind=band.kind,
            freq_hz=clamp_freq(index, band.freq_hz if freq is None else freq),
            gain_db=clamp_gain(band.gain_db if gain is None else gain),
            q=clamp_q(band.kind, band.q if q is None else q),
        )
        self._bands[index] = new
        self.update()
        self.bandEdited.emit(index, new.freq_hz, new.gain_db, new.q)

    def mousePressEvent(self, event) -> None:       # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        index = self._node_at(event.position())
        if index is None:
            self.set_selected(-1)
            event.accept()
            return
        self.set_selected(index)
        self._drag = index
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        event.accept()

    def mouseMoveEvent(self, event) -> None:        # noqa: N802
        if self._drag is None:
            hover = self._node_at(event.position())
            if hover != self._hover:
                self._hover = hover
                self.setCursor(Qt.CursorShape.OpenHandCursor if hover is not None
                               else Qt.CursorShape.ArrowCursor)
            return
        index = self._drag
        band = self._bands[index]
        freq, gain = band.freq_hz, band.gain_db
        modifiers = event.modifiers()
        # Shift = 只改增益；Ctrl = 只改频率
        if not modifiers & Qt.KeyboardModifier.ShiftModifier:
            freq = self._freq_at(event.position().x())
        if not modifiers & Qt.KeyboardModifier.ControlModifier:
            gain = self._gain_at(event.position().y())
        self._emit_band(index, freq=freq, gain=gain)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:     # noqa: N802
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor
                           if self._node_at(event.position()) is not None
                           else Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:     # noqa: N802
        index = self._node_at(event.position())
        if index is None:
            super().mouseDoubleClickEvent(event)
            return
        self.set_selected(index)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self._emit_band(index, gain=0.0)
        event.accept()

    def leaveEvent(self, event) -> None:            # noqa: N802
        self._hover = None
        if self._drag is None:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:            # noqa: N802
        index = self._node_at(event.position())
        if index is None:
            event.ignore()
            return
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.set_selected(index)
        self._emit_band(index, q=self._bands[index].q * factor)
        event.accept()

    def keyPressEvent(self, event) -> None:         # noqa: N802
        if self._selected < 0 or not self._bands:
            super().keyPressEvent(event)
            return
        key = event.key()
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if key == Qt.Key.Key_Escape:
            self.set_selected(-1)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            factor = 1.1 if shift else 1.02
            if key == Qt.Key.Key_Left:
                factor = 1 / factor
            self._emit_band(self._selected,
                            freq=self._bands[self._selected].freq_hz * factor)
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step_db = 1.0 if shift else 0.1
            sign = 1.0 if key == Qt.Key.Key_Up else -1.0
            self._emit_band(self._selected,
                            gain=self._bands[self._selected].gain_db + sign * step_db)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def sizeHint(self) -> QSize:                    # noqa: N802
        return QSize(340, 112)

    def minimumSizeHint(self) -> QSize:             # noqa: N802
        return QSize(180, 96)

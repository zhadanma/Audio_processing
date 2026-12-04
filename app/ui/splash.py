"""启动窗：无边框品牌开场，约 1.6 秒后淡出并把主窗口交出来。

视觉参照 Unicorn Studio 线上版：近黑底、1px 发丝边框、衬线大标题、
极细的波形线与进度线。全程原生 QPainter 绘制，不依赖 WebEngine/OpenGL，
任何环境都能显示；点击或按任意键可立即跳过。

用法（app/main.py）::

    splash = SplashScreen()
    splash.show()
    ...
    splash.finish(window)      # 到时间后淡出并显示 window
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QWidget

from app.ui import motion, theme

WIDTH = 480
HEIGHT = 300
HOLD_MS = theme.MOTION_SPLASH_HOLD     # 至少停留多久
FADE_MS = theme.MOTION_SPLASH_FADE     # 淡出时长
FRAME_MS = 16                          # ~60fps


class SplashScreen(QWidget):
    """无边框启动窗。`finish(window)` 之后由它负责显示主窗口。"""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(WIDTH, HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._target: QWidget | None = None
        self._started = time.monotonic()
        self._phase = 0.0
        self._progress = 0.0
        self._closing = False

        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)

    # ---------- 生命周期 ----------
    def showEvent(self, event) -> None:              # noqa: N802
        super().showEvent(event)
        self._started = time.monotonic()
        if motion.animations_enabled():
            self._timer.start()
        else:
            self._progress = 1.0
        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center().x() - WIDTH // 2,
                  geo.center().y() - HEIGHT // 2)

    def _tick(self) -> None:
        elapsed = (time.monotonic() - self._started) * 1000.0
        self._progress = min(1.0, elapsed / HOLD_MS)
        self._phase += 0.055
        self.update()

    def finish(self, window: QWidget) -> None:
        """把主窗口记下来；停留时间到了就淡出，然后显示它。"""
        self._target = window
        if not motion.animations_enabled():
            self.close()
            self._reveal()
            return
        elapsed = (time.monotonic() - self._started) * 1000.0
        delay = max(0, int(HOLD_MS - elapsed))
        QTimer.singleShot(delay, self._fade_out)

    def _fade_out(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._timer.stop()
        # 不用 QPropertyAnimation：这里只需要一个短淡出，定时器更省事也更稳
        self._fade_left = FADE_MS

        def step() -> None:
            self._fade_left -= FRAME_MS
            if self._fade_left <= 0:
                self._fade_timer.stop()
                self.close()
                self._reveal()
                return
            self.setWindowOpacity(max(0.0, self._fade_left / FADE_MS))

        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(FRAME_MS)
        self._fade_timer.timeout.connect(step)
        self._fade_timer.start()

    def _reveal(self) -> None:
        window = self._target
        if window is None:
            return
        window.show()
        play = getattr(window, "play_entrance", None)
        if callable(play):
            play()

    # ---------- 跳过 ----------
    def mousePressEvent(self, event) -> None:        # noqa: N802
        self.skip()

    def keyPressEvent(self, event) -> None:          # noqa: N802
        self.skip()

    def skip(self) -> None:
        """立即结束开场（不等待最短停留）。"""
        if not self._closing:
            self._started = time.monotonic() - HOLD_MS / 1000.0
            self._fade_out()

    # ---------- 绘制 ----------
    def paintEvent(self, event) -> None:             # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(theme.LINE), 1))
        painter.setBrush(QColor("#101010"))
        painter.drawRoundedRect(card, 12, 12)

        self._draw_grid(painter, card)
        self._draw_type(painter, card)
        self._draw_wave(painter, card)
        self._draw_progress(painter, card)

    def _draw_grid(self, painter: QPainter, card: QRectF) -> None:
        """极淡的点阵网格，和主界面空态是同一套语言。"""
        painter.save()
        painter.setClipRect(card)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 9))
        step = 16
        x = int(card.left()) + step // 2
        while x < card.right():
            y = int(card.top()) + step // 2
            while y < card.bottom():
                painter.drawRect(x, y, 1, 1)
                y += step
            x += step
        painter.restore()

    def _draw_type(self, painter: QPainter, card: QRectF) -> None:
        painter.save()
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.setFont(theme.micro_font(9))
        painter.drawText(QPointF(36, 56), "STEM SEPARATION STUDIO")

        painter.setPen(QColor(theme.TEXT))
        painter.setFont(theme.display_font(34))
        painter.drawText(QPointF(34, 108), "音频分轨处理")

        painter.setPen(QColor(theme.TEXT_MUTED))
        font = QFont("Inter")
        font.setFamilies(["Inter", "Microsoft YaHei UI"])
        font.setPixelSize(theme.SIZE_BODY)
        painter.setFont(font)
        painter.drawText(QPointF(36, 136), "把一首歌拆成可以单独调节的六条轨")

        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.setFont(theme.micro_font(9))
        painter.drawText(QPointF(36, 250), "6-STEM  ·  CUDA / CPU")
        painter.restore()

    def _draw_wave(self, painter: QPainter, card: QRectF) -> None:
        """三条缓慢漂移的细正弦线：开场时振幅由 0 渐入。"""
        painter.save()
        painter.setClipRect(card)
        x0, x1 = 36.0, card.right() - 36.0
        width = x1 - x0
        mid = 196.0
        grow = min(1.0, self._progress / 0.35)
        layers = (
            (1.0, 15.0, 1.0, QColor(230, 230, 230, 150)),
            (1.5, 8.0, -1.4, QColor(230, 230, 230, 70)),
            (2.1, 5.0, 0.6, QColor(110, 107, 255, 90)),
        )
        for k, amp, speed, color in layers:
            path = QPainterPath()
            step = 4.0
            x = x0
            first = True
            while x <= x1:
                t = (x - x0) / width
                envelope = math.sin(math.pi * t) ** 0.6      # 两端收拢
                y = mid + math.sin(x * 0.028 * k + self._phase * speed) \
                    * amp * envelope * grow
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
                x += step
            pen = QPen(color, 1.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPath(path)
        painter.restore()

    def _draw_progress(self, painter: QPainter, card: QRectF) -> None:
        painter.save()
        painter.setClipRect(card)
        track = QRectF(36, card.bottom() - 30, card.width() - 72, 1)
        painter.fillRect(track, QColor(theme.LINE))
        done = QRectF(track.left(), track.top(),
                      track.width() * self._progress, track.height())
        painter.fillRect(done, QColor(theme.TEXT))
        painter.restore()

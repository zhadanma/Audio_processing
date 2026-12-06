"""启动窗：Remee Music 品牌开场，约 1.5 秒后淡出并把主窗口交出来。

视觉：近黑卡片 + 1px 发丝边 + 圆角方块标记（R + 三条电平）+ 衬线字标，
底部两条极细漂移波线与一条进度线。全程原生 QPainter 绘制，不依赖
WebEngine/OpenGL；标记里的三条电平会从下往上依次"点亮"，是这里唯一的
品牌动效。点击或按任意键可立即跳过。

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

from app import __version__
from app.ui import brand, motion, theme

WIDTH = 520
HEIGHT = 320
HOLD_MS = theme.MOTION_SPLASH_HOLD     # 至少停留多久
FADE_MS = theme.MOTION_SPLASH_FADE     # 淡出时长
FRAME_MS = 16                          # ~60fps

MARK_SIZE = 92.0                       # 标记边长（px）
MARK_LEFT = 36.0
MARK_TOP = 74.0
TEXT_LEFT = 152.0

BAR_START_MS = 300.0                   # 电平条开始点亮的时间
BAR_STAGGER_MS = 110.0                 # 相邻两条的间隔
BAR_GROW_MS = 420.0                    # 单条长满的时长


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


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
        self.setWindowTitle("Remee Music")
        self.setWindowIcon(brand.app_icon())

        self._target: QWidget | None = None
        self._started = time.monotonic()
        self._phase = 0.0
        self._progress = 0.0
        self._closing = False
        self._fade_left = 0
        self._fade_timer: QTimer | None = None

        dpr = self.devicePixelRatioF()
        self._mark = brand.mark_pixmap(int(MARK_SIZE), bars=False, dpr=dpr)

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

        elapsed = (time.monotonic() - self._started) * 1000.0
        self._draw_grid(painter, card)
        self._draw_brand(painter, card, elapsed)
        self._draw_wave(painter, card)
        self._draw_footer(painter, card)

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

    def _draw_brand(self, painter: QPainter, card: QRectF, elapsed: float) -> None:
        mark_rect = QRectF(MARK_LEFT, MARK_TOP, MARK_SIZE, MARK_SIZE)

        # 标记与字标：短促淡入，先出标记再出名字
        mark_alpha = _ease_out(elapsed / 200.0)
        painter.save()
        painter.setOpacity(mark_alpha)
        painter.drawPixmap(mark_rect.topLeft(), self._mark)
        painter.restore()

        # 三条电平依次"点亮"（品牌动效）
        scales = []
        for index in range(3):
            start = BAR_START_MS + index * BAR_STAGGER_MS
            scales.append(_ease_out((elapsed - start) / BAR_GROW_MS))
        if any(scale > 0 for scale in scales):
            painter.save()
            painter.setOpacity(mark_alpha)
            brand.draw_bars(painter, mark_rect, scales)
            painter.restore()

        text_alpha = _ease_out((elapsed - 140.0) / 480.0)
        if text_alpha <= 0.01:
            return
        painter.save()
        painter.setOpacity(text_alpha)

        painter.setPen(QColor(theme.TEXT))
        painter.setFont(theme.display_font(34))
        painter.drawText(QPointF(TEXT_LEFT, 124), "Remee Music")

        painter.setPen(QColor(theme.TEXT_MUTED))
        painter.setFont(theme.micro_font(9))
        painter.drawText(QPointF(TEXT_LEFT + 1, 148), "STEM SEPARATION STUDIO")

        painter.setPen(QColor(theme.TEXT_MUTED))
        font = QFont("Inter")
        font.setFamilies(["Inter", "Microsoft YaHei UI"])
        font.setPixelSize(theme.SIZE_BODY)
        painter.setFont(font)
        painter.drawText(QPointF(TEXT_LEFT + 1, 178),
                         "把一首歌拆成可以单独调节的分轨")

        painter.restore()

    def _draw_wave(self, painter: QPainter, card: QRectF) -> None:
        """两条缓慢漂移的细正弦线：开场时振幅由 0 渐入。"""
        painter.save()
        painter.setClipRect(card)
        x0, x1 = 36.0, card.right() - 36.0
        width = x1 - x0
        mid = 236.0
        grow = min(1.0, self._progress / 0.35)
        layers = (
            (1.0, 13.0, 1.0, QColor(230, 230, 230, 150)),
            (1.7, 7.0, -1.3, QColor(110, 107, 255, 96)),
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

    def _draw_footer(self, painter: QPainter, card: QRectF) -> None:
        painter.save()
        painter.setClipRect(card)

        painter.setFont(theme.micro_font(9))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(36, 266), "6-STEM  ·  CUDA / CPU")

        version = f"v{__version__}"
        width = painter.fontMetrics().horizontalAdvance(version)
        painter.drawText(QPointF(card.right() - 36 - width, 266), version)

        skip = "点击跳过"
        font = QFont("Inter")
        font.setFamilies(["Inter", "Microsoft YaHei UI"])
        font.setPixelSize(theme.SIZE_TINY)
        painter.setFont(font)
        skip_font_width = painter.fontMetrics().horizontalAdvance(skip)
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(card.right() - 36 - skip_font_width, 290), skip)

        track = QRectF(36, card.bottom() - 22, card.width() - 72, 1)
        painter.fillRect(track, QColor(theme.LINE))
        done = QRectF(track.left(), track.top(),
                      track.width() * self._progress, track.height())
        painter.fillRect(done, QColor(theme.TEXT))
        painter.restore()

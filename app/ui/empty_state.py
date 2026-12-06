"""空状态背景：点阵网格 + 缓慢漂移的极细波形线（原生 QPainter 动画）。

替换了原先基于 QtWebEngine + three.js 的实现：没有子进程、没有 WebGL 依赖，
启动即用，且在受限环境里也不会降级。只在"没有音轨"时运行（30fps），
有音轨后立即停表，零常驻开销。
"""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.ui import motion, theme

FRAME_MS = 33           # 30fps 足够；这是装饰性动画，不该抢 CPU


class WaveBackdrop(QWidget):
    """点阵 + 漂移波线背景。`set_running(False)` 时停表并隐藏。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def set_running(self, running: bool) -> None:
        self.setVisible(bool(running))
        if not running:
            if self._timer.isActive():
                self._timer.stop()
            return
        if motion.animations_enabled():
            if not self._timer.isActive():
                self._timer.start()
        else:
            # 动效关掉（或运行中改设置）：停表，只留静态一帧
            if self._timer.isActive():
                self._timer.stop()
            self.update()

    def _tick(self) -> None:
        self._phase += 0.012
        self.update()

    def paintEvent(self, event) -> None:             # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())

        # 点阵网格
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 10))
        step = 16
        x = step // 2
        while x < rect.width():
            y = step // 2
            while y < rect.height():
                painter.drawRect(x, y, 1, 1)
                y += step
            x += step

        # 两条漂移的极细波线（压在下三分之一，避开标题文字）
        mid = rect.height() * 0.68
        width = max(1.0, rect.width())
        for k, amp, speed, color in (
            (1.0, 12.0, 1.0, QColor(230, 230, 230, 22)),
            (1.7, 7.0, -1.3, QColor(110, 107, 255, 34)),
        ):
            path = QPainterPath()
            x = 0.0
            first = True
            while x <= rect.width():
                t = x / width
                envelope = math.sin(math.pi * t) ** 0.8
                y = mid + math.sin(x * 0.012 * k + self._phase * speed) \
                    * amp * envelope
                if first:
                    path.moveTo(x, y)
                    first = False
                else:
                    path.lineTo(x, y)
                x += 6.0
            pen = QPen(color, 1.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPath(path)


class EmptyOverlay(QWidget):
    """波形区空状态：动画背景 + 居中衬线标题（不拦截鼠标）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.backdrop = WaveBackdrop(self)

        self._labels = QWidget(self)
        self._labels.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                                  True)
        box = QVBoxLayout(self._labels)
        box.setContentsMargins(28, 28, 28, 28)
        box.setSpacing(10)
        box.addStretch(1)

        title = QLabel("尚未加载音轨")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(theme.display_font(theme.SIZE_DISPLAY))
        box.addWidget(title)

        hint = QLabel("导入歌曲并分离后，这里显示各轨波形")
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(hint)

        foot = QLabel("Ctrl+O 导入  ·  Ctrl+R 分离")
        foot.setObjectName("emptyFoot")
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setFont(theme.micro_font(theme.SIZE_TINY))
        box.addWidget(foot)
        box.addStretch(1)

        self._labels.raise_()

    def resizeEvent(self, event) -> None:            # noqa: N802
        super().resizeEvent(event)
        inner = self.rect().adjusted(16, 16, -16, -16)
        self.backdrop.setGeometry(inner)
        self._labels.setGeometry(inner)

    def set_running(self, running: bool) -> None:
        self.backdrop.set_running(running)

    def shutdown(self) -> None:
        self.backdrop.set_running(False)


__all__ = ["WaveBackdrop", "EmptyOverlay"]

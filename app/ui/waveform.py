"""多轨波形视图：每轨一行包络 + 播放头 + 点击定位 + Ctrl+滚轮缩放。

性能要点：波形本身**一次性栅格化成位图**（`ImageItem`），播放头移动只是重画一张
已缓存的图。早期用 `FillBetweenItem` 时，每次播放头移动都要重建上万个点的多边形，
整首歌长度下每帧要 250 ms 以上，直接把 UI 线程 CPU 占满、连累音频线程掉块。
位图只在「轨道变化 / 缩放 / 改变尺寸」时重建。
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF, QThread, QTimer, Qt, Signal
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QGraphicsPixmapItem

from app.core.peaks import PeakEnvelope, compute_peaks_cached

log = logging.getLogger("app.waveform")

LANE_HEIGHT = 1.0          # 每轨占用的纵向单位
LANE_GAP = 0.22
STEM_COLORS = {
    "vocals": "#f2a1c0",
    "drums": "#f0c674",
    "bass": "#8fd3c7",
    "guitar": "#a3b8f0",
    "piano": "#c9a3f0",
    "other": "#9aa0a6",
    "kick": "#d9c27a",
    "snare": "#e0a86b",
    "toms": "#c9a86b",
    "cymbals": "#b9b06b",
}
REBUILD_DELAY_MS = 40      # 缩放/拖动时合并重建


def color_for(key: str) -> str:
    stem = key.split(":", 1)[-1]
    return STEM_COLORS.get(stem, "#8fb0d3")


class TimeAxis(pg.AxisItem):
    """横轴按 mm:ss 显示。"""

    def tickStrings(self, values, scale, spacing):      # noqa: N802
        out = []
        for v in values:
            if v < 0:
                out.append("")
                continue
            m, s = divmod(int(round(v)), 60)
            out.append(f"{m}:{s:02d}" if spacing >= 1 else f"{int(v)}")
        return out


class PeakLoader(QThread):
    """后台计算各轨包络（结果缓存到项目 cache/）。"""

    loaded = Signal(object)          # list[(key, label, PeakEnvelope)]
    failed = Signal(str)

    def __init__(self, entries: list[tuple[str, str, Path]], parent=None,
                 cache_dir: Path | None = None) -> None:
        super().__init__(parent)
        self.entries = [(key, label, Path(path)) for key, label, path in entries]
        self.cache_dir = Path(cache_dir) if cache_dir else None

    def run(self) -> None:            # noqa: D102
        try:
            out = []
            for key, label, path in self.entries:
                if path.exists():
                    out.append((key, label,
                                compute_peaks_cached(path, self.cache_dir)))
            self.loaded.emit(out)
        except Exception as exc:      # 文件损坏不该让整个界面炸掉
            log.exception("波形包络计算失败")
            self.failed.emit(str(exc))


class WaveformView(pg.PlotWidget):
    """多轨波形 + 播放头。"""

    seekRequested = Signal(float)     # 秒

    def __init__(self, parent=None) -> None:
        super().__init__(parent, axisItems={"bottom": TimeAxis(orientation="bottom")})
        self.setBackground("#14161a")
        self.showGrid(x=True, y=False, alpha=0.15)
        self.setMouseEnabled(x=True, y=False)
        self.hideButtons()
        self.getPlotItem().setMenuEnabled(False)
        self.getPlotItem().hideAxis("left")          # 纵向是轨位，不是数值
        self.setLabel("bottom", None)

        self._duration = 0.0
        self._follow = True
        self._lanes: list[tuple[str, str]] = []
        self._tracks: list[tuple[str, str, PeakEnvelope]] = []
        self._label_items: list[pg.TextItem] = []
        self._sep_items: list[pg.InfiniteLine] = []

        self._wave_item = QGraphicsPixmapItem()
        self._wave_item.setZValue(-5)
        self.addItem(self._wave_item)
        self._wave_item.setVisible(False)

        self.playhead = pg.InfiniteLine(pos=0.0, angle=90, movable=True,
                                        pen=pg.mkPen("#e5484d", width=2))
        self.playhead.setZValue(20)
        self.addItem(self.playhead)
        self.playhead.sigPositionChanged.connect(self._on_playhead_dragged)

        self._loop_item: pg.LinearRegionItem | None = None

        self.empty_hint = pg.TextItem("导入歌曲并分离后，这里显示 6 轨波形",
                                      color="#7c8592", anchor=(0.5, 0.5))
        self.addItem(self.empty_hint)
        self.empty_hint.setPos(0, 0)

        self._rebuild_timer = QTimer(self)
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.setInterval(REBUILD_DELAY_MS)
        self._rebuild_timer.timeout.connect(self._rebuild_wave)

        self.scene().sigMouseClicked.connect(self._on_scene_clicked)
        self.sigRangeChanged.connect(self._on_range_changed)

    # ---------- 数据 ----------
    def set_tracks(self, tracks: list[tuple[str, str, PeakEnvelope]]) -> None:
        """tracks: [(key, label, envelope)]，按显示顺序。"""
        self._clear_lanes()
        self._tracks = list(tracks)
        self._duration = max((env.duration_s for _k, _l, env in tracks), default=0.0)
        self.empty_hint.setVisible(not tracks)
        if not tracks:
            self._wave_item.setVisible(False)
            self.setXRange(0, 1, padding=0)
            return

        for index, (key, label, _env) in enumerate(tracks):
            offset = -index * (LANE_HEIGHT + LANE_GAP)
            text = pg.TextItem(f"{label}", color="#dfe6ee", anchor=(0, 0),
                               fill=pg.mkBrush(QColor(20, 22, 26, 210)))
            text.setZValue(10)
            self.addItem(text)
            self._label_items.append(text)
            self._lanes.append((key, label))

            if index:
                sep = pg.InfiniteLine(pos=offset + LANE_HEIGHT * 0.5 + LANE_GAP / 2,
                                      angle=0, movable=False,
                                      pen=pg.mkPen("#2a2f37", width=1))
                sep.setZValue(0)
                self.addItem(sep)
                self._sep_items.append(sep)

        n = len(tracks)
        top = LANE_HEIGHT * 0.6
        bottom = -(n - 1) * (LANE_HEIGHT + LANE_GAP) - LANE_HEIGHT * 0.6
        self.setYRange(bottom, top, padding=0)
        self.setXRange(0, max(self._duration, 0.1), padding=0)
        self._wave_item.setVisible(True)
        self.playhead.setPos(0.0)
        self._rebuild_wave()
        self._reposition_labels()

    def _clear_lanes(self) -> None:
        for item in (*self._label_items, *self._sep_items):
            self.removeItem(item)
        self._label_items.clear()
        self._sep_items.clear()
        self._lanes.clear()
        self._tracks.clear()

    # ---------- 波形栅格化 ----------
    def _on_range_changed(self, *_args) -> None:
        timer = getattr(self, "_rebuild_timer", None)
        if timer is not None and getattr(self, "_tracks", None):
            timer.start()

    def resizeEvent(self, event) -> None:        # noqa: N802
        super().resizeEvent(event)
        timer = getattr(self, "_rebuild_timer", None)
        if timer is not None and getattr(self, "_tracks", None):
            timer.start()

    def _rebuild_wave(self) -> None:
        """把当前视野内的波形画成一张位图；只在缩放/改尺寸/换轨时调用。"""
        if not self._tracks:
            return
        try:
            (x0, x1), (y0, y1) = self.viewRange()
        except (RuntimeError, AttributeError):
            return                              # 窗口已销毁，定时器还在排队
        span = max(1e-6, x1 - x0)
        yspan = max(1e-6, y1 - y0)
        width = max(1, int(self.getPlotItem().vb.width()))
        height = max(1, int(self.getPlotItem().vb.height()))

        image = QImage(width, height, QImage.Format.Format_RGBA8888)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        for index, (key, _label, env) in enumerate(self._tracks):
            offset = -index * (LANE_HEIGHT + LANE_GAP)
            center = (y1 - offset) / yspan * height        # 行 0 = 图顶 = 数据 y1
            amp = (LANE_HEIGHT * 0.42) / yspan * height
            base = QColor(color_for(key))
            fill = QColor(base)
            fill.setAlpha(110)
            pen = QPen(base.lighter(120), 1)

            bps = env.sample_rate / max(1, env.bucket_frames)
            buckets = len(env.maxs)
            polygon = QPolygonF()
            tops: list[QPointF] = []
            bottoms: list[QPointF] = []
            for px in range(width):
                t0 = x0 + span * px / width
                t1 = x0 + span * (px + 1) / width
                i0 = int(t0 * bps)
                i1 = int(t1 * bps) + 1
                if i1 <= 0 or i0 >= buckets:
                    continue
                i0 = max(0, i0)
                i1 = min(buckets, i1)
                if i1 <= i0:
                    continue
                mx = float(env.maxs[i0:i1].max())
                mn = float(env.mins[i0:i1].min())
                x = px + 0.5
                tops.append(QPointF(x, center - mx * amp))
                bottoms.append(QPointF(x, center - mn * amp))

            if len(tops) < 2:
                continue
            for point in tops:
                polygon.append(point)
            for point in reversed(bottoms):
                polygon.append(point)

            painter.setPen(pen)
            painter.setBrush(fill)
            painter.drawPolygon(polygon)

        painter.end()

        # 位图像素 → 数据坐标：x0..x1 水平铺满，行 0 对应数据 y1，因此 y 方向取负缩放
        self._wave_item.setPixmap(QPixmap.fromImage(image))
        self._wave_item.setTransform(QTransform(
            span / width, 0.0, 0.0, -yspan / height, x0, y1))
        self._wave_item.setVisible(True)

    # ---------- 播放头 ----------
    @property
    def duration_s(self) -> float:
        return self._duration

    def set_position(self, seconds: float, *, follow: bool | None = None) -> None:
        seconds = max(0.0, min(float(seconds), self._duration or 0.0))
        self.playhead.blockSignals(True)
        self.playhead.setPos(seconds)
        self.playhead.blockSignals(False)
        if follow if follow is not None else self._follow:
            self._ensure_visible(seconds)

    def set_follow(self, follow: bool) -> None:
        self._follow = bool(follow)

    # ---------- 循环区间（FR-306） ----------
    def set_loop(self, start_s: float, end_s: float) -> None:
        """在波形上标出 A/B 循环区间；参数非法时清除标记。"""
        if end_s - start_s < 0.05:
            self.clear_loop()
            return
        if self._loop_item is None:
            self._loop_item = pg.LinearRegionItem(
                values=(start_s, end_s), movable=False,
                brush=pg.mkBrush(88, 166, 255, 35),
                pen=pg.mkPen(88, 166, 255, 120))
            self._loop_item.setZValue(-1)
            self.addItem(self._loop_item)
        else:
            self._loop_item.setRegion((start_s, end_s))

    def clear_loop(self) -> None:
        if self._loop_item is not None:
            self.removeItem(self._loop_item)
            self._loop_item = None

    def _ensure_visible(self, seconds: float) -> None:
        (x0, x1), _ = self.viewRange()
        width = x1 - x0
        if width <= 0:
            return
        if seconds < x0 or seconds > x0 + width * 0.82:
            self.setXRange(max(0.0, seconds - width * 0.2),
                           max(width, seconds - width * 0.2 + width), padding=0)

    def _on_playhead_dragged(self) -> None:
        self.seekRequested.emit(float(self.playhead.value()))

    def _on_scene_clicked(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.sceneBoundingRect().contains(event.scenePos()) is False:
            return
        point = self.getPlotItem().vb.mapSceneToView(event.scenePos())
        if point.x() < 0:
            return
        self.seekRequested.emit(float(point.x()))

    # ---------- 缩放 ----------
    def wheelEvent(self, event) -> None:               # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            (x0, x1), _ = self.viewRange()
            width = max(1e-3, x1 - x0)
            point = self.getPlotItem().vb.mapSceneToView(event.position())
            anchor = min(max(point.x(), x0), x1)
            factor = 0.8 if event.angleDelta().y() > 0 else 1.25
            new_width = min(max(width * factor, 0.05), max(self._duration, 0.1) * 1.2)
            ratio = (anchor - x0) / width if width else 0.5
            self.setXRange(anchor - new_width * ratio, anchor + new_width * (1 - ratio),
                           padding=0)
            event.accept()
            return
        super().wheelEvent(event)

    def zoom_to_fit(self) -> None:
        self.setXRange(0, max(self._duration, 0.1), padding=0)

    def _reposition_labels(self) -> None:
        (x0, _x1), _ = self.viewRange()
        for index, text in enumerate(self._label_items):
            # 放在本轨波形上方，避开波峰
            text.setPos(x0 + 0.004 * max(self._duration, 1.0),
                        -index * (LANE_HEIGHT + LANE_GAP) + LANE_HEIGHT * 0.44)

    def closeEvent(self, event) -> None:        # noqa: N802
        self._rebuild_timer.stop()
        super().closeEvent(event)
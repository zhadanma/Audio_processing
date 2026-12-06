"""波形视图：位图缓存与重绘开销（整首歌长度下的回归保护）。"""
from __future__ import annotations

import time

import numpy as np
import pytest

from app.core.peaks import PeakEnvelope
from app.ui.waveform import LANE_GAP, LANE_HEIGHT, WaveformView

BPS = 120


def synth(duration_s: float, count: int = 6) -> list[tuple[str, str, PeakEnvelope]]:
    rng = np.random.default_rng(0)
    n = int(duration_s * BPS)
    tracks = []
    for index in range(count):
        tracks.append((
            f"node:{index}", f"轨{index}",
            PeakEnvelope(-rng.random(n).astype(np.float32) * 0.8,
                         rng.random(n).astype(np.float32) * 0.8,
                         44100 // BPS, int(duration_s * 44100), 44100),
        ))
    return tracks


def test_tracks_render_as_cached_pixmap(qapp):
    view = WaveformView()
    view.resize(900, 500)
    view.set_tracks(synth(340))
    assert len(view._lanes) == 6
    assert view._wave_item.isVisible()
    assert view._wave_item.pixmap().width() > 0
    view.close()


def test_playhead_update_is_cheap_at_song_length(qapp):
    """回归：早期用 FillBetweenItem 时每次更新要 250 ms+，UI 线程被占满导致音频卡顿。"""
    view = WaveformView()
    view.resize(1000, 600)
    tracks = synth(340)
    view.set_tracks(tracks)
    view.show()
    app = qapp
    for _ in range(3):
        app.processEvents()

    updates = 20
    cpu0, wall0 = time.process_time(), time.perf_counter()
    for i in range(updates):
        view.set_position(340 * i / updates)
        app.processEvents()
        time.sleep(0.01)
    cpu = (time.process_time() - cpu0) / updates * 1000
    wall = time.perf_counter() - wall0
    view.close()

    # 当前约 2~5 ms/次；给足余量，只为拦住"回到几百毫秒"的退化
    assert cpu < 60.0, f"单次重绘 {cpu:.1f} ms 过慢（wall {wall:.2f}s）"


def test_loop_region_can_be_set_and_cleared(qapp):
    view = WaveformView()
    view.set_tracks(synth(30, count=2))
    view.set_loop(5.0, 10.0)
    assert view._loop_item is not None
    view.clear_loop()
    assert view._loop_item is None


def test_empty_tracks_hide_waveform(qapp):
    view = WaveformView()
    view.set_tracks([])
    assert view._wave_item.isVisible() is False


def test_time_axis_has_single_tick_level(qapp):
    """回归：pyqtgraph 默认返回 3 层刻度，短音频会出现 "0, 0:01, 1, 0:02" 这种重复标注。"""
    from app.ui.waveform import TimeAxis

    axis = TimeAxis(orientation="bottom")
    long_levels = axis.tickValues(0, 340, 1000)
    assert len(long_levels) == 1
    spacing, values = long_levels[0]
    assert spacing == 60
    assert axis.tickStrings(values, 1.0, spacing)[:3] == ["0:00", "1:00", "2:00"]

    short_levels = axis.tickValues(0, 5, 1000)
    assert len(short_levels) == 1
    spacing, values = short_levels[0]
    assert spacing == 1
    assert axis.tickStrings(values, 1.0, spacing)[:3] == ["0:00", "0:01", "0:02"]

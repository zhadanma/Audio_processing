"""预渲染/回调协作：underflow、定位、循环、结尾。"""
from __future__ import annotations

import time

import numpy as np
import pytest
import sounddevice as sd

from app.core.audio_engine import BLOCK_FRAMES, AudioEngine
from app.core.mixer import MixTrack, Mixer
from app.core.stems import ArrayStem
from app.ui.main_window import TransportBar

SR = 8000


def make_engine(total_s: float = 2.0) -> AudioEngine:
    engine = AudioEngine()
    engine.sample_rate = SR
    frames = int(SR * total_s)
    data = np.full((frames, 2), 0.1, np.float32)
    engine.mixer = Mixer([MixTrack(ArrayStem(data, SR), key="a")], frames, SR)
    return engine


def pull(engine: AudioEngine, frames: int = 256) -> np.ndarray:
    out = np.zeros((frames, 2), np.float32)
    engine._callback(out, frames, None, None)
    return out


def wait_for_buffer(engine: AudioEngine, timeout: float = 2.0) -> None:
    """等渲染线程填上第一块，避免测试里自己制造 underflow。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if engine._renderer is not None and engine._renderer.queue.qsize() > 0:
            return
        time.sleep(0.005)


def test_render_ahead_feeds_callback_without_underrun():
    engine = make_engine()
    engine._start_renderer(0)
    wait_for_buffer(engine)
    for _ in range(20):
        out = pull(engine)
        assert np.abs(out).max() == pytest.approx(0.1, abs=1e-3)
        wait_for_buffer(engine)
    assert engine.underruns == 0
    assert engine.position_s == pytest.approx(20 * 256 / SR, abs=1e-3)
    engine._stop_renderer()


def test_callback_fills_silence_when_buffer_empty_and_counts_underrun():
    engine = make_engine()
    # 不启动渲染线程：模拟磁盘卡住
    from app.core.audio_engine import _RenderAhead
    engine._renderer = _RenderAhead(engine, engine.mixer, BLOCK_FRAMES, 2)
    out = pull(engine, 64)
    assert np.allclose(out, 0.0)
    assert engine.underruns == 1
    assert engine.position_s == 0.0
    engine._renderer = None


def test_stops_at_end_of_track():
    engine = make_engine(total_s=0.5)
    engine._start_renderer(0)
    frames = int(SR * 0.5)
    pulled = 0
    with pytest.raises(sd.CallbackStop):
        for _ in range(200):
            pull(engine, 256)
            pulled += 256
            wait_for_buffer(engine, timeout=0.5)
    assert engine._end_reached is True
    assert pulled >= frames
    engine._stop_renderer()


def test_seek_repositions_playhead():
    engine = make_engine()
    engine._start_renderer(0)
    wait_for_buffer(engine)
    pull(engine)
    engine.seek(1.0)
    assert engine.position_s == pytest.approx(1.0, abs=1e-3)
    wait_for_buffer(engine)
    pull(engine)
    assert engine.position_s == pytest.approx(1.0 + 256 / SR, abs=1e-3)
    engine._stop_renderer()


def test_loop_keeps_mixer_position_inside_region():
    engine = make_engine()
    engine.set_loop(0.5, 0.6)
    engine.set_loop_enabled(True)
    engine._start_renderer(int(0.55 * SR))
    samples = []
    for _ in range(40):
        wait_for_buffer(engine, timeout=1.0)
        pull(engine, 128)
        samples.append(engine.mixer.position_s)
        time.sleep(0.002)
    engine._stop_renderer()
    assert max(samples) <= 0.6 + 0.05
    assert min(samples) >= 0.45


def test_too_short_region_is_rejected():
    engine = make_engine()
    engine.set_loop(1.0, 1.01)
    assert engine.loop_start_s == 0.0 and engine.loop_end_s == 0.0
    engine.set_loop_enabled(True)
    assert engine.loop_enabled is False


def test_loop_end_clamped_to_duration():
    engine = make_engine(total_s=2.0)
    engine.set_loop(1.0, 99.0)
    assert engine.loop_end_s == 2.0


def test_clear_loop_resets_state():
    engine = make_engine()
    engine.set_loop(0.2, 0.8)
    engine.set_loop_enabled(True)
    engine.clear_loop()
    assert engine.loop_enabled is False
    assert (engine.loop_start_s, engine.loop_end_s) == (0.0, 0.0)


def test_transport_bar_enables_loop_only_with_valid_points(qapp):
    bar = TransportBar()
    assert not bar.loop_btn.isEnabled()

    bar.set_loop_points(1.0, 3.0)
    assert bar.loop_btn.isEnabled()
    assert "A 00:01" in bar.loop_label.text() and "B 00:03" in bar.loop_label.text()

    bar.loop_btn.setChecked(True)
    assert bar.loop_enabled is True

    bar.set_loop_points(3.0, 1.0)       # B 在 A 之前
    assert not bar.loop_btn.isEnabled()
    assert bar.loop_enabled is False    # 同时被强制取消

def test_renderer_survives_full_queue():
    """回归：队列满在稳态是正常的，渲染线程不能因为"塞不进去"就退出。

    旧实现用 200 ms 超时判断失败，UI 重绘抢 GIL 时渲染线程会永久退出，
    听感是整首歌反复断音（position 卡住、underruns 单调增长）。
    """
    engine = make_engine(total_s=5.0)
    engine._start_renderer(0)
    wait_for_buffer(engine)
    time.sleep(0.5)                      # 故意不消费，队列必然塞满
    renderer = engine._renderer
    assert renderer is not None
    assert renderer.is_alive() is True
    assert renderer.queue.full() is True

    # 消费几块后仍能继续供数据
    for _ in range(5):
        out = pull(engine)
        assert np.abs(out).max() == pytest.approx(0.1, abs=1e-3)
        wait_for_buffer(engine, timeout=1.0)
    assert renderer.is_alive() is True
    assert engine.underruns == 0
    engine._stop_renderer()

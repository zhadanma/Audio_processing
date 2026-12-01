"""A/B 循环：引擎回跳与传输条状态。"""
from __future__ import annotations

import numpy as np

from app.core.audio_engine import AudioEngine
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


def render(engine: AudioEngine, frames: int = 256) -> np.ndarray:
    out = np.zeros((frames, 2), np.float32)
    engine._callback(out, frames, None, None)
    return out


def test_loop_jumps_back_to_a_and_keeps_going():
    engine = make_engine()
    engine.set_loop(0.5, 0.6)
    engine.set_loop_enabled(True)
    engine.mixer.seek(int(0.55 * SR))

    for _ in range(12):                 # 12 × 256 帧 ≈ 0.38 s，必然越过 B 点
        render(engine)

    assert engine.mixer.position_s < 0.65
    assert engine._end_reached is False


def test_loop_disabled_at_song_end_still_stops():
    engine = make_engine(total_s=1.0)
    engine.set_loop(0.2, 0.3)
    engine.set_loop_enabled(True)
    engine.mixer.seek(int(0.95 * SR))
    render(engine, 1024)               # 越过 B 点后回到 A
    assert engine.mixer.position_s < 0.35
    engine.set_loop_enabled(False)
    engine.mixer.seek(int(0.99 * SR))
    render(engine, 1024)
    assert engine._end_reached is True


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

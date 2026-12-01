"""混音器：求和、静音/独奏、增益斜坡、定位、主增益。"""
from __future__ import annotations

import numpy as np
import pytest

from app.core.mixer import Mixer, MixTrack
from app.core.stems import ArrayStem


def const(value: float, frames: int = 4410) -> ArrayStem:
    return ArrayStem(np.full((frames, 2), value, dtype=np.float32))


def make_mixer(*tracks: MixTrack, frames: int = 4410, master_db: float = 0.0,
               ramp_s: float = 0.05) -> Mixer:
    return Mixer(list(tracks), frames, 44100, master_db=master_db, ramp_s=ramp_s)


def test_sum_of_two_tracks():
    mixer = make_mixer(MixTrack(const(0.25), key="a"), MixTrack(const(0.5), key="b"))
    out = mixer.render(1024)
    assert out.shape == (1024, 2)
    assert np.allclose(out, 0.75, atol=1e-6)


def test_muted_track_is_silent_but_keeps_time():
    mixer = make_mixer(MixTrack(const(0.25), key="a"),
                       MixTrack(const(0.5), key="b", audible=False))
    assert np.allclose(mixer.render(2048), 0.25, atol=1e-6)
    assert mixer.position == 2048


def test_short_track_is_zero_padded():
    short = ArrayStem(np.full((100, 2), 0.5, dtype=np.float32))
    mixer = make_mixer(MixTrack(short), frames=1000)
    out = mixer.render(1000)
    assert np.allclose(out[:100], 0.5, atol=1e-6)
    assert np.allclose(out[100:], 0.0)


def test_gain_ramp_reaches_target_after_a_few_blocks():
    """约 50 ms 的过渡：44100 下 1024 帧块，3 块应基本到达目标。"""
    mixer = make_mixer(MixTrack(const(1.0, frames=88200)), frames=88200)
    mixer.set_track_gain(0, -60.0, audible=False)      # 变静音
    first = mixer.render(1024)
    assert abs(float(first[0, 0]) - 1.0) < 1e-6         # 起点连续，不跳变
    assert abs(float(first[-1, 0])) < 0.9               # 块内已在衰减
    for _ in range(4):
        mixer.render(1024)
    assert np.abs(mixer.render(1024)).max() < 1e-3      # 4 块后 ≈ -60 dB

    mixer.set_track_gain(0, 0.0, audible=True)          # 恢复
    back = mixer.render(1024)
    assert 0.0 < np.abs(back).max() < 1.0
    for _ in range(4):
        back = mixer.render(1024)
    assert np.allclose(back, 1.0, atol=1e-3)


def test_seek_snaps_gain_instead_of_sweeping():
    mixer = make_mixer(MixTrack(const(1.0, frames=88200)), frames=88200)
    mixer.seek(44100)
    assert mixer.position == 44100
    assert np.allclose(mixer.render(512), 1.0, atol=1e-6)


def test_seek_clamps_to_range():
    mixer = make_mixer(MixTrack(const(1.0)), frames=1000)
    mixer.seek(-5)
    assert mixer.position == 0
    mixer.seek(99999)
    assert mixer.position == 1000 and mixer.at_end


def test_render_past_end_is_silence():
    mixer = make_mixer(MixTrack(const(1.0)), frames=1000)
    mixer.seek(900)
    out = mixer.render(512)
    assert np.allclose(out[:100], 1.0, atol=1e-6)
    assert np.allclose(out[100:], 0.0)
    assert mixer.at_end


def test_master_gain_is_applied_with_ramp():
    mixer = make_mixer(MixTrack(const(0.5)), frames=44100, master_db=-6.0206)
    out = mixer.render(4096)
    assert np.allclose(np.abs(out).max(), 0.25, atol=2e-3)


def test_read_all_matches_total_length():
    mixer = make_mixer(MixTrack(const(0.1)), frames=3000)
    all_data = mixer.read_all()
    assert all_data.shape == (3000, 2)
    assert np.allclose(all_data, 0.1, atol=1e-6)


def test_position_tracks_rendered_frames():
    """粗测：6 轨 × 1024 帧块连续混音，游标与渲染帧数严格一致（无漂移）。"""
    frames = 44100 * 30
    tracks = [MixTrack(const(0.1, frames=frames), key=str(i)) for i in range(6)]
    mixer = make_mixer(*tracks, frames=frames)
    for _ in range(1000):
        mixer.render(1024)
    assert mixer.position == 1024 * 1000
    assert mixer.position_s == pytest.approx(1024 * 1000 / 44100, rel=1e-6)

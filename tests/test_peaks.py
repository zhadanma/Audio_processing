"""波形包络：桶数、min/max 正确性、流式与内存两条路径一致。"""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from app.core.peaks import compute_peaks, compute_peaks_from_array


def test_bucket_count_matches_duration():
    env = compute_peaks_from_array(np.zeros((44100, 2), np.float32), 44100,
                                   buckets_per_second=100)
    assert len(env.mins) == 100
    assert env.bucket_frames == 441
    assert env.duration_s == pytest.approx(1.0, abs=1e-3)


def test_extremes_are_captured_per_bucket():
    data = np.zeros((1000, 2), np.float32)
    data[10:20, 0] = 0.8
    data[500:510, 1] = -0.9
    env = compute_peaks_from_array(data, 1000, buckets_per_second=10)
    assert env.bucket_frames == 100
    assert len(env.mins) == 10
    assert env.maxs[0] == pytest.approx(0.8)
    assert env.mins[5] == pytest.approx(-0.9)
    assert env.maxs[0] >= 0 >= env.mins[0]


def test_both_channels_are_merged():
    data = np.zeros((200, 2), np.float32)
    data[0, 0] = 0.6
    data[1, 1] = -0.7
    env = compute_peaks_from_array(data, 1000, buckets_per_second=10)
    assert env.maxs[0] == pytest.approx(0.6)
    assert env.mins[0] == pytest.approx(-0.7)


def test_times_are_bucket_centers():
    env = compute_peaks_from_array(np.zeros((44100, 2), np.float32), 44100,
                                   buckets_per_second=10)
    assert env.times[0] == pytest.approx(env.bucket_frames / 2 / 44100)
    assert len(env.times) == len(env.mins)


def test_empty_input_is_safe():
    env = compute_peaks_from_array(np.zeros((0, 2), np.float32), 44100)
    assert len(env.mins) == 0 and env.total_frames == 0


def test_streaming_file_matches_array(tmp_path):
    rng = np.random.default_rng(7)
    data = (rng.standard_normal((30000, 2)) * 0.2).astype(np.float32)
    path = tmp_path / "stem.wav"
    sf.write(str(path), data, 44100, subtype="FLOAT")

    from_file = compute_peaks(path, buckets_per_second=100)
    from_array = compute_peaks_from_array(data, 44100, buckets_per_second=100)
    assert from_file.total_frames == from_array.total_frames == 30000
    assert from_file.bucket_frames == from_array.bucket_frames
    assert np.allclose(from_file.mins, from_array.mins[:len(from_file.mins)], atol=1e-6)
    assert np.allclose(from_file.maxs, from_array.maxs[:len(from_file.maxs)], atol=1e-6)

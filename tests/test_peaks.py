"""波形包络：桶数、min/max 正确性、流式与内存两条路径一致。"""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from app.core.peaks import compute_peaks, compute_peaks_cached, compute_peaks_from_array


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

# ---------- 缓存（FR-404） ----------
def make_stem(tmp_path, seconds: float = 1.0, seed: int = 3):
    rng = np.random.default_rng(seed)
    data = (rng.standard_normal((int(44100 * seconds), 2)) * 0.1).astype(np.float32)
    path = tmp_path / "stem.wav"
    sf.write(str(path), data, 44100, subtype="FLOAT")
    return path


def count_calls(monkeypatch):
    from app.core import peaks as peaks_mod
    calls = {"n": 0}
    real = peaks_mod.compute_peaks

    def counted(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(peaks_mod, "compute_peaks", counted)
    return peaks_mod, calls


def test_cache_hit_skips_recompute(tmp_path, monkeypatch):
    path = make_stem(tmp_path)
    cache = tmp_path / "cache"
    peaks_mod, calls = count_calls(monkeypatch)

    first = peaks_mod.compute_peaks_cached(path, cache)
    second = peaks_mod.compute_peaks_cached(path, cache)

    assert calls["n"] == 1
    assert np.allclose(first.mins, second.mins)
    assert np.allclose(first.maxs, second.maxs)
    assert first.total_frames == second.total_frames == second.total_frames
    assert list(cache.glob("*.npz"))


def test_corrupt_cache_falls_back_to_recompute(tmp_path, monkeypatch):
    path = make_stem(tmp_path)
    cache = tmp_path / "cache"
    peaks_mod, calls = count_calls(monkeypatch)

    envelope = peaks_mod.compute_peaks_cached(path, cache)
    cache_file = next(cache.glob("*.npz"))
    cache_file.write_bytes(b"not a npz")

    again = peaks_mod.compute_peaks_cached(path, cache)
    assert calls["n"] == 2
    assert np.allclose(envelope.maxs, again.maxs)


def test_cache_invalidated_when_file_changes(tmp_path, monkeypatch):
    path = make_stem(tmp_path, seconds=1.0)
    cache = tmp_path / "cache"
    peaks_mod, calls = count_calls(monkeypatch)

    peaks_mod.compute_peaks_cached(path, cache)
    # 重写文件：大小与 mtime 都变，缓存键不同
    data = np.full((44100 * 2, 2), 0.2, np.float32)
    sf.write(str(path), data, 44100, subtype="FLOAT")

    envelope = peaks_mod.compute_peaks_cached(path, cache)
    assert calls["n"] == 2
    assert envelope.total_frames == 44100 * 2
    assert len(list(cache.glob("*.npz"))) == 2


def test_without_cache_dir_always_computes(tmp_path, monkeypatch):
    path = make_stem(tmp_path)
    peaks_mod, calls = count_calls(monkeypatch)
    peaks_mod.compute_peaks_cached(path, None)
    peaks_mod.compute_peaks_cached(path, None)
    assert calls["n"] == 2

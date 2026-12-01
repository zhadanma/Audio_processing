"""波形包络：把整首歌降采样成每秒若干个 min/max 桶，供绘图使用。

流式读取，内存只与桶数有关（340 s 歌曲约 4 万个点/轨），
不随歌曲长度线性膨胀（FR-104 长音频的内存保护）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

DEFAULT_BUCKETS_PER_SECOND = 120


@dataclass(frozen=True)
class PeakEnvelope:
    mins: np.ndarray        # 每桶最小值（≤0）
    maxs: np.ndarray        # 每桶最大值（≥0）
    bucket_frames: int
    total_frames: int
    sample_rate: int

    @property
    def duration_s(self) -> float:
        return self.total_frames / float(self.sample_rate or 44100)

    @property
    def times(self) -> np.ndarray:
        """每个桶的中心时间（秒）。"""
        idx = np.arange(len(self.mins), dtype=np.float64) + 0.5
        return idx * self.bucket_frames / float(self.sample_rate or 44100)


def _empty(sample_rate: int) -> PeakEnvelope:
    return PeakEnvelope(np.zeros(0, np.float32), np.zeros(0, np.float32),
                        1, 0, int(sample_rate))


def compute_peaks(path: Path | str,
                  buckets_per_second: int = DEFAULT_BUCKETS_PER_SECOND) -> PeakEnvelope:
    """流式扫描音频文件，返回 min/max 包络。"""
    with sf.SoundFile(str(path)) as f:
        sr = int(f.samplerate)
        total = int(len(f))
        if total <= 0 or sr <= 0:
            return _empty(sr)
        bucket = max(1, int(round(sr / max(1, buckets_per_second))))
        chunk = bucket * 256
        mins: list[float] = []
        maxs: list[float] = []
        while True:
            data = f.read(chunk, dtype="float32", always_2d=True)
            if not len(data):
                break
            n_buckets = len(data) // bucket
            if n_buckets:
                blocks = data[:n_buckets * bucket].reshape(n_buckets, bucket, -1)
                mins.extend(blocks.min(axis=(1, 2)).tolist())
                maxs.extend(blocks.max(axis=(1, 2)).tolist())
            tail = data[n_buckets * bucket:]
            if len(tail):
                mins.append(float(tail.min()))
                maxs.append(float(tail.max()))
            if len(data) < chunk:
                break
    return PeakEnvelope(np.asarray(mins, dtype=np.float32),
                        np.asarray(maxs, dtype=np.float32),
                        bucket, total, sr)


def compute_peaks_from_array(data: np.ndarray, sample_rate: int = 44100,
                             buckets_per_second: int = DEFAULT_BUCKETS_PER_SECOND
                             ) -> PeakEnvelope:
    """内存数组版本（测试与内存素材）。"""
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    total = int(arr.shape[0])
    if total == 0:
        return _empty(sample_rate)
    bucket = max(1, int(round(sample_rate / max(1, buckets_per_second))))
    n_buckets = (total + bucket - 1) // bucket
    pad = n_buckets * bucket - total
    if pad:
        arr = np.vstack([arr, np.zeros((pad, arr.shape[1]), dtype=np.float32)])
    blocks = arr.reshape(n_buckets, bucket, -1)
    return PeakEnvelope(blocks.min(axis=(1, 2)).astype(np.float32),
                        blocks.max(axis=(1, 2)).astype(np.float32),
                        bucket, total, int(sample_rate))

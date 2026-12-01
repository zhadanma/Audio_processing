"""音轨数据源：播放与导出都按块读取，不把整首歌塞进内存。

`FileStem` 流式解码 FLAC/WAV（每块几十毫秒的读盘开销可以忽略），
`ArrayStem` 供单元测试注入内存数据。两者接口相同，混音器不区分来源。
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf


def as_stereo(data: np.ndarray) -> np.ndarray:
    """把 (n,) / (n,1) / (n,2) 统一成 (n,2) float32。"""
    if data.ndim == 1:
        data = data[:, None]
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return np.ascontiguousarray(data, dtype=np.float32)


class StemSource(Protocol):
    """混音需要的音轨接口。"""

    frames: int
    channels: int
    sample_rate: int

    def read(self, start: int, count: int) -> np.ndarray:
        """返回 (count, 2) float32；超出末尾的部分补零。"""

    def close(self) -> None: ...


class FileStem:
    """基于 soundfile 的流式音轨。"""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._f = sf.SoundFile(str(self.path))
        self.frames = int(len(self._f))
        self.channels = int(self._f.channels)
        self.sample_rate = int(self._f.samplerate)
        self._pos = 0
        self._lock = threading.Lock()

    def read(self, start: int, count: int) -> np.ndarray:
        if count <= 0:
            return np.zeros((0, 2), dtype=np.float32)
        out = np.zeros((count, 2), dtype=np.float32)
        if start >= self.frames:
            return out
        with self._lock:
            if self._pos != start:
                self._f.seek(start)
            data = self._f.read(count, dtype="float32", always_2d=True)
            self._pos = start + len(data)
        if len(data):
            out[:len(data)] = as_stereo(data)
        return out

    def close(self) -> None:
        try:
            self._f.close()
        except Exception:      # 已关闭/文件被移走都不该影响退出流程
            pass


class ArrayStem:
    """内存中的音轨，测试与短素材用。"""

    def __init__(self, data: np.ndarray, sample_rate: int = 44100) -> None:
        self._data = as_stereo(np.asarray(data, dtype=np.float32))
        self.frames = int(self._data.shape[0])
        self.channels = 2
        self.sample_rate = int(sample_rate)

    def read(self, start: int, count: int) -> np.ndarray:
        out = np.zeros((count, 2), dtype=np.float32)
        if count <= 0 or start >= self.frames:
            return out
        chunk = self._data[start:start + count]
        out[:len(chunk)] = chunk
        return out

    def close(self) -> None:
        pass


def open_stem(path: Path | str) -> StemSource:
    return FileStem(path)

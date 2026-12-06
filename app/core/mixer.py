"""分块混音器：播放与导出共用的唯一一份混音数学。

要点：
- 严格采样级对齐：所有轨都从同一个 `position` 读取，天然无漂移（FR-301）；
- 增益变化按块线性过渡（默认 ~50 ms），避免爆音（FR-302/305）；
- 完全静音的轨直接跳过读盘，长歌混音不吃满磁盘（也避免无用解码）；
- 每轨可挂一条 5 段 EQ（`EqChain`），在增益之前作用于该轨自己的素材；
  跳到新位置或从静音恢复时清空滤波器状态，避免把旧位置的状态带过来。
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from app.core.eq import EqChain, EqParams
from app.core.mix_params import db_to_linear
from app.core.stems import StemSource


@dataclass
class MixTrack:
    source: StemSource
    key: str = ""
    label: str = ""
    gain_db: float = 0.0
    audible: bool = True
    eq: EqParams | None = None        # None = 这条轨没有 EQ（如导出未处理内容）


class Mixer:
    """把多条音轨按当前增益混成一路立体声。"""

    def __init__(self, tracks: list[MixTrack], total_frames: int, sample_rate: int,
                 master_db: float = 0.0, ramp_s: float = 0.05) -> None:
        self.tracks = tracks
        self.total_frames = max(0, int(total_frames))
        self.sample_rate = int(sample_rate)
        self.ramp_s = max(0.001, float(ramp_s))
        self.position = 0
        self._master_db = float(master_db)
        self._target = np.array([db_to_linear(t.gain_db) if t.audible else 0.0
                                 for t in tracks], dtype=np.float64)
        # 起始直接对齐目标：播放从头开始不应有 50 ms 的淡入
        self._cur = self._target.copy()
        self._master_cur = db_to_linear(self._master_db)
        self._eq: list[EqChain | None] = [
            EqChain(track.eq, self.sample_rate) if track.eq is not None else None
            for track in tracks]
        self._silent = [False] * len(tracks)   # 上一块该轨是否被跳过（静音）

    # ---------- 参数变更（可从 UI 线程调用，回调里只做数值读取） ----------
    def set_track_gain(self, index: int, gain_db: float, audible: bool) -> None:
        self._target[index] = db_to_linear(gain_db) if audible else 0.0

    def set_track_eq(self, index: int, params: EqParams) -> None:
        """替换一条轨的 EQ 参数（平滑生效，不会爆音）。"""
        chain = self._eq[index]
        if chain is None:
            chain = EqChain(EqParams(enabled=False), self.sample_rate)
            self._eq[index] = chain
        chain.set_params(params)

    def eq_chain(self, index: int) -> EqChain | None:
        return self._eq[index]

    def set_master_db(self, master_db: float) -> None:
        self._master_db = float(master_db)

    @property
    def master_db(self) -> float:
        return self._master_db

    # ---------- 定位 ----------
    def seek(self, frame: int) -> None:
        self.position = max(0, min(int(frame), self.total_frames))
        self._cur = self._target.copy()          # 跳转不做过场斜坡
        for chain in self._eq:
            if chain is not None:
                chain.reset()                    # 新位置不该带着旧位置的滤波状态

    @property
    def at_end(self) -> bool:
        return self.position >= self.total_frames

    @property
    def duration_s(self) -> float:
        return self.total_frames / float(self.sample_rate or 44100)

    @property
    def position_s(self) -> float:
        return self.position / float(self.sample_rate or 44100)

    # ---------- 渲染 ----------
    def render(self, frames: int) -> np.ndarray:
        """渲染 `frames` 帧并前进游标；末尾之后返回静音。"""
        frames = max(0, int(frames))
        out = np.zeros((frames, 2), dtype=np.float32)
        if frames == 0:
            return out
        remaining = self.total_frames - self.position
        if remaining <= 0:
            return out
        n = min(frames, remaining)
        pos = self.position

        # 线性斜坡：满量程（0↔1）的变化耗时 ramp_s，小块也保证连续
        max_step = n / (self.ramp_s * self.sample_rate)
        acc = np.zeros((n, 2), dtype=np.float32)
        for i, track in enumerate(self.tracks):
            cur = self._cur[i]
            target = self._target[i]
            delta = target - cur
            if abs(delta) <= max_step:
                end = target
            else:
                end = cur + math.copysign(max_step, delta)
            self._cur[i] = end
            if max(cur, end) <= 1e-6:
                self._silent[i] = True
                continue                      # 完全静音，不读盘
            chain = self._eq[i]
            data = track.source.read(pos, n)
            if chain is not None:
                if self._silent[i]:
                    chain.reset()             # 从静音恢复：丢掉旧位置的滤波状态
                    self._silent[i] = False
                data = chain.process(data)
            if cur == end:
                acc += data * np.float32(cur)
            else:
                ramp = np.linspace(cur, end, n, endpoint=True, dtype=np.float32)
                acc += data * ramp[:, None]

        mcur, mtarget = self._master_cur, db_to_linear(self._master_db)
        mdelta = mtarget - mcur
        if abs(mdelta) <= max_step:
            mend = mtarget
        else:
            mend = mcur + math.copysign(max_step, mdelta)
        self._master_cur = mend
        if mcur != mend:
            acc *= np.linspace(mcur, mend, n, endpoint=True, dtype=np.float32)[:, None]
        elif mcur != 1.0:
            acc *= np.float32(mcur)

        out[:n] = acc
        self.position = pos + n
        return out

    def read_all(self) -> np.ndarray:
        """一次性渲染整首（导出用；按块拼接，内存占用与块大小无关）。"""
        self.seek(0)
        chunks: list[np.ndarray] = []
        for start in range(0, self.total_frames, 65536):
            chunks.append(self.render(min(65536, self.total_frames - start)))
        if not chunks:
            return np.zeros((0, 2), dtype=np.float32)
        return np.concatenate(chunks, axis=0)

    def close(self) -> None:
        for track in self.tracks:
            track.source.close()

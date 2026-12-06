"""5 段参量 EQ：RBJ Audio EQ Cookbook 双二阶级联 + 参数平滑。

设计（docs/09-stem-eq-plan.md）：
- 固定形态「低架 + 3 个峰值 + 高架」：架式段负责整体抬落，峰值段负责局部塑形；
  每段的频率 / 增益 / Q（架式段是斜率 S）都可调，即"全参量"。
- 系数**按渲染采样率现场设计**：播放可能是 48 kHz、导出是项目 44.1 kHz，
  各自按自己的 fs 设计，听感一致。
- 播放与导出共用同一个 `EqChain`：`sosfilt` 带状态跨块处理，与整段处理
  **逐样本一致**，"试听 = 导出"这条不变量继续成立。
- 全段 0 dB 或旁通时整链跳过，零成本。

线程模型：UI 线程只调 `set_params()`（原子替换一个不可变对象）；渲染线程在
`process()` 里取用、重算系数并独占 `zi` 滤波器状态，两边不共享可变 numpy 状态。

滤波依赖 `scipy.signal`（见 `app/main.py` 的启动期预热线程）：导入耗时约 0.9 s，
放在后台线程里做，避开启动首帧。
"""
from __future__ import annotations

import math
import sys
import threading
from dataclasses import dataclass, replace

import numpy as np

# ---------------------------------------------------------------- 参数范围 ----

BAND_TYPES = ("lowshelf", "peak", "highshelf")

# 每段的固定形态：低架 / 峰值 / 峰值 / 峰值 / 高架
BAND_KINDS: tuple[str, ...] = ("lowshelf", "peak", "peak", "peak", "highshelf")

# 每段的频率范围（Hz）：既防止把低架拖到 10 kHz，也保证曲线上的节点不会叠成一团
BAND_RANGES: tuple[tuple[float, float], ...] = (
    (20.0, 500.0),
    (20.0, 2000.0),
    (80.0, 8000.0),
    (300.0, 16000.0),
    (2000.0, 20000.0),
)

BAND_LABELS: tuple[str, ...] = ("低架", "峰值", "峰值", "峰值", "高架")

GAIN_MIN_DB, GAIN_MAX_DB = -15.0, 15.0
Q_MIN, Q_MAX = 0.3, 8.0              # 峰值段的 Q
SLOPE_MIN, SLOPE_MAX = 0.5, 1.5      # 架式段的斜率 S

MIN_GAIN_DB = 0.01                   # 低于此增益视为直通（避免白算一遍滤波）
SMOOTH_S = 0.05                      # 参数平滑时间常数，与增益斜坡同量级
CENTER_FREQ_HZ = 1000.0


@dataclass(frozen=True)
class BandParams:
    """一段 EQ 的参数。架式段的 `q` 解释为斜率 S。"""

    kind: str = "peak"
    freq_hz: float = CENTER_FREQ_HZ
    gain_db: float = 0.0
    q: float = 0.9


DEFAULT_BANDS: tuple[BandParams, ...] = (
    BandParams("lowshelf", 80.0, 0.0, 0.8),      # 0.8 = 斜率 S
    BandParams("peak", 250.0, 0.0, 0.9),
    BandParams("peak", 1000.0, 0.0, 0.9),
    BandParams("peak", 4000.0, 0.0, 0.9),
    BandParams("highshelf", 12000.0, 0.0, 0.8),
)


@dataclass(frozen=True)
class EqParams:
    """一条轨的完整 EQ 状态（不可变，便于跨线程原子替换）。"""

    enabled: bool = True
    bands: tuple[BandParams, ...] = DEFAULT_BANDS

    @property
    def is_flat(self) -> bool:
        """所有段都在 0 dB 附近。"""
        return all(abs(b.gain_db) < MIN_GAIN_DB for b in self.bands)

    @property
    def active(self) -> bool:
        """真的会改变声音（启用且不是平直）。"""
        return self.enabled and not self.is_flat


def _signal_module():
    import scipy.signal as signal
    return signal


def _ensure_loaded() -> bool:
    """提前导入 `scipy.signal`（已导入时只是一次字典查找）。

    导入约 0.9 s（冷盘更久），**绝不能落在音频渲染线程的第一个块里**，
    否则播放开头会连续欠载。这里在 UI 线程（设置参数/装载音轨）或启动期
    预热线程里完成，渲染线程只剩一次模块查找。
    """
    if sys.modules.get("scipy.signal") is not None:
        return True
    try:
        _signal_module()
        return True
    except Exception:                 # 依赖缺失：EQ 不可用，其余功能照常
        return False


def prewarm() -> bool:
    """启动期预热（后台线程调用）；返回 scipy 是否可用。"""
    return _ensure_loaded()


# ---------------------------------------------------------------- 参数处理 ----

def clamp_freq(index: int, freq_hz: float) -> float:
    low, high = BAND_RANGES[index % len(BAND_RANGES)]
    return float(min(max(float(freq_hz), low), high))


def clamp_gain(gain_db: float) -> float:
    return float(min(max(float(gain_db), GAIN_MIN_DB), GAIN_MAX_DB))


def clamp_q(kind: str, q: float) -> float:
    """峰值段夹到 Q 范围，架式段夹到斜率范围。"""
    value = float(q)
    if kind == "peak":
        return min(max(value, Q_MIN), Q_MAX)
    return min(max(value, SLOPE_MIN), SLOPE_MAX)


def sanitize(params: EqParams | None) -> EqParams:
    """修正段数 / 类型 / 越界值：坏项目文件不会把 DSP 拖崩。

    段类型由位置决定（低架-峰-峰-峰-高架），因此这里强制覆盖 `kind`，
    忽略外部传进来的类型字段。
    """
    if params is None:
        return EqParams()
    bands: list[BandParams] = []
    source = tuple(params.bands or ())
    for index, kind in enumerate(BAND_KINDS):
        band = source[index] if index < len(source) else DEFAULT_BANDS[index]
        bands.append(BandParams(
            kind=kind,
            freq_hz=clamp_freq(index, band.freq_hz),
            gain_db=clamp_gain(band.gain_db),
            q=clamp_q(kind, band.q),
        ))
    return EqParams(enabled=bool(params.enabled), bands=tuple(bands))


def with_band(params: EqParams, index: int, *, freq_hz: float | None = None,
              gain_db: float | None = None, q: float | None = None) -> EqParams:
    """返回改了一段之后的副本（自动夹范围）。"""
    params = sanitize(params)
    index = max(0, min(int(index), len(BAND_KINDS) - 1))
    band = params.bands[index]
    updated = replace(
        band,
        freq_hz=band.freq_hz if freq_hz is None else freq_hz,
        gain_db=band.gain_db if gain_db is None else gain_db,
        q=band.q if q is None else q,
    )
    bands = list(params.bands)
    bands[index] = updated
    return sanitize(replace(params, bands=tuple(bands)))


def flat_bands() -> tuple[BandParams, ...]:
    """默认频率 / Q、但增益全部归零的一组段。"""
    return tuple(replace(b, gain_db=0.0) for b in DEFAULT_BANDS)


# ---------------------------------------------------------------- 滤波器设计 ----

def band_coeffs(band: BandParams, sample_rate: int) -> np.ndarray:
    """一段双二阶的归一化系数 `[b0, b1, b2, a0=1, a1, a2]`（RBJ Cookbook）。"""
    fs = float(sample_rate) or 44100.0
    f0 = min(max(float(band.freq_hz), 10.0), 0.45 * fs)      # 不超过 Nyquist 的 90%
    gain = clamp_gain(band.gain_db)
    amp = 10.0 ** (gain / 40.0)                              # A
    w0 = 2.0 * math.pi * f0 / fs
    cos_w, sin_w = math.cos(w0), math.sin(w0)

    if band.kind == "peak":
        alpha = sin_w / (2.0 * clamp_q("peak", band.q))
        b0 = 1.0 + alpha * amp
        b1 = -2.0 * cos_w
        b2 = 1.0 - alpha * amp
        a0 = 1.0 + alpha / amp
        a1 = -2.0 * cos_w
        a2 = 1.0 - alpha / amp
    else:
        slope = clamp_q(band.kind, band.q)
        alpha = sin_w / 2.0 * math.sqrt((amp + 1.0 / amp) * (1.0 / slope - 1.0) + 2.0)
        root = 2.0 * math.sqrt(amp) * alpha
        if band.kind == "lowshelf":
            b0 = amp * ((amp + 1) - (amp - 1) * cos_w + root)
            b1 = 2.0 * amp * ((amp - 1) - (amp + 1) * cos_w)
            b2 = amp * ((amp + 1) - (amp - 1) * cos_w - root)
            a0 = (amp + 1) + (amp - 1) * cos_w + root
            a1 = -2.0 * ((amp - 1) + (amp + 1) * cos_w)
            a2 = (amp + 1) + (amp - 1) * cos_w - root
        else:                                                # highshelf
            b0 = amp * ((amp + 1) + (amp - 1) * cos_w + root)
            b1 = -2.0 * amp * ((amp - 1) + (amp + 1) * cos_w)
            b2 = amp * ((amp + 1) + (amp - 1) * cos_w - root)
            a0 = (amp + 1) - (amp - 1) * cos_w + root
            a1 = 2.0 * ((amp - 1) - (amp + 1) * cos_w)
            a2 = (amp + 1) - (amp - 1) * cos_w - root

    return np.array([b0, b1, b2, a0, a1, a2], dtype=np.float64) / a0


def design_sos(bands, sample_rate: int) -> np.ndarray:
    """5 段级联成一个 `sos`（shape (5, 6)）。平直段也是恒等双二阶，不特殊处理。"""
    return np.vstack([band_coeffs(band, sample_rate) for band in bands])


def response_db(bands, freqs_hz, sample_rate: int = 44100) -> np.ndarray:
    """组合频响（dB）。UI 曲线与测试共用，纯 numpy（不依赖 scipy）。"""
    freqs = np.asarray(freqs_hz, dtype=np.float64)
    fs = float(sample_rate) or 44100.0
    w = 2.0 * math.pi * np.clip(freqs, 1.0, 0.499 * fs) / fs
    z1 = np.exp(-1j * w)
    total = np.ones_like(z1, dtype=np.complex128)
    for band in bands:
        if abs(band.gain_db) < MIN_GAIN_DB:
            continue                       # 0 dB 段对响应没有贡献（恒等）
        b0, b1, b2, a0, a1, a2 = band_coeffs(band, sample_rate)
        num = b0 + b1 * z1 + b2 * z1 * z1
        den = a0 + a1 * z1 + a2 * z1 * z1
        total *= num / den
    mag = np.abs(total)
    return 20.0 * np.log10(np.maximum(mag, 1e-9))


# ---------------------------------------------------------------- 渲染链 ----

def _param_array(params: EqParams) -> np.ndarray:
    """(5, 3) 的 [频率, 增益, Q] 矩阵，供平滑用。"""
    return np.array([[b.freq_hz, b.gain_db, b.q] for b in params.bands],
                    dtype=np.float64)


class EqChain:
    """一条轨的 EQ 运行态：平滑参数 + 级联系数 + 跨块滤波器状态。

    `process()` 只能由渲染线程调用；`set_params()` 可以从 UI 线程调用。
    """

    def __init__(self, params: EqParams | None = None, sample_rate: int = 44100) -> None:
        self.sample_rate = int(sample_rate) or 44100
        self._params = sanitize(params)
        self._pending: EqParams | None = None
        self._lock = threading.Lock()          # 只保护 pending 的交接（UI ↔ 渲染线程）
        self._enabled = bool(self._params.enabled)
        self._target = _param_array(self._params)
        self._cur = self._target.copy()
        self._ramp_from = self._cur.copy()
        self._ramp_pos = 1.0
        self._sos = design_sos(self._params.bands, self.sample_rate)
        self._zi = np.zeros((len(self._sos), 2, 2), dtype=np.float64)
        self._flat = self._params.is_flat
        self._stale = False          # 系数与当前参数不一致，需要重算
        if self._params.active:
            _ensure_loaded()         # 装载带 EQ 的项目时就把 scipy 准备好（UI 线程）

    # ---------- 参数（UI 线程） ----------
    def set_params(self, params: EqParams) -> None:
        """原子替换一份新参数；实际生效在下一块的 `process()` 里。

        用锁交接而不是"读 + 置 None"：拖动时 UI 每帧都可能写入，裸赋值会让
        渲染线程把刚写入的新参数一起清掉（丢一次更新）。
        """
        clean = sanitize(params)
        if clean.active:
            _ensure_loaded()         # 别让渲染线程第一次滤波时去导入 scipy
        with self._lock:
            self._pending = clean

    @property
    def params(self) -> EqParams:
        """最近一次设置的目标参数（可能还没被渲染线程采用，下一块生效）。"""
        with self._lock:
            return self._pending or self._params

    @property
    def enabled(self) -> bool:
        return self._enabled

    # ---------- 渲染（渲染线程） ----------
    def reset(self) -> None:
        """清空滤波器状态：跳转 / 从静音恢复时必须调用，否则会把旧位置的状态带过来。"""
        self._zi[...] = 0.0

    def process(self, data: np.ndarray) -> np.ndarray:
        """处理一块 (n, 2) float32；直通时原样返回输入（不做任何拷贝）。"""
        with self._lock:
            pending = self._pending
            self._pending = None
        if pending is not None:
            self._params = pending
            new_target = _param_array(pending)
            if not np.array_equal(new_target, self._target):
                self._target = new_target
                self._ramp_from = self._cur.copy()   # 从当前值开始一段新的线性斜坡
                self._ramp_pos = 0.0
                self._stale = True
            new_enabled = bool(pending.enabled)
            if new_enabled and not self._enabled:
                self.reset()               # 重新启用：从干净状态开始
            self._enabled = new_enabled

        frames = len(data)
        if frames == 0:
            return data
        if not self._enabled:
            # 旁通期间把参数对齐，重新开启时不会"扫"过来
            self._cur = self._target.copy()
            if self._stale or self._flat != self._params.is_flat:
                self._rebuild()
            if not self._flat and self._zi.any():
                self.reset()
            return data

        self._advance(frames)
        if self._flat:
            return data

        sosfilt = _signal_module().sosfilt         # 已在 set_params / 预热时导入
        filtered, self._zi = sosfilt(self._sos, data, axis=0, zi=self._zi)
        return filtered.astype(np.float32, copy=False)

    # ---------- 内部 ----------
    def _advance(self, frames: int) -> None:
        """把当前参数向目标推进一块（整段 50 ms 走完），必要时重算系数。

        用"从斜坡起点线性推进"而不是"每次逼近剩余量"，这样一次调参在
        2~3 块（约 50~70 ms）内**精确**到位，连续拖动时每块走剩余量的一部分，
        既没有拉链声，也不会永远差一点点。
        """
        if np.array_equal(self._cur, self._target):
            if self._stale:
                self._rebuild()
            return
        self._ramp_pos += frames / (SMOOTH_S * self.sample_rate)
        if self._ramp_pos >= 1.0:
            self._cur = self._target.copy()
        else:
            self._cur = self._ramp_from + (self._target - self._ramp_from) * self._ramp_pos
        self._rebuild()

    def _rebuild(self) -> None:
        bands = [
            BandParams(kind=BAND_KINDS[i], freq_hz=float(row[0]),
                       gain_db=float(row[1]), q=float(row[2]))
            for i, row in enumerate(self._cur)
        ]
        self._sos = design_sos(bands, self.sample_rate)
        self._flat = all(abs(row[1]) < MIN_GAIN_DB for row in self._cur)
        self._stale = False


def db_at(bands, freq_hz: float, sample_rate: int = 44100) -> float:
    """单点频响（dB），测试与 tooltip 用。"""
    return float(response_db(bands, [freq_hz], sample_rate)[0])

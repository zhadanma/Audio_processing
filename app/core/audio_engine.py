"""播放引擎：sounddevice 输出 + 分块混音。

线程模型：
- PortAudio 回调线程只做数值计算（`Mixer.render`），不碰 Qt、不碰文件句柄之外的资源；
- UI 线程用 30 Hz 定时器读取播放位置并上报，进度显示不依赖回调；
- 播放状态变化统一走 Qt 信号（从 UI 线程发出），避免跨线程直连槽。

采样率：优先 44.1 kHz（素材原始采样率，免重采样）。设备不支持时退到设备默认
采样率，并把素材一次性重采样进内存——这属于兼容路径，正常情况不会走到。
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from PySide6.QtCore import QObject, QTimer, Signal

from app.core.mix_params import ResolvedMix
from app.core.mixer import Mixer, MixTrack
from app.core.stems import ArrayStem, FileStem, StemSource

log = logging.getLogger("app.audio")

DEFAULT_SAMPLE_RATE = 44100
BLOCK_FRAMES = 1024


class AudioEngine(QObject):
    """多轨播放器。一个实例对应一个打开的项目。"""

    stateChanged = Signal(bool)           # True = 正在播放
    positionChanged = Signal(float)       # 秒
    errorOccurred = Signal(str)
    finished = Signal()                   # 播到结尾（自然结束）
    loaded = Signal(float)                # 时长（秒）

    def __init__(self, device: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.device_name = device
        self.mix: ResolvedMix | None = None
        self.mixer: Mixer | None = None
        self.sample_rate = DEFAULT_SAMPLE_RATE
        self._stream: sd.OutputStream | None = None
        self._playing = False
        self._end_reached = False
        self.loop_enabled = False
        self.loop_start_s = 0.0
        self.loop_end_s = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ---------- 加载 ----------
    def load(self, mix: ResolvedMix) -> bool:
        """按解析后的混音参数打开素材。失败返回 False 并 emit errorOccurred。"""
        self.stop()
        self._close_stream()
        self.mix = mix
        self.sample_rate = self._pick_sample_rate()
        try:
            tracks = self._build_tracks(mix, self.sample_rate)
        except Exception as exc:                    # 文件缺失/损坏
            log.exception("加载音轨失败")
            self.errorOccurred.emit(f"加载音轨失败：{exc}")
            return False
        if not tracks:
            self.errorOccurred.emit("项目里没有可播放的音轨，请先分离。")
            return False

        total = int(round(mix.duration_s * self.sample_rate))
        if total <= 0:
            total = max(t.source.frames for t in tracks)
        self.mixer = Mixer(tracks, total, self.sample_rate, master_db=mix.master_gain_db)
        self.loaded.emit(self.duration_s)
        return True

    def _build_tracks(self, mix: ResolvedMix, out_sr: int) -> list[MixTrack]:
        tracks: list[MixTrack] = []
        for rt in mix.tracks:
            source = self._open_source(rt.path, out_sr)
            if source is None:
                log.warning("音轨文件缺失，跳过：%s", rt.path)
                continue
            # linear_gain_db 含 peak_scale 还原，保证试听与导出同一电平
            tracks.append(MixTrack(source=source, key=rt.key, label=rt.label,
                                   gain_db=rt.linear_gain_db, audible=rt.audible))
        return tracks

    def _open_source(self, path: Path, out_sr: int) -> StemSource | None:
        path = Path(path)
        if not path.exists():
            return None
        info = sf.info(str(path))
        if int(info.samplerate) == out_sr:
            return FileStem(path)
        log.info("采样率不一致（%s → %s），一次性重采样：%s", info.samplerate, out_sr, path.name)
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return ArrayStem(_resample(data, sr, out_sr), out_sr)

    def _pick_sample_rate(self) -> int:
        """优先 44.1 kHz；设备不支持时退回其默认采样率。"""
        try:
            sd.check_output_settings(device=self.device_name,
                                     samplerate=DEFAULT_SAMPLE_RATE,
                                     channels=2, dtype="float32")
            return DEFAULT_SAMPLE_RATE
        except Exception:
            try:
                info = sd.query_devices(self.device_name, "output")
                rate = int(info["default_samplerate"])
                log.info("输出设备不支持 44.1 kHz，改用 %s Hz", rate)
                return rate
            except Exception:
                return DEFAULT_SAMPLE_RATE

    # ---------- 传输控制 ----------
    @property
    def duration_s(self) -> float:
        return self.mixer.duration_s if self.mixer else 0.0

    @property
    def position_s(self) -> float:
        return self.mixer.position_s if self.mixer else 0.0

    @property
    def is_playing(self) -> bool:
        return self._playing

    def play(self) -> None:
        if self.mixer is None:
            self.errorOccurred.emit("没有可播放的项目。")
            return
        if self._playing:
            return
        if self.mixer.at_end:
            start = self.loop_start_s if self.loop_enabled else 0.0
            self.mixer.seek(int(round(start * self.sample_rate)))
        try:
            self._open_stream()
        except Exception as exc:
            log.exception("打开音频输出失败")
            self.errorOccurred.emit(f"无法打开音频输出设备：{exc}")
            return
        self._end_reached = False
        self._stream.start()
        self._playing = True
        self._timer.start()
        self.stateChanged.emit(True)

    def pause(self) -> None:
        if not self._playing:
            return
        self._playing = False
        self._timer.stop()
        if self._stream is not None:
            try:
                self._stream.stop()
            except Exception:
                pass
        self.stateChanged.emit(False)

    def stop(self) -> None:
        was_playing = self._playing
        self._playing = False
        self._timer.stop()
        self._close_stream()
        if self.mixer is not None:
            self.mixer.seek(0)
        if was_playing:
            self.stateChanged.emit(False)

    def seek(self, seconds: float) -> None:
        if self.mixer is None:
            return
        seconds = max(0.0, min(float(seconds), self.duration_s))
        self.mixer.seek(int(round(seconds * self.sample_rate)))
        self.positionChanged.emit(self.position_s)

    # ---------- 混音参数（播放中实时生效） ----------
    def set_track_gain(self, key: str, gain_db: float, audible: bool) -> None:
        if self.mixer is None:
            return
        for i, track in enumerate(self.mixer.tracks):
            if track.key == key:
                self.mixer.set_track_gain(i, gain_db, audible)
                return

    def set_master_db(self, db: float) -> None:
        if self.mixer is not None:
            self.mixer.set_master_db(db)

    # ---------- 循环区间（FR-306） ----------
    def set_loop(self, start_s: float, end_s: float) -> None:
        """设置 A/B 循环区间；区间非法（B ≤ A）时关闭循环。"""
        start = max(0.0, float(start_s))
        end = min(float(end_s), self.duration_s or float(end_s))
        if end - start < 0.05:
            self.loop_enabled = False
            self.loop_start_s = self.loop_end_s = 0.0
            return
        self.loop_start_s = start
        self.loop_end_s = end

    def set_loop_enabled(self, enabled: bool) -> None:
        self.loop_enabled = bool(enabled) and self.loop_end_s > self.loop_start_s

    def clear_loop(self) -> None:
        self.loop_enabled = False
        self.loop_start_s = self.loop_end_s = 0.0

    # ---------- 内部 ----------
    def _open_stream(self) -> None:
        if self._stream is not None:
            return
        self._stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=2,
            dtype="float32",
            blocksize=BLOCK_FRAMES,
            device=self.device_name,
            callback=self._callback,
        )
        log.info("音频输出已打开：按照 %s Hz / %s 帧", self.sample_rate, BLOCK_FRAMES)

    def _close_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _callback(self, outdata, frames, time_info, status) -> None:      # noqa: ARG002
        if status:
            log.debug("音频回调状态：%s", status)
        if self.mixer is None or self._end_reached:
            outdata.fill(0)
            raise sd.CallbackStop()
        # 循环区间：到 B 点就跳回 A 点（在回调线程里做，避免 UI 定时器的抖动）
        if self.loop_enabled and self.mixer.position_s >= self.loop_end_s:
            self.mixer.seek(int(round(self.loop_start_s * self.sample_rate)))
        block = self.mixer.render(frames)
        outdata[:] = block
        if self.mixer.at_end and not self.loop_enabled:
            self._end_reached = True

    def _tick(self) -> None:
        if self.mixer is None:
            return
        self.positionChanged.emit(self.position_s)
        if self._end_reached or self.mixer.at_end:
            self._timer.stop()
            self._playing = False
            self._close_stream()
            self.stateChanged.emit(False)
            self.finished.emit()

    def shutdown(self) -> None:
        """退出时释放设备与文件句柄。"""
        self._playing = False
        self._timer.stop()
        self._close_stream()
        if self.mixer is not None:
            self.mixer.close()
            self.mixer = None
        self.mix = None


def _resample(data: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """兼容路径的重采样：优先 soxr，缺失时退化为线性插值。"""
    if src_sr == dst_sr:
        return np.asarray(data, dtype=np.float32)
    try:
        import soxr
        return np.asarray(soxr.resample(data, src_sr, dst_sr, quality="HQ"),
                          dtype=np.float32)
    except Exception:
        pass
    n_out = int(round(len(data) * dst_sr / float(src_sr)))
    if n_out <= 0:
        return np.zeros((0, data.shape[1]), dtype=np.float32)
    src_t = np.arange(len(data)) / float(src_sr)
    dst_t = np.arange(n_out) / float(dst_sr)
    out = np.empty((n_out, data.shape[1]), dtype=np.float32)
    for ch in range(data.shape[1]):
        out[:, ch] = np.interp(dst_t, src_t, data[:, ch])
    return out

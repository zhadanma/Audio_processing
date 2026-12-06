"""播放引擎：sounddevice 输出 + 预渲染线程（回调里不碰磁盘）。

线程模型：
- **预渲染线程**按块调用 `Mixer.render`（FLAC 解码、读盘都在这里），
  把混好的块塞进有界队列；队列长度 = 提前渲染的音频量（默认 8 块 ≈ 186 ms）。
- **PortAudio 回调线程**只做 `queue.get_nowait()` + 拷贝，队列空就补静音并计数，
  不会因为磁盘慢而卡住设备；这是"开头一卡一卡"的根治办法。
- **UI 线程**用 30 Hz 定时器读播放位置，不参与渲染。

播放位置以"回调实际取走的帧数"为准（`_position_frames`），
所以预渲染跑在前面不会让进度条跳。
"""
from __future__ import annotations

import logging
import queue
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from PySide6.QtCore import QObject, QTimer, Signal

from app.core.eq import EqParams
from app.core.mix_params import ResolvedMix
from app.core.mixer import Mixer, MixTrack
from app.core.stems import ArrayStem, FileStem, StemSource

log = logging.getLogger("app.audio")

DEFAULT_SAMPLE_RATE = 44100
BLOCK_FRAMES = 1024
RENDER_AHEAD_BLOCKS = 8          # ≈ 186 ms 的提前量


class _RenderAhead(threading.Thread):
    """后台把音频渲染成块，供回调直接取用。"""

    def __init__(self, engine: "AudioEngine", mixer: Mixer, block: int,
                 capacity: int) -> None:
        super().__init__(name="audio-render-ahead", daemon=True)
        self.engine = engine
        self.mixer = mixer
        self.block = block
        self.queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=max(2, capacity))
        self.done = False
        self.underruns = 0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    # ---------- 供回调/UI 调用 ----------
    def pop(self) -> np.ndarray | None:
        try:
            return self.queue.get_nowait()
        except queue.Empty:
            return None

    def seek(self, frame: int) -> None:
        with self._lock:
            self.mixer.seek(int(frame))
            self.done = False
            self._drain()

    def stop(self) -> None:
        self._stop_event.set()
        self._drain()            # 解除可能卡在 put 上的线程
        self.join(timeout=2.0)
        self._drain()

    # ---------- 线程体 ----------
    def run(self) -> None:      # noqa: D102
        sr = self.mixer.sample_rate or DEFAULT_SAMPLE_RATE
        while not self._stop_event.is_set():
            with self._lock:
                if (self.engine.loop_enabled
                        and self.mixer.position_s >= self.engine.loop_end_s):
                    self.mixer.seek(int(round(self.engine.loop_start_s * sr)))
                block = self.mixer.render(self.block)
                finished = self.mixer.at_end and not self.engine.loop_enabled
                self.done = finished
            if self._put(block) is False:      # 只在收到停止信号时退出
                break
            if finished:
                break

    def _put(self, block: np.ndarray, timeout: float = 0.0) -> bool:
        """阻塞放入，直到有空间或收到停止信号。

        注意：队列满在稳态下是**正常**的（渲染线程本来就跑在播放前面），
        不能把"队列满"当成失败——之前的实现用 200 ms 超时判断，UI 重绘抢占
        GIL 时渲染线程会误以为失败而退出，表现就是整首歌反复断音。
        """
        while not self._stop_event.is_set():
            try:
                self.queue.put(block, timeout=0.05)
                return True
            except queue.Full:
                continue
        return False

    def _drain(self) -> None:
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                return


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
        self.underruns = 0
        self.restarts = 0
        self.loop_enabled = False
        self.loop_start_s = 0.0
        self.loop_end_s = 0.0
        self._stream: sd.OutputStream | None = None
        self._renderer: _RenderAhead | None = None
        self._playing = False
        self._end_reached = False
        self._position_frames = 0
        self._carry = np.zeros((0, 2), dtype=np.float32)   # 回调块与渲染块不对齐时的余量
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
        self._position_frames = 0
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
                                   gain_db=rt.linear_gain_db, audible=rt.audible,
                                   eq=rt.eq))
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
        return self._position_frames / float(self.sample_rate or 44100)

    @property
    def is_playing(self) -> bool:
        return self._playing

    def play(self) -> None:
        if self.mixer is None:
            self.errorOccurred.emit("没有可播放的项目。")
            return
        if self._playing:
            return
        if self.mixer.at_end and self._position_frames >= self.mixer.total_frames:
            self._position_frames = self._loop_start_frame()
            self.mixer.seek(self._position_frames)
        try:
            self._open_stream()
        except Exception as exc:
            log.exception("打开音频输出失败")
            self.errorOccurred.emit(f"无法打开音频输出设备：{exc}")
            return
        self._end_reached = False
        self.underruns = 0
        self._start_renderer(self._position_frames)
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
        self._stop_renderer()
        self.stateChanged.emit(False)

    def stop(self) -> None:
        was_playing = self._playing
        self._playing = False
        self._timer.stop()
        self._stop_renderer()
        self._close_stream()
        self._position_frames = 0
        if self.mixer is not None:
            self.mixer.seek(0)
        if was_playing:
            self.stateChanged.emit(False)

    def seek(self, seconds: float) -> None:
        if self.mixer is None:
            return
        seconds = max(0.0, min(float(seconds), self.duration_s))
        self._position_frames = int(round(seconds * self.sample_rate))
        if self._renderer is not None:
            self._renderer.seek(self._position_frames)
        else:
            self.mixer.seek(self._position_frames)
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

    def set_track_eq(self, key: str, params: EqParams) -> None:
        """把一条轨的 EQ 参数推给混音器（播放中立即生效，50 ms 平滑）。"""
        if self.mixer is None:
            return
        for i, track in enumerate(self.mixer.tracks):
            if track.key == key:
                self.mixer.set_track_eq(i, params)
                return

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

    def _loop_start_frame(self) -> int:
        start = self.loop_start_s if self.loop_enabled else 0.0
        return int(round(start * self.sample_rate))

    # ---------- 内部 ----------
    def _start_renderer(self, position_frames: int) -> None:
        if self.mixer is None:
            return
        self._renderer = _RenderAhead(self, self.mixer, BLOCK_FRAMES,
                                      RENDER_AHEAD_BLOCKS)
        self._renderer.seek(position_frames)
        self._renderer.start()

    def _stop_renderer(self) -> None:
        if self._renderer is not None:
            self._renderer.stop()
            self._renderer = None

    def _open_stream(self) -> None:
        if self._stream is not None:
            return
        self._stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=2,
            dtype="float32",
            blocksize=BLOCK_FRAMES,
            device=self.device_name,
            latency="high",              # 给驱动多一点缓冲，进一步减少 underflow
            callback=self._callback,
        )
        log.info("音频输出已打开：%s Hz / %s 帧", self.sample_rate, BLOCK_FRAMES)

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
        renderer = self._renderer
        if renderer is None:
            outdata.fill(0)
            raise sd.CallbackStop()

        outdata.fill(0)
        filled = 0
        while filled < frames:
            if len(self._carry):
                n = min(frames - filled, len(self._carry))
                outdata[filled:filled + n] = self._carry[:n]
                self._carry = self._carry[n:]
                filled += n
                continue
            block = renderer.pop()
            if block is None:
                break
            self._carry = block
        self._position_frames += filled

        if filled >= frames:
            return
        # 没凑够一整块：要么播完了，要么磁盘跟不上
        if renderer.done and not len(self._carry):
            self._end_reached = True
            raise sd.CallbackStop()
        self.underruns += 1
        if self.underruns <= 3:
            log.warning("音频缓冲被取空（第 %s 次），磁盘可能较慢", self.underruns)

    def _tick(self) -> None:
        if self.mixer is None:
            return
        self._ensure_renderer_alive()
        self.positionChanged.emit(self.position_s)
        if self._end_reached or (self._renderer is not None
                                 and self._renderer.done
                                 and self._position_frames >= self.mixer.total_frames):
            self._timer.stop()
            self._playing = False
            self._stop_renderer()
            self._close_stream()
            self.stateChanged.emit(False)
            self.finished.emit()

    def _ensure_renderer_alive(self) -> None:
        """预渲染线程意外退出时自愈：从当前播放位置重新起一条，避免整首变哑。"""
        renderer = self._renderer
        if not self._playing or renderer is None or renderer.done:
            return
        if renderer.is_alive():
            return
        log.error("预渲染线程意外退出，正在从 %.2fs 处重启", self.position_s)
        self.restarts += 1
        self._stop_renderer()
        self._start_renderer(self._position_frames)

    def shutdown(self) -> None:
        """退出时释放设备、预渲染线程与文件句柄。"""
        self._playing = False
        self._timer.stop()
        self._stop_renderer()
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

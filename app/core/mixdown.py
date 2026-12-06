"""混音导出：与播放共用 `Mixer`，保证"听到什么就导出什么"。

流程（NFR-4 原子落盘）：
1. 渲染到临时 float32 WAV，同时记录峰值；
2. 需要时按峰值等比例衰减（防削波，默认开启）；
3. 转成目标格式（WAV 16/24-bit、FLAC；MP3 交给 ffmpeg）；
4. `os.replace` 到最终文件名，任何一步失败/取消都清掉临时文件。

导出期间不动项目文件，中断不会留下半个成品。
"""
from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

from app.core.mix_params import ResolvedMix
from app.core.mixer import Mixer, MixTrack
from app.core.stems import FileStem
from app.io.ffmpeg import find_binary

log = logging.getLogger("app.export")

BLOCK_FRAMES = 65536
TARGET_PEAK = 0.99            # ≈ -0.09 dBFS，留着一点余量

# fmt -> (扩展名, soundfile 子类型)；None 子类型表示交给 ffmpeg
FORMATS: dict[str, tuple[str, str | None, str]] = {
    "wav16": (".wav", "PCM_16", "WAV 16-bit"),
    "wav24": (".wav", "PCM_24", "WAV 24-bit"),
    "flac": (".flac", "PCM_24", "FLAC"),
    "mp3": (".mp3", None, "MP3 320 kbps"),
}


class ExportCancelled(Exception):
    """用户取消导出。"""


class ExportFailed(Exception):
    """导出失败（含 ffmpeg 缺失等可解释原因）。"""


@dataclass(frozen=True)
class ExportResult:
    path: Path
    fmt: str
    duration_s: float
    peak_dbfs: float
    applied_scale: float
    frames: int


def build_mixer(mix: ResolvedMix) -> Mixer:
    """按解析结果打开音轨（导出用：采样率与项目一致，无需重采样）。

    增益用 `linear_gain_db`：既含逐轨/组增益，又乘回落盘时的 `peak_scale`，
    否则导出会比试听暗一截（0.954 的 peak_scale 就是 -0.4 dB）。
    """
    tracks: list[MixTrack] = []
    for rt in mix.tracks:
        if not rt.path.exists():
            raise ExportFailed(f"音轨文件缺失：{rt.path.name}")
        tracks.append(MixTrack(source=FileStem(rt.path), key=rt.key, label=rt.label,
                               gain_db=rt.linear_gain_db, audible=rt.audible,
                               eq=rt.eq))
    if not tracks:
        raise ExportFailed("项目里没有可导出的音轨，请先分离。")
    total = int(round(mix.duration_s * (mix.sample_rate or 44100)))
    if total <= 0:
        total = max(t.source.frames for t in tracks)
    return Mixer(tracks, total, mix.sample_rate or 44100, master_db=mix.master_gain_db)


def export_mix(mix: ResolvedMix, out_path: Path, fmt: str = "wav24",
               normalize_peak: bool = True,
               progress: Callable[[float, str], None] | None = None,
               cancelled: Callable[[], bool] | None = None,
               ffmpeg: Path | str | None = None) -> ExportResult:
    """把当前混音状态渲染成一个文件。"""
    mixer = build_mixer(mix)
    return _render_to_file(mixer, out_path, fmt, normalize_peak, progress,
                           cancelled, ffmpeg)


def export_stem(mix: ResolvedMix, key: str, out_path: Path, fmt: str = "wav24",
                apply_gain: bool = True, normalize_peak: bool = True,
                progress: Callable[[float, str], None] | None = None,
                cancelled: Callable[[], bool] | None = None,
                ffmpeg: Path | str | None = None) -> ExportResult:
    """导出单条叶子轨（FR-503）。

    `apply_gain=True`：按当前逐轨增益（含祖组增益与 peak_scale 还原）**与 EQ**
    渲染；`False`：导出文件里的原始内容（不做任何处理）。
    """
    track = mix.track(key)
    if track is None:
        raise ExportFailed(f"找不到音轨：{key}")
    if not track.path.exists():
        raise ExportFailed(f"音轨文件缺失：{track.path.name}")

    gain_db = 20.0 * float(np.log10(track.linear_gain)) if apply_gain else 0.0
    sr = mix.sample_rate or 44100
    total = int(round(mix.duration_s * sr))
    source = FileStem(track.path)
    mixer = Mixer([MixTrack(source=source, key=key, label=track.label,
                            gain_db=gain_db, audible=True,
                            eq=track.eq if apply_gain else None)],
                  total or source.frames, sr, master_db=0.0)
    return _render_to_file(mixer, out_path, fmt, normalize_peak, progress,
                           cancelled, ffmpeg)


def export_stems(mix: ResolvedMix, keys: list[str], out_dir: Path,
                 base_name: str, fmt: str = "wav24", apply_gain: bool = True,
                 normalize_peak: bool = True,
                 progress: Callable[[float, str], None] | None = None,
                 cancelled: Callable[[], bool] | None = None,
                 ffmpeg: Path | str | None = None,
                 stamp: str | None = None) -> list[ExportResult]:
    """逐条导出选中的叶子轨，文件名带项目名/轨名/时间戳（FR-505）。"""
    if not keys:
        raise ExportFailed("没有选中任何轨道。")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = FORMATS.get(fmt, (".wav",))[0]
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    results: list[ExportResult] = []
    count = len(keys)
    for index, key in enumerate(keys):
        track = mix.track(key)
        label = _safe_name(track.label if track else key.split(":")[-1])
        out_path = out_dir / f"{_safe_name(base_name)}_{label}_{stamp}{ext}"

        def sub_progress(fraction: float, message: str, i: int = index) -> None:
            if progress is not None:
                progress((i + fraction) / count, f"{label}：{message}")

        results.append(export_stem(
            mix, key, out_path, fmt, apply_gain=apply_gain,
            normalize_peak=normalize_peak,
            progress=sub_progress, cancelled=cancelled, ffmpeg=ffmpeg))
    return results


def _render_to_file(mixer: Mixer, out_path: Path, fmt: str,
                    normalize_peak: bool,
                    progress: Callable[[float, str], None] | None,
                    cancelled: Callable[[], bool] | None,
                    ffmpeg: Path | str | None) -> ExportResult:
    if fmt not in FORMATS:
        raise ExportFailed(f"不支持的导出格式：{fmt}")
    ext, subtype, label = FORMATS[fmt]
    if subtype is None and not ffmpeg:
        # 调用方没传时自己找一遍：内置 vendor/ffmpeg、手动路径、PATH。
        # 否则 `export_mix(..., "mp3")` 这种直接调用会被误判成"没有 ffmpeg"。
        ffmpeg = find_binary("ffmpeg")
    if subtype is None and not ffmpeg:
        raise ExportFailed("未找到 ffmpeg，无法导出 MP3。")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    stem = out_path.with_suffix("")
    tmp_src = stem.with_name(stem.name + ".render.tmp.wav")
    tmp_out = stem.with_name(stem.name + ".out.tmp" + ext)
    final_path = out_path if out_path.suffix.lower() == ext else out_path.with_suffix(ext)

    total = mixer.total_frames
    sr = mixer.sample_rate
    peak = 0.0
    scale = 1.0
    try:
        # 1) 渲染到临时 float WAV
        with sf.SoundFile(str(tmp_src), mode="w", samplerate=sr, channels=2,
                          subtype="FLOAT") as f:
            done = 0
            while done < total:
                _check_cancel(cancelled)
                block = mixer.render(min(BLOCK_FRAMES, total - done))
                if len(block):
                    peak = max(peak, float(np.abs(block).max()))
                f.write(block)
                done += len(block)
                _report(progress, 0.9 * done / max(1, total), f"渲染 {label}")

        if normalize_peak and peak > TARGET_PEAK:
            scale = TARGET_PEAK / peak

        # 2) 转目标格式
        if subtype is None:
            _write_mp3(tmp_src, tmp_out, scale, Path(str(ffmpeg)))
        else:
            _copy_with_scale(tmp_src, tmp_out, subtype, scale, progress, cancelled)
        _check_cancel(cancelled)
        _report(progress, 0.98, "写入文件")

        # 3) 原子落盘
        os.replace(tmp_out, final_path)
        _report(progress, 1.0, "完成")
    finally:
        for p in (tmp_src, tmp_out):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        mixer.close()

    return ExportResult(
        path=final_path, fmt=fmt, duration_s=total / float(sr or 44100),
        peak_dbfs=20.0 * np.log10(peak) if peak > 0 else -120.0,
        applied_scale=scale, frames=total,
    )


def _copy_with_scale(src: Path, dst: Path, subtype: str, scale: float,
                     progress, cancelled) -> None:
    with sf.SoundFile(str(src)) as fin, \
            sf.SoundFile(str(dst), mode="w", samplerate=fin.samplerate,
                         channels=fin.channels, subtype=subtype) as fout:
        total = len(fin)
        done = 0
        while True:
            _check_cancel(cancelled)
            data = fin.read(BLOCK_FRAMES, dtype="float32", always_2d=True)
            if not len(data):
                break
            if scale != 1.0:
                data = data * np.float32(scale)
            fout.write(data)
            done += len(data)
            _report(progress, 0.9 + 0.08 * done / max(1, total), "转换格式")


def _write_mp3(src: Path, dst: Path, scale: float, ffmpeg: Path) -> None:
    """先写一份应用过衰减的 16-bit WAV，再交给 ffmpeg 编码（避免滤镜参数转义）。

    `timeout` 是必要的：ffmpeg 卡住时导出线程会一直挂着，用户点取消也没用。
    """
    tmp_wav = dst.with_suffix(".lame.tmp.wav")
    try:
        _copy_with_scale(src, tmp_wav, "PCM_16", scale, None, None)
        cmd = [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
               "-i", str(tmp_wav), "-codec:a", "libmp3lame", "-b:a", "320k",
               str(dst)]
        log.info("ffmpeg 编码 MP3：%s", " ".join(cmd))
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        except subprocess.TimeoutExpired:
            raise ExportFailed("MP3 编码超时（>30 分钟），已中止并清理临时文件。") from None
        if proc.returncode != 0:
            raise ExportFailed(f"ffmpeg 编码失败：{proc.stderr.strip()[:300]}")
    finally:
        try:
            if tmp_wav.exists():
                tmp_wav.unlink()
        except OSError:
            pass


def _report(progress, fraction: float, message: str) -> None:
    if progress is not None:
        progress(max(0.0, min(1.0, float(fraction))), message)


def _check_cancel(cancelled) -> None:
    if cancelled is not None and cancelled():
        raise ExportCancelled()


_ILLEGAL_CHARS = set('<>:"/|?*') | {chr(0x5C)}      # 0x5C = 反斜杠


def _safe_name(name: str, fallback: str = "track") -> str:
    """去掉 Windows 文件名非法字符，空串兜底。"""
    cleaned = "".join(c for c in str(name) if c not in _ILLEGAL_CHARS).strip()
    return cleaned or fallback


def default_export_path(project_dir: Path, project_name: str, fmt: str,
                        when=None) -> Path:
    """默认导出位置：`<项目>/exports/<项目名>_mix_<时间戳>.<扩展名>`（FR-505）。"""
    from datetime import datetime
    ext = FORMATS.get(fmt, (".wav",))[0]
    stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
    safe = _safe_name(project_name, "mix")
    return Path(project_dir) / "exports" / f"{safe}_mix_{stamp}{ext}"

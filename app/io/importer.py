"""音频导入：解码、统一规格、源文件入库（FR-101 ~ FR-104）。

统一内部规格：44.1 kHz / 立体声 / float32（FR-103）。
解码优先 soundfile（wav/flac/ogg/mp3 等），失败再回落 ffmpeg（m4a/aac/wma 等）。
"""
from __future__ import annotations

import hashlib
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from app.io.ffmpeg import MediaInfo, decode_to_wav, probe

log = logging.getLogger("app.import")

TARGET_SR = 44100
SUPPORTED_EXT = {".wav", ".flac", ".ogg", ".aiff", ".aif", ".mp3", ".m4a", ".aac", ".wma"}

# 长音频保护（FR-105）：整段解码后是 float32 双声道常驻内存，
# 1 小时 ≈ 1.3 GB，所以上限设 2 小时；超过 15 分钟先提醒。
WARN_DURATION_S = 15 * 60
MAX_DURATION_S = 2 * 60 * 60


def duration_limit_error(duration_s: float) -> str | None:
    """超过硬上限时返回可直接展示的错误文案（在解码前调用）。"""
    if duration_s <= MAX_DURATION_S:
        return None
    minutes = duration_s / 60.0
    memory_gb = duration_s * TARGET_SR * 2 * 4 / (1024 ** 3)
    return (f"音频时长 {minutes:.0f} 分钟，超过 2 小时上限。\n\n"
            f"整段音频需要一次性解码进内存（约 {memory_gb:.1f} GB），"
            "再长会撑爆内存。\n请先裁剪成若干段再分别导入。")


def long_audio_hint(duration_s: float) -> str | None:
    """超过 15 分钟时返回提示文案（不阻止导入）。"""
    if duration_s <= WARN_DURATION_S:
        return None
    minutes = duration_s / 60.0
    # 参考 M0 实测：340 s 歌曲一级分离 72 s，约 0.21 倍时长
    estimate_min = max(1.0, duration_s * 0.21 / 60.0)
    return (f"这段音频约 {minutes:.0f} 分钟，属于长素材。\n\n"
            f"在本机 GPU 上，6 轨分离预计需要 {estimate_min:.0f} 分钟左右；"
            "播放与导出是流式的，不受时长影响。\n"
            "建议先用 A/B 循环只处理片段，或裁剪后再导入。")


@dataclass
class ImportResult:
    """一次导入的产物与元数据。"""

    audio: np.ndarray                    # shape (2, N) float32 @ 44.1 kHz
    sample_rate: int
    info: MediaInfo
    sha256: str
    original_copy: Path | None
    warnings: list[str] = field(default_factory=list)

    @property
    def duration_s(self) -> float:
        return self.audio.shape[1] / self.sample_rate


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def to_stereo_44k(audio: np.ndarray, sr: int) -> np.ndarray:
    """统一为 44.1 kHz / 立体声 / float32，返回 (2, N)。

    - 单声道复制为立体声；
    - 多声道只保留前两声道（产品 v1 只做立体声）；
    - 采样率不符时用 soxr 高质量重采样。
    """
    a = np.asarray(audio, dtype=np.float32)
    if a.ndim == 1:
        a = a[:, None]
    if a.shape[1] == 1:
        a = np.repeat(a, 2, axis=1)
    elif a.shape[1] > 2:
        a = a[:, :2]

    if sr != TARGET_SR:
        a = soxr.resample(a, sr, TARGET_SR, quality="HQ").astype(np.float32)

    return np.ascontiguousarray(a.T)


def _load_with_soundfile(path: Path) -> tuple[np.ndarray, int] | None:
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return data, sr
    except Exception:
        # 正常：m4a/aac 等格式 soundfile 读不了，会转 ffmpeg。
        # 但如果 ffmpeg 也不可用，调用方只会报"缺 ffmpeg"，所以这里留一条原因。
        log.debug("soundfile 读取失败，转用 ffmpeg：%s", path, exc_info=True)
        return None


def _load_with_ffmpeg(path: Path, manual_ffmpeg: str | None, scratch: Path) -> tuple[np.ndarray, int]:
    wav = decode_to_wav(path, scratch / "_decoded.wav", manual_ffmpeg, TARGET_SR)
    data, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    return data, sr


def import_audio(src: Path, project_dir: Path, manual_ffmpeg: str | None = None,
                 copy_original: bool = True) -> ImportResult:
    """导入一首歌。

    - 解码并统一为 44.1 kHz / 立体声 / float32（FR-103）；
    - `copy_original=True` 时把源文件复制进 `project_dir/original/`（FR-104）；
      调用方若需要先建项目再入库，可传 False 并自行复制（见 AppController）；
    - 解码/解析失败抛出带可行动文案的异常（FR-801）。
    """
    src = Path(src).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"文件不存在：{src}")
    if src.suffix.lower() not in SUPPORTED_EXT:
        raise ValueError(
            f"不支持的格式 {src.suffix}。支持：{'、'.join(sorted(SUPPORTED_EXT))}")

    info = probe(src, manual_ffmpeg)
    limit_error = duration_limit_error(info.duration_s)
    if limit_error:                      # 解码前就拒绝，避免撑爆内存
        raise ValueError(limit_error)

    warnings: list[str] = []
    loaded = _load_with_soundfile(src)
    if loaded is None:
        loaded = _load_with_ffmpeg(src, manual_ffmpeg, project_dir)
        warnings.append("已用 ffmpeg 解码（soundfile 不支持该编码）")

    data, sr = loaded
    if sr != TARGET_SR:
        warnings.append(f"已从 {sr} Hz 重采样到 {TARGET_SR} Hz")
    if data.shape[1] != 2:
        warnings.append(f"原始 {data.shape[1]} 声道，已转换为立体声")

    audio = to_stereo_44k(data, sr)

    # 源文件入库（默认行为）
    original_copy: Path | None = None
    if copy_original:
        original_dir = Path(project_dir) / "original"
        original_dir.mkdir(parents=True, exist_ok=True)
        original_copy = original_dir / src.name
        if original_copy.resolve() != src:
            shutil.copy2(src, original_copy)

    return ImportResult(
        audio=audio,
        sample_rate=TARGET_SR,
        info=info,
        sha256=sha256_of(original_copy or src),
        original_copy=original_copy,
        warnings=warnings,
    )

"""音频导入：解码、统一规格、源文件入库（FR-101 ~ FR-104）。

统一内部规格：44.1 kHz / 立体声 / float32（FR-103）。
解码优先 soundfile（wav/flac/ogg/mp3 等），失败再回落 ffmpeg（m4a/aac/wma 等）。
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from app.io.ffmpeg import MediaInfo, decode_to_wav, probe

TARGET_SR = 44100
SUPPORTED_EXT = {".wav", ".flac", ".ogg", ".aiff", ".aif", ".mp3", ".m4a", ".aac", ".wma"}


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

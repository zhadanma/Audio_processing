"""ffmpeg / ffprobe 探测与调用（FR-703 / FR-801）。

路径解析顺序：内置 `vendor/ffmpeg/` → 设置里的手动路径 → 系统 PATH。
找不到时抛 `FFmpegMissing`，由上层映射为"可行动的错误提示"而不是崩溃。
"""
from __future__ import annotations

import json
import shutil
import sys
import subprocess
from dataclasses import dataclass
from pathlib import Path

EXE = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
PROBE_EXE = "ffprobe.exe" if sys.platform == "win32" else "ffprobe"


class FFmpegMissing(RuntimeError):
    """未找到可用的 ffmpeg。"""


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    duration_s: float
    sample_rate: int
    channels: int
    codec: str


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def find_binary(name: str, manual_path: str | None = None) -> Path | None:
    """按 内置 → 手动指定 → PATH 的顺序定位可执行文件。

    `name` 可以不带 `.exe`：Windows 上会自动补全，否则内置目录永远命中不了。
    """
    if sys.platform == "win32" and not name.lower().endswith(".exe"):
        name = f"{name}.exe"

    bundled = _project_root() / "vendor" / "ffmpeg" / name
    if bundled.exists():
        return bundled
    if manual_path:
        p = Path(manual_path)
        if p.is_file() and p.name.lower() == name.lower():
            return p
        candidate = p / name if p.is_dir() else None
        if candidate and candidate.exists():
            return candidate
    found = shutil.which(name)
    return Path(found) if found else None


def find_ffmpeg(manual_path: str | None = None) -> Path:
    exe = find_binary(EXE, manual_path)
    if exe is None:
        raise FFmpegMissing(
            "未找到 ffmpeg。请将 ffmpeg.exe 放到项目的 vendor/ffmpeg/ 目录，"
            "或在「设置 → ffmpeg 路径」中指定位置。")
    return exe


def probe(path: Path, manual_ffmpeg: str | None = None,
          timeout_s: float = 120.0) -> MediaInfo:
    """用 ffprobe 读取媒体信息；文件损坏或格式不支持时抛出带原因的错误。"""
    probe_exe = find_binary(PROBE_EXE, manual_ffmpeg)
    if probe_exe is None:
        # 退化为 ffmpeg -i 解析，仍不可用则让调用方处理
        raise FFmpegMissing("未找到 ffprobe，无法读取音频信息")
    cmd = [str(probe_exe), "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise ValueError(
            f"读取音频信息超时（>{timeout_s:.0f}s）：{Path(path).name}") from None
    if proc.returncode != 0:
        raise ValueError(f"无法解析音频文件（可能已损坏或格式不支持）：{proc.stderr.strip()[:300]}")

    data = json.loads(proc.stdout or "{}")
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams:
        raise ValueError(f"文件中没有音频流：{path.name}")
    st = streams[0]
    duration = float(data.get("format", {}).get("duration") or st.get("duration") or 0.0)
    return MediaInfo(
        path=Path(path),
        duration_s=round(duration, 3),
        sample_rate=int(st.get("sample_rate") or 0),
        channels=int(st.get("channels") or 0),
        codec=str(st.get("codec_name") or "unknown"),
    )


def decode_to_wav(src: Path, dst: Path, manual_ffmpeg: str | None = None,
                  sample_rate: int = 44100, timeout_s: float = 1800.0) -> Path:
    """用 ffmpeg 解码成 32-bit float WAV（44.1 kHz 立体声），供后续统一处理。

    带超时：ffmpeg 偶尔会卡在坏文件上，卡死会把整个导入（同步调用）一起拖住。
    """
    ffmpeg = find_ffmpeg(manual_ffmpeg)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(ffmpeg), "-y", "-v", "error", "-i", str(src),
           "-vn", "-ac", "2", "-ar", str(sample_rate), "-c:a", "pcm_f32le", str(dst)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise ValueError(
            f"音频解码超时（>{timeout_s / 60:.0f} 分钟）：{Path(src).name}") from None
    if proc.returncode != 0 or not dst.exists():
        raise ValueError(f"音频解码失败：{proc.stderr.strip()[:300]}")
    return dst

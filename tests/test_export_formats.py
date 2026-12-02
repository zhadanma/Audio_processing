"""导出格式回归：WAV 16/24、FLAC、MP3 都能出文件且参数正确。

MP3 的回归重点：控制器必须把"内置 ffmpeg"解析成真实路径再交给导出任务
（历史上只传 settings.ffmpeg_path，导致内置 ffmpeg 被误判为缺失）。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.controller import AppController
from app.core.mix_params import ResolvedMix, ResolvedTrack, TrackSpec
from app.core.mixdown import export_mix
from app.io.ffmpeg import find_binary
from app.settings import SettingsStore

SR = 8000
DURATION = 1.0


def _mix(tmp_path: Path) -> ResolvedMix:
    audio = np.zeros((int(SR * DURATION), 2), np.float32)
    t = np.linspace(0, 1, len(audio), endpoint=False, dtype=np.float32)
    audio[:, 0] = 0.25 * np.sin(2 * np.pi * 440 * t)
    audio[:, 1] = 0.2 * np.sin(2 * np.pi * 660 * t)
    path = tmp_path / "vocals.wav"
    sf.write(str(path), audio, SR, subtype="FLOAT")
    spec = TrackSpec(key="node:vocals", node_key="node", stem_key="vocals",
                     label="vocals", path=path)
    track = ResolvedTrack(spec=spec, gain_db=0.0, muted=False, soloed=False,
                          audible=True)
    return ResolvedMix(tracks=(track,), any_solo=False, master_gain_db=0.0,
                       duration_s=DURATION, sample_rate=SR)


@pytest.mark.parametrize("fmt,subtype", [("wav16", "PCM_16"),
                                         ("wav24", "PCM_24"),
                                         ("flac", "PCM_24")])
def test_export_lossless_formats(tmp_path, fmt, subtype):
    mix = _mix(tmp_path)
    out = tmp_path / f"mix_{fmt}"
    result = export_mix(mix, out, fmt)

    assert result.path.exists() and result.path.suffix in (".wav", ".flac")
    info = sf.info(str(result.path))
    assert info.samplerate == SR and info.channels == 2
    assert info.frames == int(SR * DURATION)
    assert info.subtype == subtype
    assert result.applied_scale == 1.0       # 峰值远低于 0.99，不该衰减


def test_export_mp3_with_bundled_ffmpeg(tmp_path):
    if find_binary("ffmpeg") is None:
        pytest.skip("本机没有可用的 ffmpeg")
    mix = _mix(tmp_path)
    result = export_mix(mix, tmp_path / "mix_mp3.mp3", "mp3")

    assert result.path.exists() and result.path.suffix == ".mp3"
    assert result.path.stat().st_size > 1000
    header = result.path.read_bytes()[:3]
    assert header == b"ID3" or header[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


def test_export_mp3_without_ffmpeg_reports_clear_error(tmp_path, monkeypatch):
    mix = _mix(tmp_path)
    monkeypatch.setattr("app.core.mixdown.find_binary", lambda name: None)
    with pytest.raises(Exception) as excinfo:
        export_mix(mix, tmp_path / "mix.mp3", "mp3", ffmpeg=None)
    assert "ffmpeg" in str(excinfo.value)


def test_controller_resolves_bundled_ffmpeg(tmp_path, qapp):
    """回归：内置 ffmpeg 必须能被解析出来，否则 MP3 导出会被误判为缺失。"""
    if find_binary("ffmpeg") is None:
        pytest.skip("本机没有可用的 ffmpeg")
    store = SettingsStore(tmp_path / "app")
    controller = AppController(store, store.load())
    try:
        assert controller.settings.ffmpeg_path is None      # 用户没手动指定
        resolved = controller.export_ffmpeg()
        assert resolved is not None and Path(resolved).exists()
    finally:
        controller.shutdown()


def test_unknown_format_is_rejected(tmp_path):
    mix = _mix(tmp_path)
    with pytest.raises(Exception) as excinfo:
        export_mix(mix, tmp_path / "mix.xyz", "xyz")
    assert "格式" in str(excinfo.value)

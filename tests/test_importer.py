"""导入的规格统一逻辑（不需要真实音频文件的部分）。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.io.importer import SUPPORTED_EXT, TARGET_SR, sha256_of, to_stereo_44k


def test_mono_is_duplicated_to_stereo():
    mono = np.linspace(-0.5, 0.5, TARGET_SR, dtype=np.float32)
    out = to_stereo_44k(mono, TARGET_SR)
    assert out.shape == (2, TARGET_SR)
    assert out.dtype == np.float32
    np.testing.assert_allclose(out[0], out[1])


def test_stereo_passthrough_shape():
    stereo = np.zeros((TARGET_SR, 2), dtype=np.float32)
    out = to_stereo_44k(stereo, TARGET_SR)
    assert out.shape == (2, TARGET_SR)


def test_more_than_two_channels_are_truncated():
    six = np.zeros((1000, 6), dtype=np.float32)
    out = to_stereo_44k(six, TARGET_SR)
    assert out.shape == (2, 1000)


def test_resample_changes_length_proportionally():
    src_sr = 22050
    data = np.zeros((src_sr, 2), dtype=np.float32)      # 1 秒
    out = to_stereo_44k(data, src_sr)
    assert out.shape == (2, TARGET_SR)                  # 重采样后仍是 1 秒


def test_sha256_matches_hashlib(tmp_path):
    p = tmp_path / "x.bin"
    p.write_bytes(b"hello audio")
    import hashlib
    assert sha256_of(p) == hashlib.sha256(b"hello audio").hexdigest()


@pytest.mark.parametrize("ext", [".mp3", ".m4a", ".flac", ".wav", ".ogg"])
def test_supported_extensions(ext):
    assert ext in SUPPORTED_EXT

def test_long_audio_limit_rejects_before_decoding(tmp_path, monkeypatch):
    """超过 2 小时在解码前就拒绝（避免把几 GB 音频读进内存）。"""
    import soundfile as sf
    from app.io import importer
    from app.io.ffmpeg import MediaInfo

    src = tmp_path / "long.wav"
    sf.write(str(src), np.zeros((1000, 2), np.float32), 44100, subtype="PCM_16")

    monkeypatch.setattr(importer, "probe",
                        lambda path, *a, **k: MediaInfo(path=Path(path), duration_s=8000.0,
                                                  sample_rate=44100, channels=2,
                                                  codec="pcm_s16le"))
    with pytest.raises(ValueError) as exc:
        importer.import_audio(src, tmp_path / "proj")
    assert "2 小时" in str(exc.value)
    assert not (tmp_path / "proj").exists()          # 没有产生任何项目文件


def test_duration_helpers_ranges():
    from app.io.importer import duration_limit_error, long_audio_hint

    assert duration_limit_error(600) is None
    assert duration_limit_error(7_300) is not None
    assert long_audio_hint(600) is None
    hint = long_audio_hint(1_200)
    assert hint is not None and "20 分钟" in hint and "分离" in hint

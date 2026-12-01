"""导入的规格统一逻辑（不需要真实音频文件的部分）。"""
from __future__ import annotations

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

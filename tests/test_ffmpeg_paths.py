"""ffmpeg 路径解析：Windows 上不带 .exe 也要能找到内置二进制。"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.io import ffmpeg as mod

ROOT = Path(__file__).resolve().parents[1]
BUNDLED = ROOT / "vendor" / "ffmpeg" / mod.EXE


def test_extension_is_normalized_on_windows():
    """曾经的 bug：调用方传 "ffmpeg"，内置目录按无扩展名找不到。"""
    resolved = mod.find_binary("ffmpeg")
    if BUNDLED.exists():
        assert resolved is not None
        assert resolved.resolve() == BUNDLED.resolve()
    else:
        assert resolved is None or resolved.name.lower() in ("ffmpeg", "ffmpeg.exe")


def test_bundled_ffmpeg_and_ffprobe_are_detected():
    if not BUNDLED.exists():
        pytest.skip("内置 ffmpeg 未随仓库分发")
    assert mod.find_binary(mod.EXE).resolve() == BUNDLED.resolve()
    assert mod.find_binary("ffprobe") is not None


def test_unknown_binary_returns_none():
    assert mod.find_binary("definitely-not-a-real-binary-xyz") is None


def test_manual_path_directory_is_accepted(tmp_path, monkeypatch):
    # 内置目录不存在时才会走到手动路径
    monkeypatch.setattr(mod, "_project_root", lambda: tmp_path / "noroot")
    exe = tmp_path / "bin" / mod.EXE
    exe.parent.mkdir()
    exe.write_bytes(b"stub")
    assert mod.find_binary("ffmpeg", str(exe.parent)).resolve() == exe.resolve()


def test_manual_path_file_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "_project_root", lambda: tmp_path / "noroot")
    exe = tmp_path / mod.EXE
    exe.write_bytes(b"stub")
    assert mod.find_binary("ffmpeg", str(exe)).resolve() == exe.resolve()


def test_probe_timeout_is_reported_as_value_error(tmp_path, monkeypatch):
    """ffprobe 卡住时不能把导入永久挂住。"""
    import subprocess

    probe = tmp_path / "ffprobe.exe"
    probe.write_bytes(b"stub")
    monkeypatch.setattr(mod, "find_binary", lambda *args, **kwargs: probe)

    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=1)

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(ValueError) as excinfo:
        mod.probe(tmp_path / "song.wav")
    assert "超时" in str(excinfo.value)


def test_decode_timeout_is_reported_as_value_error(tmp_path, monkeypatch):
    import subprocess

    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"stub")
    monkeypatch.setattr(mod, "find_ffmpeg", lambda *args, **kwargs: ffmpeg)

    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=1)

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(ValueError) as excinfo:
        mod.decode_to_wav(tmp_path / "song.mp3", tmp_path / "out.wav")
    assert "超时" in str(excinfo.value)

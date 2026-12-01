"""混音导出：求和结果、峰值归一化、取消清理、默认路径。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.core.mix_params import leaf_key, resolve_mix
from app.core.mixdown import (
    ExportCancelled,
    default_export_path,
    export_mix,
)
from app.project.schema import Project, SourceInfo, StemNode, TrackMix

NODE = "bs_roformer_sw6"
SR = 8000
FRAMES = SR * 2


def make_project(tmp_path: Path, levels: dict[str, float]) -> tuple[Project, Path]:
    """在 tmp 项目目录里写出指定电平的 6 轨（这里只用其中几轨）。"""
    (tmp_path / "stems").mkdir(parents=True, exist_ok=True)
    files = {}
    for name, level in levels.items():
        rel = f"stems/{name}.wav"
        sf.write(str(tmp_path / rel), np.full((FRAMES, 2), level, np.float32), SR,
                 subtype="FLOAT")
        files[name] = rel
    project = Project(
        name="Song",
        source=SourceInfo(path="original/song.mp3", sha256="0" * 64,
                          duration_s=FRAMES / SR, sample_rate=SR, channels=2),
        stems={NODE: StemNode(model_id=NODE, files=files)},
    )
    return project, tmp_path


def test_export_wav24_sums_stems(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.3, "bass": 0.2})
    out = tmp_path / "exports" / "mix.wav"
    result = export_mix(resolve_mix(project, pdir), out, "wav24")

    assert result.path == out and out.exists()
    data, sr = sf.read(str(out), dtype="float32")
    assert sr == SR and data.shape == (FRAMES, 2)
    assert np.allclose(data, 0.5, atol=1e-4)
    assert result.applied_scale == 1.0
    assert result.duration_s == pytest.approx(FRAMES / SR)


def test_export_uses_current_mute_and_gain(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.4, "bass": 0.4})
    project.mix.tracks[leaf_key(NODE, "bass")] = TrackMix(gain_db=-6.0)
    project.mix.tracks[leaf_key(NODE, "vocals")] = TrackMix(muted=True)
    out = tmp_path / "mix.wav"
    result = export_mix(resolve_mix(project, pdir), out, "wav16")

    data, _ = sf.read(str(out), dtype="float32")
    assert np.allclose(data, 0.4 * 10 ** (-6 / 20), atol=1e-3)
    assert result.applied_scale == 1.0


def test_peak_normalization_attenuates_only_when_clipping(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.7, "bass": 0.5})
    out = tmp_path / "mix.wav"
    result = export_mix(resolve_mix(project, pdir), out, "wav24", normalize_peak=True)

    data, _ = sf.read(str(out), dtype="float32")
    peak = float(np.abs(data).max())
    assert 0.98 <= peak <= 0.995
    assert result.applied_scale == pytest.approx(0.99 / 1.2, rel=1e-3)


def test_no_normalization_clips_instead_of_attenuating(tmp_path):
    """关掉防削波时，整数格式直接削顶（这是用户显式选择的后果）。"""
    project, pdir = make_project(tmp_path, {"vocals": 0.7, "bass": 0.5})
    out = tmp_path / "mix.wav"
    result = export_mix(resolve_mix(project, pdir), out, "wav24", normalize_peak=False)
    data, _ = sf.read(str(out), dtype="float32")
    assert float(np.abs(data).max()) == pytest.approx(1.0, abs=1e-3)
    assert result.applied_scale == 1.0
    assert result.peak_dbfs > 0.0          # 混音本身就超了 0 dBFS，报告里如实反映


def test_cancel_leaves_no_partial_files(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.3, "bass": 0.3})
    out = tmp_path / "exports" / "mix.wav"
    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    with pytest.raises(ExportCancelled):
        export_mix(resolve_mix(project, pdir), out, "wav24", cancelled=cancelled)
    assert not out.exists()
    leftovers = list((tmp_path / "exports").glob("*")) if (tmp_path / "exports").exists() else []
    assert leftovers == []


def test_progress_is_monotonic_and_complete(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.3})
    values: list[float] = []
    export_mix(resolve_mix(project, pdir), tmp_path / "mix.flac", "flac",
               progress=lambda f, _m: values.append(f))
    assert values and values[-1] == pytest.approx(1.0)
    assert all(b >= a - 1e-9 for a, b in zip(values, values[1:]))


def test_default_export_path_uses_exports_dir_and_timestamp(tmp_path):
    p = default_export_path(tmp_path, "我的歌 / 01", "flac",
                            when=__import__("datetime").datetime(2026, 12, 1, 9, 5, 7))
    assert p.parent == tmp_path / "exports"
    assert p.name == "我的歌  01_mix_20261201-090507.flac"


def test_mp3_without_ffmpeg_is_rejected(tmp_path):
    project, pdir = make_project(tmp_path, {"vocals": 0.3})
    from app.core.mixdown import ExportFailed
    with pytest.raises(ExportFailed):
        export_mix(resolve_mix(project, pdir), tmp_path / "mix.mp3", "mp3", ffmpeg=None)

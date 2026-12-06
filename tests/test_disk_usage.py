"""磁盘占用统计：节点目录、原始音频、导出与总计。"""
from __future__ import annotations

import numpy as np
import soundfile as sf

from app.core.disk_usage import dir_size, project_usage, total_usage
from app.project.schema import Project, SourceInfo, StemNode

SR = 8000


def write(path, frames: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.full((frames, 2), 0.1, np.float32), SR, subtype="PCM_16")


def test_dir_size_counts_files(tmp_path):
    write(tmp_path / "a.wav")
    write(tmp_path / "sub" / "b.wav")
    size, files = dir_size(tmp_path)
    assert files == 2 and size > 0
    assert dir_size(tmp_path / "missing") == (0, 0)


def test_project_usage_breakdown(tmp_path):
    write(tmp_path / "original" / "song.wav")
    write(tmp_path / "stems" / "bs_roformer_sw6" / "vocals.flac")
    write(tmp_path / "stems" / "bs_roformer_sw6" / "drums.flac")
    write(tmp_path / "stems" / "drumsep" / "kick.flac")
    write(tmp_path / "exports" / "mix.wav")
    (tmp_path / "project.json").write_text("{}", encoding="utf-8")

    child = StemNode(model_id="drumsep", parent="bs_roformer_sw6", parent_stem="drums",
                     files={"kick": "stems/drumsep/kick.flac"})
    parent = StemNode(model_id="bs_roformer_sw6",
                      files={"vocals": "stems/bs_roformer_sw6/vocals.flac",
                             "drums": "stems/bs_roformer_sw6/drums.flac"},
                      children={"bs_roformer_sw6__drumsep": child})
    project = Project(name="S", source=SourceInfo(
        path="original/song.wav", sha256="0" * 64, duration_s=1.0,
        sample_rate=SR, channels=2), stems={"bs_roformer_sw6": parent})

    items = project_usage(project, tmp_path)
    kinds = {i.kind for i in items}
    assert kinds >= {"node", "original", "exports"}

    node_labels = [i.label for i in items if i.kind == "node"]
    assert any("bs_roformer_sw6" in label and "2 轨" in label for label in node_labels)
    assert any("drumsep" in label and "1 轨" in label for label in node_labels)

    by_key = {i.key: i for i in items}
    assert by_key["bs_roformer_sw6"].removable is True
    assert by_key["exports"].removable is True
    assert by_key["original"].removable is False
    assert total_usage(items) >= sum(by_key[k].size_bytes
                                     for k in ("bs_roformer_sw6", "exports"))


def test_usage_sorted_by_size(tmp_path):
    write(tmp_path / "stems" / "big" / "a.flac", frames=SR * 4)
    write(tmp_path / "stems" / "small" / "b.flac", frames=SR // 4)
    project = Project(name="S", source=SourceInfo(
        path="x", sha256="0" * 64, duration_s=1.0, sample_rate=SR, channels=2),
        stems={"big": StemNode(model_id="big", files={"a": "stems/big/a.flac"}),
               "small": StemNode(model_id="small", files={"b": "stems/small/b.flac"})})
    items = [i for i in project_usage(project, tmp_path) if i.kind == "node"]
    assert [i.key for i in items] == ["big", "small"]


def test_other_row_does_not_double_count_files(tmp_path):
    """「其他」那一行的文件数应该是剩余量，不是全项目总数。"""
    write(tmp_path / "stems" / "a.flac")
    write(tmp_path / "exports" / "mix.wav")
    (tmp_path / "project.json").write_text("{}", encoding="utf-8")
    project = Project(name="S", source=SourceInfo(
        path="x", sha256="0" * 64, duration_s=1.0, sample_rate=SR, channels=2),
        stems={"a": StemNode(model_id="a", files={"a": "stems/a.flac"})})
    items = project_usage(project, tmp_path)
    other = next(i for i in items if i.kind == "other")
    counted = sum(i.files for i in items if i.kind != "other")
    total_files = dir_size(tmp_path)[1]
    assert other.files == max(0, total_files - counted)
    assert other.files < total_files

"""项目存取：创建、保存、重载、备份恢复。"""
from __future__ import annotations

import json

import pytest

from app.project.project_store import ProjectError, ProjectStore, safe_dir_name
from app.project.schema import SCHEMA_VERSION, SourceInfo, StemNode, TrackMix


def make_source() -> SourceInfo:
    return SourceInfo(path="original/song.mp3", sha256="0" * 64, duration_s=214.3,
                      sample_rate=44100, channels=2, codec="mp3")


def test_create_makes_self_contained_dir(tmp_path):
    store, project = ProjectStore.create(tmp_path, "MySong", make_source())
    assert store.dir == tmp_path / "MySong"
    for sub in ("original", "stems", "cache", "exports"):
        assert (store.dir / sub).is_dir()
    assert store.path.exists()
    assert project.name == "MySong"


def test_create_refuses_existing_nonempty(tmp_path):
    (tmp_path / "dup").mkdir()
    (tmp_path / "dup" / "x").write_text("x")
    with pytest.raises(ProjectError):
        ProjectStore.create(tmp_path, "dup", make_source())


def test_reimport_same_name_clears_stale_stems(tmp_path):
    """同名重新导入：旧分轨与缓存要被清掉，用户文件（original/exports）不能动。"""
    store, _project = ProjectStore.create(tmp_path, "Song", make_source())
    (store.dir / "stems" / "old").mkdir(parents=True)
    (store.dir / "stems" / "old" / "vocals.flac").write_bytes(b"x" * 32)
    (store.dir / "cache" / "peaks.npz").write_bytes(b"x")
    (store.dir / "exports" / "mix.wav").write_bytes(b"x")
    (store.dir / "original" / "song.mp3").write_bytes(b"x")

    store2, _project2 = ProjectStore.create(tmp_path, "Song", make_source(),
                                            overwrite=True)
    assert store2.dir == store.dir
    assert not any((store.dir / "stems").rglob("*.flac"))
    assert not any((store.dir / "cache").iterdir())
    assert (store.dir / "exports" / "mix.wav").exists()
    assert (store.dir / "original" / "song.mp3").exists()


def test_save_load_roundtrip(tmp_path):
    store, project = ProjectStore.create(tmp_path, "Song", make_source())
    project.mix.tracks["vocals"] = TrackMix(gain_db=-6.0, muted=True)
    project.stems["bs_roformer_sw6"] = StemNode(
        model_id="bs_roformer_sw6", files={"vocals": "stems/vocals.wav"})
    store.save(project)

    reloaded = store.load()
    assert reloaded.mix.tracks["vocals"].gain_db == -6.0
    assert reloaded.mix.tracks["vocals"].muted is True
    assert reloaded.stems["bs_roformer_sw6"].files["vocals"] == "stems/vocals.wav"


def test_second_save_creates_backup(tmp_path):
    store, project = ProjectStore.create(tmp_path, "Song", make_source())
    store.save(project)
    assert store.backup.exists()


def test_recovers_from_corrupt_main_file(tmp_path):
    store, project = ProjectStore.create(tmp_path, "Song", make_source())
    project.mix.tracks["drums"] = TrackMix(gain_db=1.5)
    store.save(project)          # 此时 .bak 里是上一版
    store.save(project)          # 再存一次，.bak = 含 drums 的版本

    store.path.write_text("{ corrupted", encoding="utf-8")
    recovered = store.load()
    assert recovered.name == "Song"
    assert "drums" in recovered.mix.tracks


def test_load_raises_when_both_broken(tmp_path):
    store, _ = ProjectStore.create(tmp_path, "Song", make_source())
    store.path.write_text("{ broken", encoding="utf-8")
    if store.backup.exists():
        store.backup.write_text("{ broken", encoding="utf-8")
    with pytest.raises(ProjectError):
        store.load()


def test_relative_paths_stay_inside_project(tmp_path):
    store, _ = ProjectStore.create(tmp_path, "Song", make_source())
    inner = store.dir / "stems" / "vocals.wav"
    inner.write_bytes(b"\0")
    assert store.rel(inner) == "stems/vocals.wav"
    assert store.abspath("stems/vocals.wav") == inner


def test_project_json_is_valid_json(tmp_path):
    store, project = ProjectStore.create(tmp_path, "Song", make_source())
    data = json.loads(store.path.read_text(encoding="utf-8"))
    assert data["version"] == SCHEMA_VERSION
    assert data["source"]["sample_rate"] == 44100


@pytest.mark.parametrize("name,expected", [
    ("正常名字", "正常名字"),
    ("a/b\\c:d", "a_b_c_d"),
    ("  .  ", "未命名项目"),
])
def test_safe_dir_name(name, expected):
    assert safe_dir_name(name) == expected

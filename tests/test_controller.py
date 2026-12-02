"""控制器：打开项目、混音状态变更、最近项目、保存。"""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from app.controller import AppController
from app.core.mix_params import leaf_key
from app.project.project_store import ProjectStore
from app.project.schema import SourceInfo, StemNode, TrackMix
from app.settings import Settings, SettingsStore

NODE = "bs_roformer_sw6"
SR = 8000



def make_project(root, name: str = "Song") -> ProjectStore:
    source = SourceInfo(path="original/song.mp3", sha256="0" * 64, duration_s=1.0,
                        sample_rate=SR, channels=2)
    store, project = ProjectStore.create(root, name, source)
    (store.dir / "stems").mkdir(exist_ok=True)
    files = {}
    for stem in ("vocals", "drums"):
        rel = f"stems/{NODE}/{stem}.wav"
        (store.dir / "stems" / NODE).mkdir(parents=True, exist_ok=True)
        sf.write(str(store.dir / rel),
                 np.full((SR, 2), 0.2, np.float32), SR, subtype="PCM_24")
        files[stem] = rel
    project.stems[NODE] = StemNode(model_id=NODE, files=files)
    store.save(project)
    return store


def make_controller(tmp_path) -> AppController:
    app_dir = tmp_path / "app"
    store = SettingsStore(app_dir=app_dir)
    settings = store.load()
    (app_dir / "projects").mkdir(parents=True, exist_ok=True)
    return AppController(store, settings)


def test_open_project_resolves_six_like_tracks(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    assert controller.open_project(project_store.dir) is True

    mix = controller.resolved_mix()
    assert mix is not None
    assert {t.spec.stem_key for t in mix.tracks} == {"vocals", "drums"}
    assert all(t.audible for t in mix.tracks)
    controller.shutdown()


def test_set_track_mix_updates_resolution_and_project(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)

    key = leaf_key(NODE, "drums")
    controller.set_track_mix(key, gain_db=-6.0)
    controller.set_track_mix(key, muted=True)

    mix = controller.resolved_mix()
    drums = mix.track(key)
    assert drums.gain_db == pytest.approx(-6.0) and drums.audible is False
    assert controller.project.mix.tracks[key].muted is True

    controller.set_track_mix(leaf_key(NODE, "vocals"), soloed=True)
    mix = controller.resolved_mix()
    assert [t.spec.stem_key for t in mix.audible_tracks] == ["vocals"]

    controller.save_project()
    reloaded = ProjectStore(project_store.dir).load()
    assert reloaded.mix.tracks[key].muted is True
    controller.shutdown()


def test_recent_projects_skips_missing_dirs(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects", "A")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)

    missing = tmp_path / "projects" / "gone"
    controller.settings.recent_projects.insert(0, str(missing))
    recents = controller.recent_projects()
    assert recents == [project_store.dir]
    controller.shutdown()


def test_import_then_mix_defaults(tmp_path, qapp):
    """导入后混音状态为默认值，且最近项目已记录。"""
    audio = tmp_path / "song.wav"
    t = np.arange(SR) / SR
    sf.write(str(audio), np.stack([0.3 * np.sin(2 * np.pi * 220 * t)] * 2, axis=1),
             SR, subtype="PCM_24")
    controller = make_controller(tmp_path)
    assert controller.import_file(audio) is True
    assert controller.project is not None
    assert controller.project.mix.tracks == {}
    assert controller.project_store.dir in [p for p in controller.recent_projects()]
    assert (controller.project_store.dir / "original" / "normalized.wav").exists()
    controller.shutdown()


def test_master_gain_updates_settings_and_mixer(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    controller.set_master_db(-3.0)
    assert controller.settings.master_volume_db == -3.0
    assert controller.engine.mixer is not None
    assert controller.engine.mixer.master_db == -3.0
    controller.shutdown()


def test_play_without_stems_is_rejected(tmp_path, qapp):
    """没有音轨时按播放：报错而不是崩溃。"""
    controller = make_controller(tmp_path)
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    controller.play()
    assert errors and "分离" in errors[0]
    controller.shutdown()

def test_drum_expansion_creates_child_node(tmp_path, qapp):
    """鼓组细分完成后：drums 变组，子轨替换它参与混音。"""
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    assert controller.expandable_drum_parent() == NODE

    kick = project_store.dir / "stems" / "drumsep_htdemucs" / "kick.flac"
    kick.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(kick), np.full((SR, 2), 0.1, np.float32), SR, subtype="PCM_24")
    controller._on_drums_separated({"kick": kick}, kick.parent, NODE)

    child_key = f"{NODE}__drumsep_htdemucs"
    child = controller.project.stems[NODE].children[child_key]
    assert child.parent == NODE and child.parent_stem == "drums"
    assert controller.expandable_drum_parent() is None      # 已细分过

    mix = controller.resolved_mix()
    keys = [t.key for t in mix.tracks]
    assert leaf_key(NODE, "drums") not in keys
    assert leaf_key("bs_roformer_sw6__drumsep_htdemucs", "kick") in keys
    assert leaf_key(NODE, "vocals") in keys

    # 重新打开后结构仍在
    controller2 = make_controller(tmp_path)
    controller2.open_project(project_store.dir)
    assert child_key in controller2.project.stems[NODE].children
    controller.shutdown()
    controller2.shutdown()


def test_drum_separation_requires_parent_stem(tmp_path, qapp):
    controller = make_controller(tmp_path)
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    assert controller.start_drum_separation() is False
    assert errors and "鼓轨" in errors[0]
    controller.shutdown()

def test_usage_report_lists_nodes(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    items = controller.usage_report()
    nodes = [i for i in items if i.kind == "node"]
    assert nodes and nodes[0].key == NODE
    assert nodes[0].removable is True
    controller.shutdown()


def test_remove_drum_child_restores_parent_stem(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)

    kick = project_store.dir / "stems" / "drumsep_htdemucs" / "kick.flac"
    kick.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(kick), np.full((SR, 2), 0.1, np.float32), SR, subtype="PCM_24")
    controller._on_drums_separated({"kick": kick}, kick.parent, NODE)
    mix = controller.resolved_mix()
    assert leaf_key(NODE, "drums") not in [t.key for t in mix.tracks]

    child_key = f"{NODE}__drumsep_htdemucs"
    assert controller.remove_separation_node(child_key) is True

    mix = controller.resolved_mix()
    assert leaf_key(NODE, "drums") in [t.key for t in mix.tracks]   # 原鼓轨回来了
    assert child_key not in controller.project.stems[NODE].children
    assert not kick.exists()                                        # 文件已删
    controller.shutdown()


def test_remove_top_level_node_clears_mix(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    stem_dir = project_store.dir / "stems"

    assert controller.remove_separation_node(NODE) is True
    assert controller.project.stems == {}
    assert controller.resolved_mix().tracks == ()
    assert not stem_dir.exists() or not any(stem_dir.iterdir())
    assert controller.engine.mix is None

    reloaded = make_controller(tmp_path)
    reloaded.open_project(project_store.dir)
    assert reloaded.project.stems == {}
    controller.shutdown()
    reloaded.shutdown()


def test_remove_unknown_node_reports_error(tmp_path, qapp):
    controller = make_controller(tmp_path)
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    assert controller.remove_separation_node("nope") is False
    assert errors
    controller.shutdown()


def test_clear_exports_removes_files(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    exports = project_store.dir / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    (exports / "a.wav").write_bytes(b"x" * 1024)

    assert controller.clear_exports() is True
    assert exports.exists() and not any(exports.iterdir())
    assert controller.clear_exports() is False        # 已经空了
    controller.shutdown()

def test_waveform_cache_row_and_clear(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    cache = project_store.dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "stem-1-2-120.v1.npz").write_bytes(b"x" * 2048)

    items = {i.key: i for i in controller.usage_report()}
    assert "cache" in items
    assert items["cache"].removable is True
    assert items["cache"].size_bytes >= 2048

    assert controller.clear_cache() is True
    assert not any(cache.iterdir())
    assert controller.clear_cache() is False
    controller.shutdown()


# ---------- 最近项目：删除 / 只移出列表 ----------

def test_delete_project_removes_folder_and_recent_entry(tmp_path, qapp):
    """删除项目：整目录（含分轨）消失，最近列表同步清掉，内存状态回到空。"""
    project_store = make_project(tmp_path / "projects", "A")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    assert (project_store.dir / "stems" / NODE / "vocals.wav").exists()

    assert controller.delete_project(project_store.dir) is True
    assert not project_store.dir.exists()
    assert controller.project is None
    assert controller.project_store is None
    assert str(project_store.dir) not in controller.settings.recent_projects
    controller.shutdown()


def test_delete_current_project_emits_empty_state(tmp_path, qapp):
    """删除当前项目时发出 projectChanged(None)/mixChanged(None)，界面可回空态。"""
    project_store = make_project(tmp_path / "projects", "A")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    signals: list = []
    controller.projectChanged.connect(signals.append)

    assert controller.delete_project(project_store.dir) is True
    assert signals == [None]
    controller.shutdown()


def test_delete_project_rejects_folder_without_project_json(tmp_path, qapp):
    """防误删：没有 project.json 的目录一律拒绝，且目录必须原样保留。"""
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "keep.txt").write_text("keep", encoding="utf-8")
    controller = make_controller(tmp_path)
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)

    assert controller.delete_project(plain) is False
    assert plain.exists() and (plain / "keep.txt").exists()
    assert errors and "project.json" in errors[0]
    controller.shutdown()


def test_forget_recent_keeps_files_on_disk(tmp_path, qapp):
    """从最近列表移除：只改列表，不删文件；重复移除返回 False。"""
    project_store = make_project(tmp_path / "projects", "A")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)

    assert controller.forget_recent(project_store.dir) is True
    assert project_store.dir.exists()
    assert (project_store.dir / "project.json").exists()
    assert controller.forget_recent(project_store.dir) is False
    controller.shutdown()

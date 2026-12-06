"""设置读写与容错测试。"""
from __future__ import annotations

import json

from app.settings import Settings, SettingsStore


def test_roundtrip(tmp_path):
    store = SettingsStore(app_dir=tmp_path)
    s = Settings(device="cuda", master_volume_db=-3.5, peak_normalize=False,
                 recent_projects=["a", "b"])
    store.save(s)
    assert store.load() == s


def test_missing_file_returns_defaults(tmp_path):
    assert SettingsStore(app_dir=tmp_path).load() == Settings()


def test_corrupt_file_returns_defaults(tmp_path):
    store = SettingsStore(app_dir=tmp_path)
    store.path.write_text("{ not json", encoding="utf-8")
    assert store.load() == Settings()


def test_unknown_fields_ignored(tmp_path):
    """旧版本文件里多出来的字段不能让加载失败。"""
    store = SettingsStore(app_dir=tmp_path)
    store.app_dir.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"device": "cpu", "future_field": 1}), encoding="utf-8")
    s = store.load()
    assert s.device == "cpu"


def test_atomic_write_leaves_no_tmp(tmp_path):
    store = SettingsStore(app_dir=tmp_path)
    store.save(Settings())
    assert not list(tmp_path.glob("*.tmp"))


def test_models_path_defaults_under_app_dir(tmp_path):
    s = Settings()
    assert s.models_path(tmp_path) == tmp_path / "models"
    s2 = Settings(models_dir=str(tmp_path / "custom"))
    assert s2.models_path(tmp_path) == tmp_path / "custom"


def test_animations_defaults_on_and_roundtrips(tmp_path):
    assert Settings().animations is True
    store = SettingsStore(app_dir=tmp_path)
    store.save(Settings(animations=False))
    assert store.load().animations is False


def test_old_settings_without_animations_default_to_on(tmp_path):
    store = SettingsStore(app_dir=tmp_path)
    store.app_dir.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps({"device": "cpu"}), encoding="utf-8")
    assert store.load().animations is True


def test_settings_dialog_edits_animations(qapp):
    from app.ui.settings_dialog import SettingsDialog

    dialog = SettingsDialog(Settings(animations=False))
    assert dialog.animations_check.isChecked() is False
    dialog.animations_check.setChecked(True)
    assert dialog.updated_settings().animations is True
    dialog.close()

def test_resolve_app_dir_prefers_writable(tmp_path):
    from app.settings import resolve_app_dir
    path, fallback = resolve_app_dir(tmp_path / "data")
    assert path == tmp_path / "data" and fallback is False


def test_resolve_app_dir_falls_back_when_blocked(tmp_path):
    from app.settings import fallback_app_dir, resolve_app_dir
    blocker = tmp_path / "blocked"
    blocker.write_text("x", encoding="utf-8")     # 同名文件 → mkdir 必然失败
    path, fallback = resolve_app_dir(blocker / "data")
    assert fallback is True
    assert path == fallback_app_dir()

"""未分离时的"原始音频预览"：波形、播放、导出禁用，以及空状态按钮的接线。"""
from __future__ import annotations

import numpy as np
import soundfile as sf

from app.controller import AppController
from app.core.mix_params import SOURCE_KEY, resolve_mix
from app.project.project_store import ProjectStore
from app.project.schema import SourceInfo
from app.settings import SettingsStore
from app.ui.main_window import MainWindow
from app.ui.track_panel import TrackPanel

SR = 8000


def make_preview_project(root, name: str = "Song", seconds: float = 1.0) -> ProjectStore:
    """只有源文件、没有 stems 的项目（等价于"刚导入、还没分离"）。"""
    source = SourceInfo(path="original/song.wav", sha256="0" * 64,
                        duration_s=seconds, sample_rate=SR, channels=2)
    store, project = ProjectStore.create(root, name, source)
    (store.dir / "original").mkdir(parents=True, exist_ok=True)
    normalized = store.dir / "original" / "normalized.wav"
    sf.write(str(normalized), np.zeros((int(SR * seconds), 2), np.float32),
             SR, subtype="FLOAT")
    store.save(project)
    return store


def make_controller(tmp_path) -> AppController:
    app_dir = tmp_path / "app"
    store = SettingsStore(app_dir=app_dir)
    (app_dir / "projects").mkdir(parents=True, exist_ok=True)
    return AppController(store, store.load())


def test_resolve_mix_falls_back_to_source_track(tmp_path):
    project_store = make_preview_project(tmp_path / "projects")
    project = project_store.load()

    mix = resolve_mix(project, project_store.dir)
    assert len(mix.tracks) == 1
    track = mix.tracks[0]
    assert track.key == SOURCE_KEY
    assert track.label == "original"
    assert track.path.name == "normalized.wav"
    assert track.audible is True
    assert track.linear_gain == 1.0


def test_resolve_mix_empty_when_source_missing(tmp_path):
    project_store = make_preview_project(tmp_path / "projects")
    (project_store.dir / "original" / "normalized.wav").unlink()

    assert resolve_mix(project_store.load(), project_store.dir).tracks == ()


def test_controller_exposes_preview_but_blocks_export(tmp_path, qapp):
    project_store = make_preview_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    assert controller.open_project(project_store.dir) is True
    try:
        mix = controller.resolved_mix()
        assert [t.key for t in mix.tracks] == [SOURCE_KEY]
        assert controller.engine.mix is not None       # 预览轨已装进播放引擎
        assert controller.can_export() is False        # 未分离不允许导出
        assert controller.start_export(tmp_path / "x.wav", "wav24", True) is False
    finally:
        controller.shutdown()


def test_window_shows_preview_row_and_disables_export(tmp_path, qapp):
    project_store = make_preview_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.mark_selfcheck_done()      # 否则 1.6 s 后弹首次自检模态框，测试会挂
    controller.open_project(project_store.dir)
    window = MainWindow(controller.settings, controller)
    try:
        assert SOURCE_KEY in window.track_panel.rows
        assert window.act_export.isEnabled() is False
        assert window.act_separate.isEnabled() is True
    finally:
        window.close()
        controller.shutdown()


def test_empty_state_button_emits_import_request(qapp):
    panel = TrackPanel()
    received = []
    panel.importRequested.connect(lambda: received.append(True))
    panel.empty_state.import_btn.click()
    assert received == [True]


def test_progress_percent_label_tracks_value(qapp):
    from app.settings import Settings

    window = MainWindow(Settings(), None)
    try:
        window._on_busy(True)
        window._on_progress(0.42, "分离中… 42%")
        assert window.progress.value() == 42
        assert window.progress_pct.text() == "42%"
        assert not window.progress_pct.isHidden()      # 窗口未 show，只能用 isHidden 判断
        window._on_busy(False)
        assert window.progress_pct.isHidden()
    finally:
        window.close()

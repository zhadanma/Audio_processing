"""EQ 界面：行尾芯片、手风琴展开、曲线交互，以及控制器/窗口接线。"""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent

from app.controller import AppController
from app.core.eq import EqParams, with_band
from app.core.mix_params import SOURCE_KEY, leaf_key
from app.project.project_store import ProjectStore
from app.project.schema import SourceInfo, StemNode
from app.settings import SettingsStore
from app.ui.eq_curve import EqCurve
from app.ui.main_window import MainWindow
from app.ui.track_panel import RowSpec, TrackPanel

NODE = "bs_roformer_sw6"
SR = 8000
VOCALS = leaf_key(NODE, "vocals")
DRUMS = leaf_key(NODE, "drums")


def boosted(index: int = 0, gain_db: float = 6.0) -> EqParams:
    return with_band(EqParams(), index, gain_db=gain_db)


def two_rows() -> list[RowSpec]:
    return [RowSpec(key=VOCALS, label="人声", eq=EqParams()),
            RowSpec(key=DRUMS, label="鼓", eq=EqParams())]


def panel_with(rows: list[RowSpec] | None = None, **kwargs) -> TrackPanel:
    panel = TrackPanel()
    panel.set_rows(two_rows() if rows is None else rows, **kwargs)
    return panel


def press(widget, x: float, y: float) -> None:
    widget.mousePressEvent(QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier))


def move(widget, x: float, y: float) -> None:
    widget.mouseMoveEvent(QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier))


def double_click(widget, x: float, y: float) -> None:
    widget.mouseDoubleClickEvent(QMouseEvent(
        QEvent.Type.MouseButtonDblClick, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier))


def wheel(widget, x: float, y: float, delta: int = 120) -> None:
    widget.wheelEvent(QWheelEvent(
        QPointF(x, y), QPointF(x, y), QPoint(0, 0), QPoint(0, delta),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase, False))


# ---------------------------------------------------------------- 行内展开 ----

def test_leaf_row_shows_eq_chip_group_does_not(qapp):
    panel = panel_with([
        RowSpec(key=NODE, label="鼓（细分）", is_group=True),
        RowSpec(key=DRUMS, label="鼓", depth=1, eq=EqParams()),
    ])
    assert panel.rows[NODE].eq_btn.isHidden()
    assert not panel.rows[DRUMS].eq_btn.isHidden()


def test_preview_rows_hide_eq_chip(qapp):
    panel = panel_with([RowSpec(key=SOURCE_KEY, label="原始音频", eq=None)],
                       preview=True)
    assert panel.rows[SOURCE_KEY].eq_btn.isHidden()


def test_eq_chip_opens_editor_right_under_its_row(qapp):
    panel = panel_with()
    panel.rows[DRUMS].eq_btn.click()
    editor = panel.eq_editor
    assert panel.expanded_eq == DRUMS
    assert editor is not None and not editor.isHidden()
    assert panel.list_layout.indexOf(editor) == panel.list_layout.indexOf(
        panel.rows[DRUMS]) + 1
    assert panel.rows[DRUMS].eq_btn.property("expanded") == "true"
    assert panel.rows[VOCALS].eq_btn.property("expanded") == "false"


def test_accordion_moves_the_single_editor(qapp):
    panel = panel_with()
    panel.rows[VOCALS].eq_btn.click()
    panel.rows[DRUMS].eq_btn.click()
    assert panel.expanded_eq == DRUMS
    assert panel.eq_editor.key == DRUMS
    assert panel.list_layout.indexOf(panel.eq_editor) == panel.list_layout.indexOf(
        panel.rows[DRUMS]) + 1


def test_second_click_collapses_the_editor(qapp):
    panel = panel_with()
    panel.rows[DRUMS].eq_btn.click()
    panel.rows[DRUMS].eq_btn.click()
    assert panel.expanded_eq is None
    assert panel.eq_editor.isHidden()


def test_switching_tracks_keeps_editor_params_separate(qapp):
    panel = panel_with([RowSpec(key=VOCALS, label="人声", eq=boosted(0, 9.0)),
                        RowSpec(key=DRUMS, label="鼓", eq=EqParams())])
    panel.rows[VOCALS].eq_btn.click()
    assert panel.eq_editor.params.bands[0].gain_db == pytest.approx(9.0)
    panel.rows[DRUMS].eq_btn.click()
    assert panel.eq_editor.params.is_flat


def test_editor_edits_are_forwarded_and_chip_follows(qapp):
    panel = panel_with()
    received: list[tuple[str, EqParams]] = []
    panel.eqChanged.connect(lambda key, params: received.append((key, params)))
    panel.rows[DRUMS].eq_btn.click()
    panel.eq_editor.gain_spin.setValue(6.0)

    assert received and received[-1][0] == DRUMS
    assert received[-1][1].bands[0].gain_db == pytest.approx(6.0)
    assert panel.rows[DRUMS].eq_btn.property("active") == "true"


def test_bypass_and_reset_buttons(qapp):
    panel = panel_with()
    panel.rows[DRUMS].eq_btn.click()
    editor = panel.eq_editor
    editor.gain_spin.setValue(-4.0)

    editor.bypass_btn.click()
    assert editor.params.enabled is False
    assert panel.rows[DRUMS].eq_btn.property("bypassed") == "true"

    editor.bypass_btn.click()
    assert editor.params.enabled is True
    editor.reset_btn.click()
    assert editor.params.is_flat
    assert editor.reset_btn.isEnabled() is False
    assert panel.rows[DRUMS].eq_btn.property("active") == "false"


def test_external_row_refresh_reaches_the_open_editor(qapp):
    panel = panel_with()
    panel.rows[DRUMS].eq_btn.click()
    panel.set_rows([RowSpec(key=VOCALS, label="人声", eq=EqParams()),
                    RowSpec(key=DRUMS, label="鼓", eq=boosted(1, -3.0))])
    assert panel.eq_editor.params.bands[1].gain_db == pytest.approx(-3.0)


def test_collapsing_a_group_hides_its_eq_editor(qapp):
    panel = panel_with([
        RowSpec(key=NODE, label="鼓（细分）", is_group=True),
        RowSpec(key=DRUMS, label="鼓", depth=1, ancestors=(NODE,), eq=EqParams()),
    ])
    panel.rows[DRUMS].eq_btn.click()
    assert panel.expanded_eq == DRUMS
    assert panel.rows[NODE].eq_btn.isHidden()    # 组行没有 EQ 芯片
    panel._on_toggle(NODE)                       # 收起组 → 子行与其编辑器一起藏
    assert panel.expanded_eq is None


# ---------------------------------------------------------------- 曲线控件 ----

def make_curve(params: EqParams | None = None) -> EqCurve:
    curve = EqCurve()
    curve.resize(340, 112)
    curve.set_bands((params or EqParams()).bands)
    return curve


def test_curve_drag_changes_frequency_and_gain():
    curve = make_curve()
    events: list[tuple[int, float, float, float]] = []
    curve.bandEdited.connect(lambda *args: events.append(args))
    start_x = curve._x_of(250.0)
    start_y = curve._y_of(0.0)
    press(curve, start_x, start_y)
    assert curve.selected == 1       # 250 Hz 是第 2 段（索引 1）的默认位置
    move(curve, curve._x_of(700.0), curve._y_of(-6.0))
    assert events
    index, freq, gain, _q = events[-1]
    assert index == 1
    assert freq > 250.0 and gain < -5.0


def test_curve_drag_is_clamped_to_band_range():
    curve = make_curve()
    events: list[tuple[int, float, float, float]] = []
    curve.bandEdited.connect(lambda *args: events.append(args))
    press(curve, curve._x_of(250.0), curve._y_of(0.0))
    move(curve, curve._x_of(18000.0), curve._y_of(0.0))
    assert events[-1][1] <= 2000.0             # 第 2 段最高 2 kHz


def test_curve_shift_drag_only_changes_gain():
    curve = make_curve()
    events: list[tuple[int, float, float, float]] = []
    curve.bandEdited.connect(lambda *args: events.append(args))
    press(curve, curve._x_of(250.0), curve._y_of(0.0))
    curve.mouseMoveEvent(QMouseEvent(
        QEvent.Type.MouseMove, QPointF(curve._x_of(700.0), curve._y_of(-6.0)),
        QPointF(0, 0), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier))
    _index, freq, gain, _q = events[-1]
    assert freq == pytest.approx(250.0)
    assert gain < -5.0


def test_curve_wheel_changes_q_of_hovered_node():
    curve = make_curve()
    events: list[tuple[int, float, float, float]] = []
    curve.bandEdited.connect(lambda *args: events.append(args))
    wheel(curve, curve._x_of(1000.0), curve._y_of(0.0), 120)
    assert events and events[-1][0] == 2
    assert events[-1][3] > 0.9


def test_curve_double_click_zeroes_gain():
    curve = make_curve(boosted(2, 6.0))
    events: list[tuple[int, float, float, float]] = []
    curve.bandEdited.connect(lambda *args: events.append(args))
    double_click(curve, curve._x_of(1000.0), curve._y_of(6.0))
    assert events[-1][2] == 0.0


def test_curve_keyboard_nudges_selected_band():
    curve = make_curve()
    curve.set_selected(2)
    curve.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up,
                                  Qt.KeyboardModifier.NoModifier))
    assert curve.bands()[2].gain_db == pytest.approx(0.1)
    curve.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right,
                                  Qt.KeyboardModifier.NoModifier))
    assert curve.bands()[2].freq_hz > 1000.0


def test_curve_click_on_empty_area_clears_selection():
    curve = make_curve()
    press(curve, 60.0, 10.0)
    assert curve.selected == -1


# ---------------------------------------------------------------- 接线 ----

def make_project(root) -> ProjectStore:
    source = SourceInfo(path="original/song.mp3", sha256="0" * 64, duration_s=1.0,
                        sample_rate=SR, channels=2)
    store, project = ProjectStore.create(root, "Song", source)
    files = {}
    for stem in ("vocals", "drums"):
        rel = f"stems/{NODE}/{stem}.wav"
        (store.dir / "stems" / NODE).mkdir(parents=True, exist_ok=True)
        sf.write(str(store.dir / rel), np.full((SR, 2), 0.2, np.float32),
                 SR, subtype="PCM_24")
        files[stem] = rel
    project.stems[NODE] = StemNode(model_id=NODE, files=files)
    store.save(project)
    return store


def make_controller(tmp_path) -> AppController:
    app_dir = tmp_path / "app"
    store = SettingsStore(app_dir=app_dir)
    (app_dir / "projects").mkdir(parents=True, exist_ok=True)
    return AppController(store, store.load())


def test_controller_pushes_eq_to_engine_and_project(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.open_project(project_store.dir)
    try:
        params = boosted(2, 6.0)
        controller.set_track_eq(DRUMS, params)

        assert controller.project.mix.tracks[DRUMS].eq.bands[2].gain_db == pytest.approx(6.0)
        assert controller.resolved_mix().track(DRUMS).eq.bands[2].gain_db == pytest.approx(6.0)
        index = next(i for i, t in enumerate(controller.engine.mixer.tracks)
                     if t.key == DRUMS)
        chain = controller.engine.mixer.eq_chain(index)
        assert chain is not None and chain.params.bands[2].gain_db == pytest.approx(6.0)

        controller.save_project()
        reloaded = project_store.load()
        assert reloaded.mix.tracks[DRUMS].eq.bands[2].gain_db == pytest.approx(6.0)
    finally:
        controller.shutdown()


def test_window_editor_reaches_the_controller(tmp_path, qapp):
    project_store = make_project(tmp_path / "projects")
    controller = make_controller(tmp_path)
    controller.mark_selfcheck_done()          # 否则 1.6 s 后弹首次自检模态框
    controller.open_project(project_store.dir)
    window = MainWindow(controller.settings, controller)
    try:
        panel = window.track_panel
        panel.rows[DRUMS].eq_btn.click()
        panel.eq_editor.gain_spin.setValue(5.0)
        stored = controller.project.mix.tracks[DRUMS].eq
        assert stored.bands[0].gain_db == pytest.approx(5.0)
        assert window.act_export.isEnabled()      # EQ 不影响导出可用性
        # 播放引擎拿到的是同一份参数（试听 = 导出）
        index = next(i for i, t in enumerate(controller.engine.mixer.tracks)
                     if t.key == DRUMS)
        assert controller.engine.mixer.eq_chain(index).params.bands[0].gain_db == 5.0
    finally:
        window.close()
        controller.shutdown()

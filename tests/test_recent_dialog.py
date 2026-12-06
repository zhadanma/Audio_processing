"""最近项目对话框：列表内容、删除/移除动作、菜单入口。"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QMessageBox

from app.controller import AppController
from app.settings import SettingsStore
from app.ui.main_window import MainWindow
from app.ui.recent_dialog import RecentProjectsDialog


def _extend_selection(dialog, row: int) -> None:
    """在已有选择上追加一行（selectRow 会清空之前的选择）。"""
    model = dialog.table.selectionModel()
    index = dialog.table.model().index(row, 0)
    model.select(index, QItemSelectionModel.SelectionFlag.Select
                 | QItemSelectionModel.SelectionFlag.Rows)


def _project(tmp_path: Path, name: str) -> Path:
    path = tmp_path / name
    path.mkdir()
    (path / "project.json").write_text("{}", encoding="utf-8")
    (path / "stems").mkdir()
    (path / "stems" / "vocals.flac").write_bytes(b"0" * 1024)
    return path


def _dialog(tmp_path, deleted=None, forgotten=None, current=None, paths=None):
    a = _project(tmp_path, "Alpha")
    b = _project(tmp_path, "Beta")
    gone = tmp_path / "Gone"
    deleted = deleted if deleted is not None else []
    forgotten = forgotten if forgotten is not None else []
    dialog = RecentProjectsDialog(
        paths_fn=lambda: paths if paths is not None else [a, b, gone],
        current_dir=current or a,
        delete_fn=lambda p: (deleted.append(p), True)[1],
        forget_fn=lambda p: (forgotten.append(p), True)[1],
        open_fn=lambda p: True,
    )
    return dialog, a, b, gone


def test_dialog_lists_projects_with_states(tmp_path, qapp):
    dialog, a, _b, _gone = _dialog(tmp_path)
    assert dialog.table.rowCount() == 3
    assert dialog.table.item(0, 0).text() == "Alpha（当前）"
    assert dialog.table.item(2, 0).text() == "Gone（已丢失）"
    assert dialog.table.item(2, 1).text() == "—"      # 丢失项目不统计体积
    dialog.close()


def test_dialog_delete_confirms_then_calls_back(tmp_path, qapp, monkeypatch):
    deleted: list[Path] = []
    dialog, a, b, _gone = _dialog(tmp_path, deleted=deleted)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes))
    dialog.table.selectRow(0)
    _extend_selection(dialog, 1)
    dialog._on_delete()
    assert a in deleted and b in deleted
    dialog.close()


def test_dialog_delete_cancelled_does_nothing(tmp_path, qapp, monkeypatch):
    deleted: list[Path] = []
    dialog, _a, _b, _gone = _dialog(tmp_path, deleted=deleted)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.No))
    dialog.table.selectRow(0)
    dialog._on_delete()
    assert deleted == []
    dialog.close()


def test_dialog_forget_removes_from_list_only(tmp_path, qapp):
    forgotten: list[Path] = []
    dialog, a, _b, _gone = _dialog(tmp_path, forgotten=forgotten)
    dialog.table.selectRow(0)
    dialog._on_forget()
    assert forgotten == [a]
    dialog.close()


def test_dialog_open_disabled_for_missing_project(tmp_path, qapp):
    dialog, _a, _b, _gone = _dialog(tmp_path)
    dialog.table.selectRow(2)          # 已丢失
    assert dialog.open_btn.isEnabled() is False
    dialog.table.selectRow(0)
    assert dialog.open_btn.isEnabled() is True
    dialog.close()


def test_recent_menu_has_manager_entry(tmp_path, qapp):
    store = SettingsStore(tmp_path / "app")
    settings = replace(store.load(), selfcheck_done=True)   # 避免首次自检弹窗
    controller = AppController(store, settings)
    controller.settings.recent_projects = [str(_project(tmp_path, "Alpha"))]
    window = MainWindow(settings, controller)
    try:
        window._fill_recent_menu()
        texts = [action.text() for action in window.recent_menu.actions()]
        assert "Alpha" in texts
        assert "管理最近项目…" in texts
    finally:
        window.close()
        controller.shutdown()


def test_window_resets_after_current_project_deleted(tmp_path, qapp):
    """删除当前项目后，窗口回到空状态（标题、轨道、按钮可用性）。"""
    from app.project.project_store import ProjectStore
    from app import APP_NAME
    from app.project.schema import SourceInfo

    store_dir, project = ProjectStore.create(
        tmp_path / "projects", "Alpha",
        SourceInfo(path="original/x.wav", sha256="0" * 64, duration_s=1.0,
                   sample_rate=8000, channels=2))
    store = SettingsStore(tmp_path / "app")
    settings = replace(store.load(), selfcheck_done=True)
    controller = AppController(store, settings)
    assert controller.open_project(store_dir.dir) is True
    window = MainWindow(settings, controller)
    try:
        assert "Alpha" in window.windowTitle()
        assert controller.delete_project(store_dir.dir) is True
        assert window.windowTitle() == APP_NAME
        assert window.track_panel.rows == {}
        assert window.act_separate.isEnabled() is False
        assert window.act_export.isEnabled() is False
    finally:
        window.close()
        controller.shutdown()


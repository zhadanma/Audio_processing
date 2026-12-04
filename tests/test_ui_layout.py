"""主窗口布局回归：功能按钮都在工具栏，同一个命令不在菜单里重复一份。

历史：顶部原本是"菜单栏 + 工具栏"两行，两边放了同样的 7 个命令；现在按钮只留在
工具栏，菜单只放没有按钮的命令（最近打开 / 磁盘占用 / 视图 / 设置 / 帮助）。
"""
from __future__ import annotations

from PySide6.QtWidgets import QMenu, QToolBar

from app.settings import Settings
from app.ui.main_window import MainWindow


def _build() -> MainWindow:
    return MainWindow(Settings(), None)


def _menu_actions(window: MainWindow) -> set:
    return {action for menu in window.menuBar().findChildren(QMenu)
            for action in menu.actions()}


def _toolbar_actions(window: MainWindow) -> set:
    return {action for bar in window.findChildren(QToolBar)
            for action in bar.actions() if action.text()}


def test_toolbar_has_every_function_button(qapp):
    window = _build()
    try:
        expected = {window.act_import, window.act_open, window.act_separate,
                    window.act_drums, window.act_cancel, window.act_save,
                    window.act_export}
        assert _toolbar_actions(window) == expected
    finally:
        window.close()


def test_no_command_appears_both_in_toolbar_and_menu(qapp):
    window = _build()
    try:
        assert _toolbar_actions(window) & _menu_actions(window) == set()
    finally:
        window.close()


def test_menu_still_reaches_commands_without_buttons(qapp):
    window = _build()
    try:
        menu_actions = _menu_actions(window)
        for action in (window.act_usage, window.act_selfcheck, window.act_models,
                       window.act_settings, window.act_about, window.act_quit,
                       window.act_zoom_fit):
            assert action in menu_actions, f"{action.text()} 没有出现在任何菜单里"
    finally:
        window.close()


def test_device_and_progress_live_in_status_bar(qapp):
    window = _build()
    try:
        bar = window.statusBar()
        assert window.device_combo.parent() is bar
        assert window.progress.parent() is bar
        assert window.progress.isHidden()          # 空闲时不占地方
    finally:
        window.close()


def test_separate_is_the_primary_toolbar_action(qapp):
    window = _build()
    try:
        button = window.toolbar.widgetForAction(window.act_separate)
        assert button is not None
        assert button.objectName() == "primaryAction"
    finally:
        window.close()


def test_entrance_is_skipped_when_system_disables_animations(qapp, monkeypatch):
    from app.ui import motion

    monkeypatch.setattr(motion, "animations_enabled", lambda: False)
    window = _build()
    try:
        window.play_entrance()
        assert window.windowOpacity() == 1.0
        assert window.waveform.graphicsEffect() is None
    finally:
        window.close()

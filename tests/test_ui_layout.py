"""主窗口布局回归：顶部只能有一行（菜单栏），命令不得重复成工具栏。

之前顶部是"菜单栏 + 工具栏"两行，工具栏里 7 个按钮与菜单项完全重复；
用户反馈后改为菜单唯一入口，设备/进度挪到状态栏。这里守住这个结构。
"""
from __future__ import annotations

from PySide6.QtWidgets import QMenu, QToolBar

from app.settings import Settings
from app.ui.main_window import MainWindow


def _build() -> MainWindow:
    return MainWindow(Settings(), None)


def test_no_toolbar_duplicating_menus(qapp):
    window = _build()
    try:
        assert window.findChildren(QToolBar) == []
    finally:
        window.close()


def test_every_command_is_reachable_from_a_menu(qapp):
    window = _build()
    try:
        menu_actions = {action for menu in window.menuBar().findChildren(QMenu)
                        for action in menu.actions()}
        for action in (window.act_import, window.act_open, window.act_separate,
                       window.act_drums, window.act_cancel, window.act_save,
                       window.act_export, window.act_settings,
                       window.act_models, window.act_usage, window.act_about):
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

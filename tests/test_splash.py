"""启动窗：可跳过、到点交棒、系统关闭动画时直接出主窗口。"""
from __future__ import annotations

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from app.ui import motion
from app.ui.splash import HOLD_MS, SplashScreen


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    # 动画开关默认跟随系统；测试里显式控制
    monkeypatch.setattr(motion, "animations_enabled", lambda: True)


def _age(splash: SplashScreen) -> None:
    """把启动时间往前拨，避免测试真的等 1.5 秒。"""
    splash._started = time.monotonic() - (HOLD_MS / 1000.0 + 1)


def test_finish_reveals_window_after_hold(qapp):
    splash = SplashScreen()
    window = QWidget()
    _age(splash)
    splash.finish(window)
    QTest.qWait(450)                       # 淡出 220ms + 余量
    assert window.isVisible()
    assert not splash.isVisible()
    window.close()


def test_skip_reveals_immediately(qapp):
    splash = SplashScreen()
    window = QWidget()
    splash.show()
    splash.finish(window)
    splash.skip()
    QTest.qWait(450)
    assert window.isVisible()
    window.close()


def test_no_animation_path_shows_window_at_once(qapp, monkeypatch):
    monkeypatch.setattr(motion, "animations_enabled", lambda: False)
    splash = SplashScreen()
    window = QWidget()
    splash.finish(window)
    assert window.isVisible()
    assert not splash.isVisible()
    window.close()


def test_splash_is_frameless(qapp):
    splash = SplashScreen()
    assert bool(splash.windowFlags() & Qt.WindowType.FramelessWindowHint)


def test_splash_shows_the_new_brand(qapp):
    splash = SplashScreen()
    assert splash.windowTitle() == "Remee Music"
    assert not splash.windowIcon().isNull()          # 任务栏图标跟着换


def test_splash_paints_with_the_mark(qapp):
    """画一帧：标记/电平条/字标都走同一条绘制路径，不能抛异常。"""
    splash = SplashScreen()
    splash._started = time.monotonic() - 0.6          # 让电平条和字标都进入画面
    pixmap = splash.grab()
    assert not pixmap.isNull()
    assert pixmap.size().width() == 520 and pixmap.size().height() == 320

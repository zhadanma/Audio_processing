"""空状态动画与系统动效偏好。"""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QLabel

from app.ui import motion
from app.ui.empty_state import EmptyOverlay, WaveBackdrop


@pytest.fixture(autouse=True)
def _animations_on(monkeypatch):
    """默认假定系统允许动画；需要测"关闭动画"的用例再自己覆盖。"""
    monkeypatch.setattr(motion, "animations_enabled", lambda: True)


def test_motion_preference_returns_bool():
    assert isinstance(motion.animations_enabled(), bool)


def test_backdrop_runs_only_when_asked(qapp):
    backdrop = WaveBackdrop()
    backdrop.set_running(True)
    assert backdrop.isVisible()
    assert backdrop._timer.isActive()
    backdrop.set_running(False)
    assert not backdrop._timer.isActive()
    assert not backdrop.isVisible()


def test_backdrop_is_static_when_system_disables_animation(qapp, monkeypatch):
    monkeypatch.setattr(motion, "animations_enabled", lambda: False)
    backdrop = WaveBackdrop()
    backdrop.set_running(True)
    assert backdrop.isVisible()
    assert not backdrop._timer.isActive()      # 不出动画，但保留一帧静态画面


def test_overlay_has_serif_title_and_shutdown_stops_timer(qapp):
    overlay = EmptyOverlay()
    texts = [w.text() for w in overlay.findChildren(QLabel)]
    assert "尚未加载音轨" in texts
    overlay.set_running(True)
    assert overlay.backdrop._timer.isActive()
    overlay.shutdown()
    assert not overlay.backdrop._timer.isActive()

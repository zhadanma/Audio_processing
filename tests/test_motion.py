"""动效开关：应用内设置优先于系统「显示动画」。"""
from __future__ import annotations

import pytest

from app.ui import motion


@pytest.fixture(autouse=True)
def _reset():
    yield
    motion.set_enabled(None)


def test_default_follows_system(monkeypatch):
    monkeypatch.setattr(motion, "system_allows", lambda: False)
    assert motion.animations_enabled() is False
    monkeypatch.setattr(motion, "system_allows", lambda: True)
    assert motion.animations_enabled() is True


def test_app_switch_beats_system(monkeypatch):
    """系统关掉动画时，应用内开关仍能开启（这正是启动动画"消失"的原因）。"""
    monkeypatch.setattr(motion, "system_allows", lambda: False)
    motion.set_enabled(True)
    assert motion.animations_enabled() is True

    monkeypatch.setattr(motion, "system_allows", lambda: True)
    motion.set_enabled(False)
    assert motion.animations_enabled() is False


def test_none_falls_back_to_system(monkeypatch):
    monkeypatch.setattr(motion, "system_allows", lambda: True)
    motion.set_enabled(False)
    motion.set_enabled(None)
    assert motion.override() is None
    assert motion.animations_enabled() is True


def test_set_enabled_coerces_to_bool():
    motion.set_enabled(1)
    assert motion.override() is True
    motion.set_enabled(0)
    assert motion.override() is False


def test_system_probe_does_not_crash():
    """真实环境下这里会读 Windows 的 SPI_SETCLIENTAREAANIMATION，读不到也不该抛。"""
    assert isinstance(motion.system_allows(), bool)

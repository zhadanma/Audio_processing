"""pytest 公共夹具：整个测试会话共用**一个** QApplication。

Qt 只允许一个 QApplication/QCoreApplication 实例；测试里先用 QCoreApplication
再创建 QApplication 会直接让进程崩掉（0xC0000409）。所以统一在这里创建，
且用 offscreen 平台，避免 CI/无头环境下需要真实窗口。
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                       # noqa: E402
from PySide6.QtWidgets import QApplication    # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app

@pytest.fixture(scope="session", autouse=True)
def audio_cleanup(qapp):
    """测试结束前先关掉 PortAudio：它与 Qt 的销毁顺序颠倒时进程会崩。"""
    yield
    try:
        import sounddevice as sd
        sd._terminate()
    except Exception:
        pass
@pytest.fixture(scope="session", autouse=True)
def cleanup_widgets(qapp):
    """销毁遗留的顶层窗口，避免 Qt 与 Python 收尾顺序颠倒时进程崩溃。"""
    yield
    try:
        for widget in qapp.topLevelWidgets():
            widget.close()
            widget.deleteLater()
        qapp.processEvents()
    except Exception:
        pass
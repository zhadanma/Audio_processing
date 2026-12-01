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

"""应用入口：QApplication、日志、全局异常钩子、主窗口。

启动方式：
    .\\run.ps1                       （推荐，使用项目内置运行时）
    python -m app.main
"""
from __future__ import annotations

import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler

# pyqtgraph 默认会按已安装的绑定自动选择；显式指定避免与 QtWebEngine 之类冲突
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")

from PySide6.QtCore import Qt                                        # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox              # noqa: E402

# QtWebEngine（空态 three.js 动画用）必须在 QApplication 之前导入；不可用时静默降级
try:
    from PySide6.QtWebEngineWidgets import QWebEngineView            # noqa: F401,E402
except Exception:
    pass

from app.controller import AppController                             # noqa: E402
from app.settings import SettingsStore, resolve_app_dir              # noqa: E402
from app.ui.theme import apply_theme                                 # noqa: E402
from app.ui.main_window import MainWindow                            # noqa: E402

LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(log_dir) -> logging.Logger:
    """日志写入滚动文件（开发计划 §5：%LOCALAPPDATA%/AudioProcessing/logs）。"""
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_dir / "app.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(handler)
    return logging.getLogger("app")


def install_exception_hook(logger: logging.Logger) -> None:
    """未捕获异常写日志并提示用户，避免静默崩溃（FR-802）。"""

    def hook(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error("未捕获异常:\n%s", text)
        QMessageBox.critical(
            None, "发生未预期的错误",
            f"{exc_type.__name__}: {exc_value}\n\n详细信息已写入日志：\n"
            f"{logger.handlers[0].baseFilename}")

    sys.excepthook = hook


def main() -> int:
    app_dir, used_fallback = resolve_app_dir()
    store = SettingsStore(app_dir)
    logger = setup_logging(store.log_dir())
    settings = store.load()
    logger.info("应用启动，设置文件 %s", store.path)
    if used_fallback:
        logger.warning("默认数据目录不可写，已退到 %s", app_dir)

    # AA_ShareOpenGLContexts 必须在 QApplication 创建**之前**设置，否则对 WebEngine 无效
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    apply_theme(app)   # Fusion + 深色 Palette + 全局 QSS（纯观感，无逻辑）
    app.setApplicationName("音频分轨处理")
    app.setOrganizationName("AudioProcessing")
    install_exception_hook(logger)

    controller = AppController(store, settings)
    window = MainWindow(settings, controller)
    window.show()
    if used_fallback:
        window.statusBar().showMessage(
            f"注意：默认数据目录不可写，设置与项目改存 {app_dir}", 0)
    code = app.exec()
    # 收尾顺序很重要：PortAudio 必须在 QApplication 之后、解释器退出之前释放，
    # 否则进程会以 0xC0000409 崩溃
    controller.shutdown()
    try:
        import sounddevice as sd
        sd._terminate()
    except Exception:
        pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())

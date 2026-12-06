"""应用入口：QApplication、日志、全局异常钩子、启动窗、主窗口。

启动方式：
    .\\run.ps1                       （推荐，使用项目内置运行时）
    python -m app.main

启动顺序：先显示无边框启动窗（原生绘制，不依赖 WebEngine），在事件循环里
再构建控制器与主窗口；启动窗到时间后淡出并把主窗口淡入，避免"白屏几秒"。
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler

# pyqtgraph 默认会按已安装的绑定自动选择；显式指定避免与其它 Qt 绑定冲突
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")

from PySide6.QtCore import QTimer                                 # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox            # noqa: E402

from app import APP_NAME, __version__                             # noqa: E402
from app.controller import AppController                          # noqa: E402
from app.settings import SettingsStore, resolve_app_dir           # noqa: E402
from app.ui import brand, motion                                  # noqa: E402
from app.ui.splash import SplashScreen                            # noqa: E402
from app.ui.theme import apply_theme                              # noqa: E402
from app.ui.main_window import MainWindow                         # noqa: E402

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


def _log_path(logger: logging.Logger) -> str:
    """日志文件路径；handler 可能挂在 root 上，也可能还没建好。"""
    for candidate in (logger, logging.getLogger()):
        for handler in candidate.handlers:
            if isinstance(handler, RotatingFileHandler):
                return handler.baseFilename
    return "（日志文件未就绪）"


def prewarm_dsp(logger: logging.Logger) -> None:
    """后台预热 `scipy.signal`：EQ 首次启用前它已就绪。

    `import scipy.signal` 约 0.9 s（冷盘更久），放在后台线程里做，启动首帧不受影响；
    即使预热失败，EQ 首次使用时会同步导入，功能不受影响。
    """

    def run() -> None:
        from app.core.eq import prewarm

        if not prewarm():
            logger.warning("EQ 依赖预热失败，EQ 功能将不可用", exc_info=False)

    threading.Thread(target=run, name="dsp-prewarm", daemon=True).start()


def install_exception_hook(logger: logging.Logger) -> None:
    """未捕获异常写日志并提示用户，避免静默崩溃（FR-802）。"""

    def hook(exc_type, exc_value, exc_tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error("未捕获异常:\n%s", text)
        QMessageBox.critical(
            None, "发生未预期的错误",
            f"{exc_type.__name__}: {exc_value}\n\n详细信息已写入日志：\n{_log_path(logger)}")

    sys.excepthook = hook


def _set_windows_app_id() -> None:
    """给进程一个独立 AppUserModelID：任务栏把它当独立应用（而不是 python.exe），
    固定到任务栏、右键菜单与图标都跟着本程序。失败不影响功能。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "Remee.Music")
    except Exception:
        pass


def main() -> int:
    app_dir, used_fallback = resolve_app_dir()
    store = SettingsStore(app_dir)
    logger = setup_logging(store.log_dir())
    settings = store.load()
    logger.info("应用启动，设置文件 %s", store.path)
    if used_fallback:
        logger.warning("默认数据目录不可写，已退到 %s", app_dir)

    _set_windows_app_id()
    app = QApplication(sys.argv)
    apply_theme(app)   # 字体注册 + Fusion + 深色 Palette + 全局 QSS（纯观感，无逻辑）
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("Remee Music")
    app.setWindowIcon(brand.app_icon())     # 任务栏 / Alt+Tab / 标题栏
    # 应用内动效开关优先于系统设置（见 app/ui/motion.py）
    motion.set_enabled(settings.animations)
    install_exception_hook(logger)
    logger.info("%s v%s 启动", APP_NAME, __version__)

    holder: dict[str, object] = {}

    def build() -> None:
        """在事件循环里构建主窗口：启动窗先画出来，避免启动白屏。"""
        try:
            controller = AppController(store, settings)
            window = MainWindow(settings, controller)
        except Exception:
            logger.exception("主窗口构建失败")
            splash.close()
            QMessageBox.critical(
                None, "启动失败",
                "主窗口创建失败，详细信息已写入日志：\n" + _log_path(logger))
            app.quit()
            return
        holder["controller"] = controller
        holder["window"] = window
        prewarm_dsp(logger)        # 后台导入 scipy.signal，别拖慢启动
        splash.finish(window)

    splash = SplashScreen()
    if motion.animations_enabled():
        splash.show()
        QTimer.singleShot(60, build)
    else:
        build()          # 关掉了动效：不展示启动窗，直接出主窗口

    code = app.exec()
    # 收尾顺序很重要：PortAudio 必须在 QApplication 之后、解释器退出之前释放，
    # 否则进程会以 0xC0000409 崩溃
    controller = holder.get("controller")
    if controller is not None:
        controller.shutdown()
    try:
        import sounddevice as sd
        sd._terminate()
    except Exception:
        pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())

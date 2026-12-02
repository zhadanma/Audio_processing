"""空态波纹动画：three.js（QWebEngineView 本地加载，无网络依赖）。

范围严格限定为"波形区空状态"的背景波纹（docs/08 §5）：
- 不接真实音频数据（那属于业务逻辑），动画由页面内部时间驱动；
- 初始化失败（无 WebEngine / GPU 异常）时静默降级为纯静态底，不弹窗；
- 隐藏时调用页面 __setRunning(false)，由页面自身暂停渲染。

生命周期上的两个约束（都是踩过的坑）：
1. **按需创建**：QWebEngineView 只在真正显示时才建。离屏测试/无头环境永远不会走到
   这里，既不拖慢启动，也不会在退出时报 "WebEnginePage still not deleted"。
2. **关闭时显式释放**：窗口关闭先 stop() 再 deleteLater()，让页面在 QApplication
   析构之前销毁（QtWebEngine 的 profile 释放顺序要求）。
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtWidgets import QApplication, QWidget

log = logging.getLogger("app.ui.visual")

_HTML = Path(__file__).parent / "assets" / "visual.html"


class WebVisualWidget(QWidget):
    """three.js 波纹容器；`_view is None` 表示还没建或已降级。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._view = None
        self._loaded = False
        self._unavailable = False

    # ---------- 创建 ----------
    def _ensure_view(self) -> bool:
        """首次需要时创建 QWebEngineView；WebEngine 不可用则永久降级。"""
        if self._view is not None:
            return True
        if self._unavailable:
            return False
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception:                       # 包缺失/损坏：静态降级
            self._unavailable = True
            log.info("QtWebEngine 不可用，空态动效降级为静态绘制")
            return False

        view = QWebEngineView(self)
        view.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        try:
            view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        except Exception:
            pass
        view.loadFinished.connect(self._on_load_finished)
        view.setGeometry(self.rect())
        self._view = view
        return True

    def _on_load_finished(self, ok: bool) -> None:
        """页面加载失败/渲染进程崩溃时静默降级：隐藏视图，保留静态卡。"""
        if ok:
            return
        self._unavailable = True
        log.info("空态波纹页面加载失败，已降级为静态背景")
        if self._view is not None:
            self._view.hide()

    # ---------- 生命周期 ----------
    def showEvent(self, event) -> None:         # noqa: N802
        super().showEvent(event)
        if os.environ.get("QT_QPA_PLATFORM", "").startswith("offscreen"):
            return                              # 无 GPU 的测试环境：不启动 WebEngine
        if not self._ensure_view():
            return
        if not self._loaded:
            self._loaded = True                 # 首次显示才加载，避免拖慢启动
            self._view.load(QUrl.fromLocalFile(str(_HTML)))

    def set_running(self, running: bool) -> None:
        if self._view is None or not self._loaded:
            return
        flag = "true" if running else "false"
        try:
            self._view.page().runJavaScript(
                f"window.__setRunning && window.__setRunning({flag});")
        except Exception:
            pass

    def shutdown(self) -> None:
        """窗口关闭时释放页面，避免 QtWebEngine 在析构阶段报 profile 未释放。

        `deleteLater()` 只是排队，QtWebEngine 的 profile 在解释器退出时就会释放，
        所以这里主动把 DeferredDelete 事件处理掉，保证页面先于 profile 销毁。
        """
        view, self._view = self._view, None
        self._loaded = False
        if view is None:
            return
        try:
            view.stop()
            page = view.page()
            view.setParent(None)
            view.deleteLater()
            if page is not None:
                page.deleteLater()
            app = QApplication.instance()
            if app is not None:
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                app.processEvents()
        except Exception:
            log.debug("释放 WebEngine 页面失败", exc_info=True)

    # ---------- 布局 ----------
    def resizeEvent(self, event) -> None:       # noqa: N802
        super().resizeEvent(event)
        if self._view is not None:
            self._view.setGeometry(self.rect())

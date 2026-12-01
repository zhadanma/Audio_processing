"""后台任务封装：把分离跑在 QThread 里，UI 线程永不阻塞（FR-209 / 开发计划 §5）。

约定：
- 工作线程只发信号，不碰任何 Qt 控件；
- 取消通过 `SimpleCancelToken` 置位，工作线程轮询并终止子进程；
- 结束后统一清理临时目录，保证"取消不产生半成品"（NFR-4）。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from app.separation.errors import AppError, SeparationCancelled, SimpleCancelToken


class JobSignals(QObject):
    """跨线程信号。Qt 会自动把跨线程的 emit 排队到主线程。"""

    progress = Signal(float, str)      # fraction, message
    finished = Signal(object)          # dict[str, Path]
    failed = Signal(str)               # 面向用户的错误文案
    cancelled = Signal()


class SeparationJob(QThread):
    """执行一次一级分离。生命周期：start() → finished/failed/cancelled。"""

    def __init__(self, adapter, input_wav: Path, out_dir: Path,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.adapter = adapter
        self.input_wav = Path(input_wav)
        self.out_dir = Path(out_dir)
        self.signals = JobSignals()
        self._token = SimpleCancelToken()

    # ---------- 主线程调用 ----------
    def cancel(self) -> None:
        self._token.cancel()

    @property
    def is_cancelled(self) -> bool:
        return self._token.is_set()

    # ---------- 工作线程 ----------
    def run(self) -> None:  # noqa: D102  (QThread 约定)
        def on_progress(fraction: float, message: str) -> None:
            self.signals.progress.emit(float(fraction), str(message))

        try:
            result = self.adapter.separate(
                self.input_wav, self.out_dir, on_progress, self._token)
        except SeparationCancelled:
            self.signals.cancelled.emit()
        except AppError as exc:                 # 已知领域错误，文案可直接给用户
            self.signals.failed.emit(str(exc))
        except Exception as exc:                # 兜底：不静默吞掉，写进失败信号
            self.signals.failed.emit(f"分离失败：{exc}")
        else:
            self.signals.finished.emit(result)

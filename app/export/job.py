"""导出后台任务：QThread + 取消 + 进度（FR-504）。

与分离任务同一套约定：工作线程只碰数据，信号由控制器用队列连接转发到 UI。
"""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from app.core.mix_params import ResolvedMix
from app.core.mixdown import ExportCancelled, ExportFailed, ExportResult, export_mix

log = logging.getLogger("app.export.job")


class ExportSignals(QObject):
    progress = Signal(float, str)
    finished = Signal(object)          # ExportResult
    failed = Signal(str)
    cancelled = Signal()


class ExportJob(QThread):
    def __init__(self, mix: ResolvedMix, out_path: Path, fmt: str,
                 normalize_peak: bool = True, ffmpeg: Path | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.mix = mix
        self.out_path = Path(out_path)
        self.fmt = fmt
        self.normalize_peak = normalize_peak
        self.ffmpeg = ffmpeg
        self.signals = ExportSignals()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:             # noqa: D102
        try:
            result = export_mix(
                self.mix, self.out_path, self.fmt,
                normalize_peak=self.normalize_peak,
                progress=lambda f, m: self.signals.progress.emit(f, m),
                cancelled=self.is_cancelled,
                ffmpeg=self.ffmpeg,
            )
        except ExportCancelled:
            log.info("导出已取消")
            self.signals.cancelled.emit()
        except ExportFailed as exc:
            log.warning("导出失败：%s", exc)
            self.signals.failed.emit(str(exc))
        except Exception as exc:       # 未预料的异常也要让 UI 收到
            log.exception("导出异常")
            self.signals.failed.emit(f"导出失败：{exc}")
        else:
            self.signals.finished.emit(result)

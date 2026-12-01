"""应用控制器：把领域模块与 UI 连接起来（架构 §3 的应用层）。

职责边界：
- 只做用例编排与状态同步，不碰 Qt 控件文本以外的 UI 细节；
- 所有长操作（分离）走 `SeparationJob`，UI 线程不阻塞；
- 项目文件的写入统一经 `ProjectStore`（原子 + 备份）。
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from app.io.importer import import_audio
from app.project.project_store import ProjectError, ProjectStore
from app.project.schema import MixState, Project, SourceInfo, StemNode
from app.separation.adapters.roformer6 import RoFormer6Adapter
from app.separation.job import SeparationJob
from app.settings import Settings, SettingsStore

log = logging.getLogger("app.controller")


class AppController(QObject):
    projectChanged = Signal(object)          # Project | None
    progressChanged = Signal(float, str)     # fraction, message
    separationFinished = Signal(object)      # dict[str, Path]
    busyChanged = Signal(bool)
    errorOccurred = Signal(str)
    statusChanged = Signal(str)

    def __init__(self, store: SettingsStore, settings: Settings,
                 project_root: Path | None = None) -> None:
        super().__init__()
        self.store = store
        self.settings = settings
        self.root = Path(project_root) if project_root else Path(__file__).resolve().parents[1]
        self.projects_dir = store.app_dir / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

        self.project: Project | None = None
        self.project_store: ProjectStore | None = None
        self.adapter = RoFormer6Adapter(
            project_root=self.root,
            models_dir=self.settings.models_path(store.app_dir) if self.settings.models_dir else None,
        )
        self.job: SeparationJob | None = None

    # ---------- 导入 ----------
    def import_file(self, path: Path) -> bool:
        """导入 → 建项目 → 写归一化 wav。同步执行（解码通常 1~3 s）。"""
        path = Path(path)
        self.statusChanged.emit(f"正在导入 {path.name} …")
        try:
            # 先解码（暂不入库），拿到元数据后再建项目目录，避免源文件放到错误位置
            result = import_audio(path, self.projects_dir,
                                  self.settings.ffmpeg_path, copy_original=False)
            source = SourceInfo(
                path=f"original/{path.name}",
                sha256=result.sha256,
                duration_s=round(result.duration_s, 3),
                sample_rate=result.sample_rate,
                channels=2,
                codec=result.info.codec,
            )
            project_store, project = ProjectStore.create(
                self.projects_dir, path.stem, source, overwrite=True)

            # 源文件入库 + 归一化音频落盘（分离与播放的统一输入）
            project_store.dir.joinpath("original").mkdir(parents=True, exist_ok=True)
            original_copy = project_store.dir / "original" / path.name
            if original_copy.resolve() != path.resolve():
                shutil.copy2(path, original_copy)

            import soundfile as sf
            normalized = project_store.dir / "original" / "normalized.wav"
            sf.write(str(normalized), result.audio.T, result.sample_rate,
                     subtype="FLOAT")

            project.mix = MixState()
            project_store.save(project)
            self._set_project(project_store, project)

            if result.warnings:
                self.statusChanged.emit("导入完成（" + "；".join(result.warnings) + "）")
            else:
                self.statusChanged.emit(
                    f"导入完成：{project.name}，{result.duration_s:.0f} 秒")
            return True
        except Exception as exc:
            log.exception("导入失败")
            self.errorOccurred.emit(f"导入失败：{exc}")
            return False

    # ---------- 分离 ----------
    def start_separation(self) -> bool:
        if self.project is None or self.project_store is None:
            self.errorOccurred.emit("请先导入一首歌曲，再进行分离。")
            return False
        if self.job is not None and self.job.isRunning():
            self.errorOccurred.emit("已有分离任务在进行中。")
            return False

        input_wav = self.project_store.dir / "original" / "normalized.wav"
        if not input_wav.exists():
            self.errorOccurred.emit("找不到归一化音频，请重新导入。")
            return False

        model_id = self.adapter.model_id
        out_dir = self.project_store.dir / "stems" / model_id

        self.job = SeparationJob(self.adapter, input_wav, out_dir, parent=self)
        # 显式队列连接：工作线程 emit，槽在 UI 线程执行（否则 lambda 会在工作线程里跑，
        # 直接操作 UI 或调用事件循环退出都不安全）
        queued = Qt.ConnectionType.QueuedConnection
        self.job.signals.progress.connect(self.progressChanged, queued)
        self.job.signals.finished.connect(
            lambda paths: self._on_separated(paths, out_dir), queued)
        self.job.signals.failed.connect(self._on_job_failed, queued)
        self.job.signals.cancelled.connect(self._on_job_cancelled, queued)
        log.info("start_separation: input=%s out=%s", input_wav, out_dir)

        self.busyChanged.emit(True)
        self.statusChanged.emit("开始分离（6 轨 BS-RoFormer）…")
        self.job.start()
        log.info("start_separation: 已 start，isRunning=%s", self.job.isRunning())
        return True

    def cancel_separation(self) -> None:
        if self.job is not None and self.job.isRunning():
            self.job.cancel()
            self.statusChanged.emit("正在取消…")

    def _on_separated(self, paths: dict[str, Path], out_dir: Path) -> None:
        assert self.project_store is not None and self.project is not None
        model_id = self.adapter.model_id
        node = StemNode(
            model_id=model_id,
            files={k: self.project_store.rel(p) for k, p in paths.items()},
            peak_scale=float(getattr(self.adapter, "last_scale", 1.0)),
        )
        self.project.stems[model_id] = node
        try:
            self.project_store.save(self.project)
        except ProjectError as exc:
            self.errorOccurred.emit(f"分离完成但项目保存失败：{exc}")
        self.busyChanged.emit(False)
        self.separationFinished.emit(paths)
        self.projectChanged.emit(self.project)
        self.statusChanged.emit(f"分离完成：{len(paths)} 轨已写入项目")

    def _on_job_failed(self, message: str) -> None:
        self.busyChanged.emit(False)
        self.errorOccurred.emit(message)
        self.statusChanged.emit("分离失败")

    def _on_job_cancelled(self) -> None:
        self.busyChanged.emit(False)
        self.statusChanged.emit("已取消分离（未留下半成品）")

    # ---------- 内部 ----------
    def _set_project(self, store: ProjectStore, project: Project) -> None:
        self.project_store = store
        self.project = project
        recents = [str(store.dir)] + [p for p in self.settings.recent_projects
                                      if p != str(store.dir)]
        self.settings.recent_projects = recents[:10]
        try:
            self.store.save(self.settings)
        except OSError:
            log.warning("最近项目列表保存失败", exc_info=True)
        self.projectChanged.emit(project)

    def open_project(self, project_dir: Path) -> bool:
        store = ProjectStore(project_dir)
        try:
            project = store.load()
        except ProjectError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        self._set_project(store, project)
        self.statusChanged.emit(f"已打开项目：{project.name}")
        return True

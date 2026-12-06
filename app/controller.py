"""应用控制器：把领域模块与 UI 连接起来（架构 §3 的应用层）。

职责边界：
- 只做用例编排与状态同步，不碰 Qt 控件文本以外的 UI 细节；
- 所有长操作（分离、导出）走后台线程，UI 线程不阻塞；
- 项目文件的写入统一经 `ProjectStore`（原子 + 备份）；
- 播放使用 `AudioEngine`，混音参数由 `resolve_mix` 统一解析，
  保证试听与导出的混音数学是同一份。
"""
from __future__ import annotations

import logging
import os
import shutil
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, Signal

from app.core.audio_engine import AudioEngine
from app.core.disk_usage import UsageItem, dir_size, node_dir, project_usage
from app.core.eq import EqParams, sanitize
from app.core.mix_params import (
    ResolvedMix,
    resolve_mix,
    update_track_eq,
    update_track_mix,
)
from app.core.selfcheck import CheckResult, run_selfcheck
from app.export.job import ExportJob
from app.io.ffmpeg import find_binary
from app.io.importer import import_audio, long_audio_hint
from app.project.project_store import ProjectError, ProjectStore
from app.project.schema import MixState, Project, SourceInfo, StemNode
from app.separation.adapters.drumsep import DrumSepAdapter
from app.separation.adapters.roformer6 import RoFormer6Adapter
from app.separation.job import SeparationJob
from app.separation.models import ModelStatus, build_registry, inspect
from app.settings import Settings, SettingsStore
from app.user_errors import friendly_error, friendly_failure

log = logging.getLogger("app.controller")

MIX_AUTOSAVE_MS = 2000          # 混音状态变更后 2 s 内落盘（FR-602）


class AppController(QObject):
    projectChanged = Signal(object)          # Project | None
    progressChanged = Signal(float, str)     # fraction, message
    separationFinished = Signal(object)      # dict[str, Path]
    busyChanged = Signal(bool)
    errorOccurred = Signal(str)
    statusChanged = Signal(str)

    mixChanged = Signal(object)              # ResolvedMix
    playbackStateChanged = Signal(bool)
    playbackPositionChanged = Signal(float)
    exportStarted = Signal()
    exportProgress = Signal(float, str)
    exportFinished = Signal(object)          # ExportResult
    exportFailed = Signal(str)
    exportCancelled = Signal()
    longAudioWarning = Signal(str)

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
        models_dir = (self.settings.models_path(store.app_dir)
                      if self.settings.models_dir else None)
        self.adapter = RoFormer6Adapter(
            project_root=self.root, models_dir=models_dir,
            device=self.settings.device)
        self.drum_adapter = DrumSepAdapter(
            project_root=self.root, models_dir=models_dir,
            device=self.settings.device)
        self.job: SeparationJob | None = None
        self._job_kind: str = ""
        self.export_job: ExportJob | None = None
        self._resolved: ResolvedMix | None = None

        self.engine = AudioEngine(device=self.settings.output_device)
        self._wire_engine()

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(MIX_AUTOSAVE_MS)
        self._save_timer.timeout.connect(self.save_project)

    # ---------- 导入 ----------
    def import_file(self, path: Path) -> bool:
        """导入 → 建项目 → 写归一化 wav。同步执行（解码通常 1~3 s）。"""
        path = Path(path)
        if self._is_busy():
            self.errorOccurred.emit("有任务正在进行，请稍候再导入。")
            return False
        self.stop()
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

            hint = long_audio_hint(result.duration_s)
            if hint:
                self.longAudioWarning.emit(hint)

            if result.warnings:
                self.statusChanged.emit(
                    "导入完成（" + "；".join(result.warnings)
                    + "）—— 可直接播放原始音频，分离后可分轨调节")
            else:
                self.statusChanged.emit(
                    f"导入完成：{project.name}，{result.duration_s:.0f} 秒"
                    " —— 可直接播放原始音频，分离后可分轨调节")
            return True
        except Exception as exc:
            log.exception("导入失败")
            self.errorOccurred.emit(f"导入失败：\n{friendly_error(exc)}")
            return False

    # ---------- 分离 ----------
    def start_separation(self) -> bool:
        """一级分离：6 轨 BS-RoFormer。"""
        if self.project is None or self.project_store is None:
            self.errorOccurred.emit("请先导入一首歌曲，再进行分离。")
            return False
        input_wav = self.project_store.dir / "original" / "normalized.wav"
        out_dir = self.project_store.dir / "stems" / self.adapter.model_id
        return self._start_job(self.adapter, input_wav, out_dir, "full")

    def expandable_drum_parent(self) -> str | None:
        """返回还能做鼓组细分的父节点 key（没有则 None）。"""
        if self.project is None:
            return None
        for key, node in self.project.stems.items():
            if "drums" not in node.files:
                continue
            if self._drum_child_key(key) in node.children:
                continue          # 已经细分过
            return key
        return None

    def start_drum_separation(self) -> bool:
        """二级细分：把 drums 轨拆成 kick/snare/toms/cymbals。"""
        parent_key = self.expandable_drum_parent()
        if self.project is None or self.project_store is None or parent_key is None:
            self.errorOccurred.emit("当前项目没有可细分的鼓轨（或已经细分过）。")
            return False
        node = self.project.stems[parent_key]
        input_wav = self.project_store.dir / node.files["drums"]
        out_dir = self.project_store.dir / "stems" / self.drum_adapter.model_id
        return self._start_job(self.drum_adapter, input_wav, out_dir, "drums", parent_key)

    def _start_job(self, adapter, input_wav: Path, out_dir: Path, kind: str,
                   parent_key: str | None = None) -> bool:
        if self.project is None or self.project_store is None:
            self.errorOccurred.emit("请先导入一首歌曲，再进行分离。")
            return False
        if self._is_busy():
            self.errorOccurred.emit("已有任务在进行中。")
            return False
        if not Path(input_wav).exists():
            self.errorOccurred.emit("找不到待分离的音频，请重新导入或先做一级分离。")
            return False
        self.pause()

        self.job = SeparationJob(adapter, Path(input_wav), Path(out_dir), parent=self)
        self._job_kind = kind
        # 显式队列连接：工作线程 emit，槽在 UI 线程执行（否则 lambda 会在工作线程里跑，
        # 直接操作 UI 或调用事件循环退出都不安全）
        queued = Qt.ConnectionType.QueuedConnection
        self.job.signals.progress.connect(self.progressChanged, queued)
        if kind == "drums":
            self.job.signals.finished.connect(
                lambda paths: self._on_drums_separated(paths, Path(out_dir), parent_key),
                queued)
        else:
            self.job.signals.finished.connect(
                lambda paths: self._on_separated(paths, Path(out_dir)), queued)
        self.job.signals.failed.connect(self._on_job_failed, queued)
        self.job.signals.cancelled.connect(self._on_job_cancelled, queued)
        log.info("start_job(%s): input=%s out=%s", kind, input_wav, out_dir)

        self.busyChanged.emit(True)
        self.statusChanged.emit(
            "开始鼓组细分（DrumSep）…" if kind == "drums" else "开始分离（6 轨 BS-RoFormer）…")
        self.job.start()
        return True

    def cancel_separation(self) -> None:
        if self.job is not None and self.job.isRunning():
            self.job.cancel()
            self.statusChanged.emit("正在取消…")

    def _drum_child_key(self, parent_key: str) -> str:
        return f"{parent_key}__{self.drum_adapter.model_id}"

    def _on_separated(self, paths: dict[str, Path], out_dir: Path) -> None:
        assert self.project_store is not None and self.project is not None
        model_id = self.adapter.model_id
        node = StemNode(
            model_id=model_id,
            files={k: self.project_store.rel(p) for k, p in paths.items()},
            peak_scale=float(getattr(self.adapter, "last_scale", 1.0)),
        )
        self.project.stems[model_id] = node
        self.project.mix = MixState()          # 新的一次分离：混音状态回到默认
        try:
            self.project_store.save(self.project)
        except ProjectError as exc:
            self.errorOccurred.emit(f"分离完成但项目保存失败：{exc}")
        self.busyChanged.emit(False)
        self.separationFinished.emit(paths)
        self._refresh_mix(reload_engine=True)
        self.statusChanged.emit(f"分离完成：{len(paths)} 轨已写入项目")

    def _on_drums_separated(self, paths: dict[str, Path], out_dir: Path,
                            parent_key: str | None) -> None:
        assert self.project_store is not None and self.project is not None
        if parent_key is None or parent_key not in self.project.stems:
            self._on_job_failed("鼓组细分完成，但找不到父节点，结果未入库。")
            return
        parent = self.project.stems[parent_key]
        child_key = self._drum_child_key(parent_key)
        parent.children[child_key] = StemNode(
            model_id=self.drum_adapter.model_id,
            parent=parent_key,
            parent_stem="drums",           # 只替换父轨的 drums，其余 5 轨不动
            files={k: self.project_store.rel(p) for k, p in paths.items()},
            peak_scale=float(getattr(self.drum_adapter, "last_scale", 1.0)),
        )
        try:
            self.project_store.save(self.project)
        except ProjectError as exc:
            self.errorOccurred.emit(f"细分完成但项目保存失败：{exc}")
        self.busyChanged.emit(False)
        self.separationFinished.emit(paths)
        self._refresh_mix(reload_engine=True)
        self.statusChanged.emit(f"鼓组细分完成：{len(paths)} 轨（drums 已变组）")

    def _on_job_failed(self, message: str) -> None:
        self.busyChanged.emit(False)
        self.errorOccurred.emit(friendly_failure(message))
        self.statusChanged.emit("分离失败")

    def _on_job_cancelled(self) -> None:
        self.busyChanged.emit(False)
        self.statusChanged.emit("已取消分离（未留下半成品）")

    # ---------- 播放 ----------
    def resolved_mix(self) -> ResolvedMix | None:
        return self._resolved

    def play(self) -> None:
        if self._resolved is None or not self._resolved.tracks:
            self.errorOccurred.emit("还没有可播放的音轨，请先分离。")
            return
        if self.engine.mix is None:
            if not self.engine.load(self._resolved):
                return
        self.engine.play()
        if self.engine.is_playing:
            self.statusChanged.emit("播放中")

    def pause(self) -> None:
        self.engine.pause()

    def toggle_play(self) -> None:
        if self.engine.is_playing:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        self.engine.stop()

    def seek(self, seconds: float) -> None:
        self.engine.seek(seconds)

    def set_master_db(self, db: float) -> None:
        self.settings.master_volume_db = float(db)
        self.engine.set_master_db(db)

    # ---------- 循环区间（FR-306） ----------
    def set_loop(self, start_s: float, end_s: float) -> None:
        self.engine.set_loop(start_s, end_s)

    def set_loop_enabled(self, enabled: bool) -> None:
        self.engine.set_loop_enabled(enabled)

    def clear_loop(self) -> None:
        self.engine.clear_loop()

    @property
    def loop(self) -> tuple[float, float, bool]:
        return (self.engine.loop_start_s, self.engine.loop_end_s,
                self.engine.loop_enabled)

    # ---------- 混音参数 ----------
    def set_track_mix(self, key: str, *, gain_db: float | None = None,
                      muted: bool | None = None, soloed: bool | None = None) -> None:
        if self.project is None:
            return
        update_track_mix(self.project.mix, key, gain_db=gain_db, muted=muted,
                         soloed=soloed)
        self._apply_mix_to_engine()
        self._save_timer.start()

    def set_track_eq(self, key: str, params: EqParams) -> None:
        """更新一条轨的 EQ：落项目 + 推给正在播放的混音器（不重建界面）。

        不走 `mixChanged`：编辑过程中重建轨道行会打断拖动，界面自己的 EQ 编辑器
        就是当前状态的来源。导出用的是同一份 `_resolved`，所以"试听 = 导出"。
        """
        if self.project is None:
            return
        clean = sanitize(params)
        update_track_eq(self.project.mix, key, clean)
        if self._resolved is not None:
            self._resolved = replace(self._resolved, tracks=tuple(
                replace(track, eq=clean) if track.key == key else track
                for track in self._resolved.tracks))
        self.engine.set_track_eq(key, clean)
        self._save_timer.start()

    def _apply_mix_to_engine(self) -> None:
        self._resolved = self._resolve()
        if self._resolved is not None:
            if self.engine.mix is None and self._resolved.tracks:
                self.engine.load(self._resolved)
            else:
                self.engine.set_master_db(self._resolved.master_gain_db)
                for track in self._resolved.tracks:
                    self.engine.set_track_gain(track.key, track.gain_db, track.audible)
        self.mixChanged.emit(self._resolved)

    def _resolve(self) -> ResolvedMix | None:
        if self.project is None or self.project_store is None:
            return None
        return resolve_mix(self.project, self.project_store.dir,
                           master_gain_db=self.settings.master_volume_db)

    def _refresh_mix(self, reload_engine: bool = False) -> None:
        self._resolved = self._resolve()
        if self._resolved is not None:
            if not self._resolved.tracks:
                self.engine.shutdown()          # 还没分离：不占音频设备
            elif reload_engine or self.engine.mix is None:
                self.engine.load(self._resolved)
            self._apply_mix_to_engine()
        self.projectChanged.emit(self.project)

    # ---------- 导出 ----------
    def export_ffmpeg(self) -> Path | None:
        """导出用的 ffmpeg：内置目录 → 设置里的手动路径 → PATH，三处依次找。

        单独抽出来是因为 `settings.ffmpeg_path` 只记"用户手动指定"的值：内置
        ffmpeg 或 PATH 里的 ffmpeg 不会写进设置，直接把它传给导出任务会误判
        "未找到 ffmpeg"（MP3 无法导出的根因）。
        """
        return find_binary("ffmpeg", self.settings.ffmpeg_path)

    def can_export(self) -> bool:
        # 未分离时只有"原始音频"预览轨，不提供导出（避免误导出未处理的原曲）
        has_stems = bool(self.project is not None and self.project.stems)
        return (has_stems and bool(self._resolved and self._resolved.tracks)
                and not self._is_busy())

    def start_export(self, out_path: Path, fmt: str, normalize_peak: bool,
                     stem_keys: list[str] | None = None,
                     apply_gain: bool = True) -> bool:
        """导出混音（stem_keys 为空）或逐条导出选中轨（FR-503）。

        `stem_keys` 非空时 `out_path` 视为输出目录，文件名自动生成。
        """
        if self._resolved is None or not self._resolved.tracks:
            self.errorOccurred.emit("还没有可导出的音轨，请先分离。")
            return False
        if not (self.project is not None and self.project.stems):
            # 只剩"原始音频"预览轨：不允许导出未处理的原曲
            self.errorOccurred.emit("请先完成分离，再导出。")
            return False
        if self._is_busy():
            self.errorOccurred.emit("已有任务在进行中。")
            return False
        self.pause()
        ffmpeg = self.export_ffmpeg()
        self.export_job = ExportJob(
            self._resolved, out_path, fmt, normalize_peak, ffmpeg=ffmpeg,
            stem_keys=stem_keys, apply_gain=apply_gain,
            base_name=self.project.name if self.project else "mix", parent=self)
        queued = Qt.ConnectionType.QueuedConnection
        self.export_job.signals.progress.connect(self.exportProgress, queued)
        self.export_job.signals.finished.connect(self._on_export_done, queued)
        self.export_job.signals.failed.connect(self._on_export_failed, queued)
        self.export_job.signals.cancelled.connect(self._on_export_cancelled, queued)
        self.busyChanged.emit(True)
        self.exportStarted.emit()
        self.statusChanged.emit(
            f"正在导出 {len(stem_keys)} 条轨…" if stem_keys else "正在导出混音…")
        self.export_job.start()
        return True

    def cancel_export(self) -> None:
        if self.export_job is not None and self.export_job.isRunning():
            self.export_job.cancel()
            self.statusChanged.emit("正在取消导出…")

    def _on_export_done(self, result) -> None:
        self.busyChanged.emit(False)
        self.exportFinished.emit(result)
        if isinstance(result, list):
            self.statusChanged.emit(f"导出完成：{len(result)} 条轨")
        else:
            self.statusChanged.emit(f"导出完成：{result.path.name}")

    def _on_export_failed(self, message: str) -> None:
        self.busyChanged.emit(False)
        self.exportFailed.emit(friendly_failure(message))
        self.statusChanged.emit("导出失败")

    def _on_export_cancelled(self) -> None:
        self.busyChanged.emit(False)
        self.exportCancelled.emit()
        self.statusChanged.emit("已取消导出（未留下半成品）")

    # ---------- 项目 ----------
    def _set_project(self, store: ProjectStore, project: Project) -> None:
        self.project_store = store
        self.project = project
        recents = [str(store.dir)] + [p for p in self.settings.recent_projects
                                      if p != str(store.dir)]
        self.settings.recent_projects = recents[:10]
        self._save_settings()
        self._refresh_mix(reload_engine=True)

    def open_project(self, project_dir: Path) -> bool:
        if self._is_busy():
            self.errorOccurred.emit("有任务正在进行，请稍候再打开项目。")
            return False
        self.stop()
        store = ProjectStore(project_dir)
        try:
            project = store.load()
        except ProjectError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        self._set_project(store, project)
        self.statusChanged.emit(f"已打开项目：{project.name}")
        return True

    def recent_projects(self) -> list[Path]:
        """过滤掉已经不存在的最近项目。"""
        out: list[Path] = []
        for item in self.settings.recent_projects:
            path = Path(item)
            if (path / "project.json").exists():
                out.append(path)
        return out

    def forget_recent(self, project_dir: Path) -> bool:
        """只从"最近打开"里移除，不动磁盘文件（用于丢失/损坏的项目）。"""
        target = os.path.normcase(str(Path(project_dir)))
        remaining = [p for p in self.settings.recent_projects
                     if os.path.normcase(p) != target]
        if len(remaining) == len(self.settings.recent_projects):
            return False
        self.settings.recent_projects = remaining
        self._save_settings()
        return True

    def delete_project(self, project_dir: Path) -> bool:
        """删除一个项目文件夹（原始音频 + 全部分离结果 + 缓存 + 导出）。

        安全约束：目录里必须有 `project.json`（避免误删任意文件夹），且不能是
        数据目录本身。删除的是当前打开的项目时，会先停播放、放掉文件句柄
        （Windows 上文件被占用会删不掉），再清空内存状态并通知界面回到空状态。
        """
        if self._is_busy():
            self.errorOccurred.emit("有任务在进行中，请稍后再删除项目。")
            return False
        target = Path(project_dir).expanduser()
        try:
            target = target.resolve()
        except OSError as exc:
            self.errorOccurred.emit(f"无法定位项目目录：{exc}")
            return False
        if not (target / "project.json").exists():
            self.errorOccurred.emit(f"这不是一个项目文件夹（缺少 project.json）：\n{target}")
            return False
        app_dir = self.store.app_dir.resolve()
        if target == app_dir or target.parent == target:
            self.errorOccurred.emit("拒绝删除应用数据目录或磁盘根目录。")
            return False

        is_current = (self.project_store is not None
                      and os.path.normcase(str(self.project_store.dir))
                      == os.path.normcase(str(target)))
        size, files = dir_size(target)
        if is_current:
            self._save_timer.stop()
            self.stop()
            self.engine.shutdown()          # 释放 FLAC 句柄，否则 Windows 无法删除

        try:
            shutil.rmtree(target)
        except OSError as exc:
            log.warning("删除项目失败：%s", exc)
            self.errorOccurred.emit(f"删除项目失败：\n{friendly_error(exc)}")
            return False

        self.forget_recent(target)
        if is_current:
            self.project = None
            self.project_store = None
            self._resolved = None
            self.projectChanged.emit(None)
            self.mixChanged.emit(None)
        self.statusChanged.emit(
            f"已删除项目 {target.name}：释放 {size / (1024 * 1024):.1f} MB，{files} 个文件")
        return True

    # ---------- 模型状态（FR-207 / FR-702） ----------
    def model_report(self) -> list[ModelStatus]:
        registry = build_registry(self.root, self.adapter.models_dir)
        return [inspect(spec) for spec in registry]

    # ---------- 自检（FR-801） ----------
    def selfcheck(self) -> list[CheckResult]:
        return run_selfcheck(self.root, self.adapter.models_dir,
                             self.store.app_dir, self.settings.ffmpeg_path)

    def mark_selfcheck_done(self) -> None:
        if not self.settings.selfcheck_done:
            self.settings.selfcheck_done = True
            self._save_settings()

    def save_settings(self) -> None:
        self._save_settings()

    # ---------- 磁盘占用（FR-604） ----------
    def usage_report(self) -> list[UsageItem]:
        if self.project is None or self.project_store is None:
            return []
        return project_usage(self.project, self.project_store.dir)

    def clear_cache(self) -> bool:
        """清空项目的 cache/（波形包络，下次打开会重新生成）。"""
        if self.project_store is None:
            return False
        path = self.project_store.dir / "cache"
        size, files = dir_size(path)
        if not files:
            return False
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
        self.statusChanged.emit(f"已清空波形缓存，释放 {size / (1024 * 1024):.1f} MB")
        return True

    def clear_exports(self) -> bool:
        """清空项目的 exports/ 目录。"""
        if self.project_store is None:
            return False
        path = self.project_store.dir / "exports"
        size, files = dir_size(path)
        if not files:
            return False
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
        self.statusChanged.emit(f"已清空导出目录，释放 {size / (1024 * 1024):.1f} MB")
        return True

    def remove_separation_node(self, node_key: str) -> bool:
        """删除某一级分离结果（连同子节点与磁盘文件），用于释放空间。

        删除鼓组细分的子节点时，父节点原来的 `drums` 轨会重新参与混音——
        因为一级分离的文件一直保留着。
        """
        if self.project is None or self.project_store is None:
            self.errorOccurred.emit("还没有打开的项目。")
            return False
        if self._is_busy():
            self.errorOccurred.emit("有任务在进行中，请稍后再删除。")
            return False

        found = self._find_node(node_key)
        if found is None:
            self.errorOccurred.emit("找不到这一级分离结果（可能已被删除）。")
            return False
        parent, key, node = found

        removed_keys = [k for k, _n in self._walk_nodes(key, node)]
        dirs = {self._node_dir(node)}
        for _k, child in self._walk_nodes(key, node):
            if child is not node:
                dirs.add(self._node_dir(child))

        # 从树里摘掉
        if parent is None:
            self.project.stems.pop(key, None)
        else:
            parent.children.pop(key, None)

        # 清理这些节点对应的混音状态键
        for removed in removed_keys:
            for track_key in list(self.project.mix.tracks):
                if track_key == removed or track_key.startswith(removed + ":"):
                    self.project.mix.tracks.pop(track_key, None)

        # 只删除不再被其它节点引用的目录，且必须位于项目目录内
        still_used = {self._node_dir(n) for n in self._collect_all_nodes()}
        freed = 0
        for path in dirs:
            if path in still_used:
                continue
            freed += self._delete_tree(path)

        self.pause()
        try:
            self.project_store.save(self.project)
        except ProjectError as exc:
            self.errorOccurred.emit(f"项目保存失败：{exc}")
        self._refresh_mix(reload_engine=True)
        self.statusChanged.emit(
            f"已删除 {key}，释放 {freed / (1024 * 1024):.1f} MB")
        return True

    def _walk_nodes(self, key: str, node: StemNode):
        yield key, node
        for child_key, child in node.children.items():
            yield from self._walk_nodes(child_key, child)

    def _find_node(self, node_key: str, node: StemNode | None = None,
                   parent: StemNode | None = None):
        """返回 (父节点或 None, 节点 key, 节点)。"""
        table = self.project.stems.items() if node is None else node.children.items()
        for key, current in table:
            if key == node_key:
                return parent, key, current
            found = self._find_node(node_key, current, current)
            if found is not None:
                return found
        return None

    def _collect_all_nodes(self) -> list[StemNode]:
        out: list[StemNode] = []

        def walk(node: StemNode) -> None:
            out.append(node)
            for child in node.children.values():
                walk(child)

        for node in self.project.stems.values():
            walk(node)
        return out

    def _node_dir(self, node: StemNode) -> Path:
        assert self.project_store is not None
        return node_dir(self.project_store.dir, node)

    def _delete_tree(self, path: Path) -> int:
        """删除项目内的一棵目录树，返回释放的字节数（越界一律拒绝）。"""
        assert self.project_store is not None
        project_dir = self.project_store.dir.resolve()
        target = Path(path).resolve()
        if target == project_dir or project_dir not in target.parents:
            log.warning("拒绝删除项目目录之外/根目录：%s", target)
            return 0
        if target.name == "stems" or target.name == "original":
            log.warning("拒绝删除公共目录：%s", target)
            return 0
        size, _files = dir_size(target)
        shutil.rmtree(target, ignore_errors=True)
        log.info("已删除 %s（%.1f MB）", target, size / (1024 * 1024))
        return size


    def save_project(self) -> None:
        if self.project is None or self.project_store is None:
            return
        self.project.touch()
        try:
            self.project_store.save(self.project)
        except ProjectError as exc:
            log.warning("项目保存失败：%s", exc)
            self.errorOccurred.emit(f"项目保存失败：{exc}")

    # ---------- 设置 ----------
    def apply_settings(self, settings: Settings) -> None:
        old_device = self.settings.output_device
        self.settings = settings
        self.adapter.device = settings.device
        self.drum_adapter.device = settings.device
        self._save_settings()
        if settings.output_device != old_device:
            self._rebuild_engine()
        self.statusChanged.emit("设置已保存")

    def _save_settings(self) -> None:
        try:
            self.store.save(self.settings)
        except OSError:
            log.warning("设置保存失败", exc_info=True)

    def _rebuild_engine(self) -> None:
        was_playing = self.engine.is_playing
        self.engine.shutdown()
        self.engine = AudioEngine(device=self.settings.output_device)
        self._wire_engine()
        if self._resolved is not None and self._resolved.tracks:
            self.engine.load(self._resolved)
            if was_playing:
                self.engine.play()

    # ---------- 生命周期 ----------
    def shutdown(self) -> None:
        """窗口关闭时调用：停播放、存项目、收尾后台任务。"""
        self._save_timer.stop()
        try:
            self.stop()
        except Exception:
            pass
        self.save_project()
        if self.job is not None and self.job.isRunning():
            self.job.cancel()
            self.job.wait(15_000)     # 等子进程终止，避免带着运行中的线程退出
        if self.export_job is not None and self.export_job.isRunning():
            self.export_job.cancel()
            self.export_job.wait(5_000)
        self.engine.shutdown()
        self._save_settings()

    # ---------- 内部 ----------
    def _is_busy(self) -> bool:
        return ((self.job is not None and self.job.isRunning())
                or (self.export_job is not None and self.export_job.isRunning()))

    def _wire_engine(self) -> None:
        self.engine.stateChanged.connect(self.playbackStateChanged)
        self.engine.positionChanged.connect(self.playbackPositionChanged)
        self.engine.errorOccurred.connect(self.errorOccurred)
        self.engine.finished.connect(lambda: self.statusChanged.emit("播放结束"))

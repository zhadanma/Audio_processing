"""项目的创建、保存、打开与备份恢复（FR-104 / FR-601 / NFR-4）。

写入策略：先写 `.bak`（覆盖上一次的备份），再以临时文件 + `os.replace` 原子替换
主文件，最后回读校验。任何一步失败都不会留下半写坏的 project.json。
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from pydantic import ValidationError

from app.project.schema import Project, SourceInfo

PROJECT_FILE = "project.json"
BACKUP_FILE = "project.json.bak"
SUBDIRS = ("original", "stems", "cache", "exports")


class ProjectError(RuntimeError):
    """项目读写失败的统一异常（UI 侧映射为可行动提示）。"""


def safe_dir_name(name: str) -> str:
    """把项目名清洗成合法目录名。"""
    bad = '<>:"/\\|?*'
    cleaned = "".join("_" if c in bad else c for c in name).strip().strip(".")
    return cleaned[:80] or "未命名项目"


class ProjectStore:
    """一个项目 = 一个自包含文件夹。"""

    def __init__(self, project_dir: Path) -> None:
        self.dir = Path(project_dir)
        self.path = self.dir / PROJECT_FILE
        self.backup = self.dir / BACKUP_FILE

    # ---------- 创建 ----------
    @classmethod
    def create(cls, parent_dir: Path, name: str, source: SourceInfo,
               overwrite: bool = False) -> tuple["ProjectStore", Project]:
        project_dir = Path(parent_dir) / safe_dir_name(name)
        if project_dir.exists() and any(project_dir.iterdir()) and not overwrite:
            raise ProjectError(f"目录已存在且非空：{project_dir}")
        if overwrite and (project_dir / PROJECT_FILE).exists():
            # 同名项目重新导入：新 project.json 里没有任何 stem 节点，
            # 旧分轨/缓存就成了没人引用的"隐形占用"（一个项目能有几百 MB）。
            # 只清这两个目录；original/ 与 exports/ 是用户文件，不动。
            for sub in ("stems", "cache"):
                shutil.rmtree(project_dir / sub, ignore_errors=True)
        for sub in SUBDIRS:
            (project_dir / sub).mkdir(parents=True, exist_ok=True)

        store = cls(project_dir)
        project = Project(name=name, source=source)
        store.save(project)
        return store, project

    # ---------- 读取 ----------
    def load(self) -> Project:
        """读取项目；主文件损坏时尝试 `.bak`（NFR-4）。"""
        for candidate, label in ((self.path, "主文件"), (self.backup, "备份")):
            if not candidate.exists():
                continue
            try:
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                return Project.model_validate(raw)
            except (OSError, ValueError, ValidationError) as exc:
                if candidate is self.path and self.backup.exists():
                    continue          # 主文件坏了，试备份
                raise ProjectError(f"项目文件损坏（{label}）：{exc}") from exc
        raise ProjectError(f"未找到项目文件：{self.path}")

    # ---------- 保存 ----------
    def save(self, project: Project) -> None:
        project.touch()
        payload = project.model_dump_json(indent=2)

        self.dir.mkdir(parents=True, exist_ok=True)
        # 1) 备份现有主文件
        if self.path.exists():
            try:
                shutil.copy2(self.path, self.backup)
            except OSError:
                pass
        # 2) 临时文件 + 原子替换
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, self.path)
        # 3) 回读校验
        try:
            Project.model_validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, ValidationError) as exc:
            raise ProjectError(f"项目保存后校验失败：{exc}") from exc

    # ---------- 便捷方法 ----------
    def rel(self, path: Path) -> str:
        """把绝对路径转成相对项目目录的 POSIX 风格路径（便于项目整体搬迁）。"""
        return Path(path).resolve().relative_to(self.dir.resolve()).as_posix()

    def abspath(self, rel_path: str) -> Path:
        return self.dir / Path(rel_path)

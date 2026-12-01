"""项目数据模型（对应架构 §5.4 的 project.json 结构）。

设计要点：
- 单个 JSON 保存全部元数据，`version` 字段用于未来迁移；
- stem 节点按 `model_id` 分层，key 规则 `<父key>__<model_id>` 保证全局唯一；
- 混音状态与树结构分离，便于"只改混音不动文件"。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

SCHEMA_VERSION = 2


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class SourceInfo(BaseModel):
    """原始素材信息。path 为相对项目目录的相对路径。"""

    path: str
    sha256: str
    duration_s: float
    sample_rate: int
    channels: int
    codec: str = "unknown"


class StemNode(BaseModel):
    """一层分离结果。children 以子节点 key 为键。

    `parent_stem`：该层只替换父节点的**某一条** stem（如 DrumSep 只替换 drums），
    为空表示替换整个父节点。只有被替换的那条父轨让位，其余兄弟轨照常参与混音。

    `peak_scale`：落盘时对整组 stem 施加的统一衰减系数（避免峰值 >1 时削波）。
    播放与导出必须乘 1/peak_scale 还原原始相对电平。
    """

    model_id: str
    parent: str | None = None
    parent_stem: str | None = None
    created_at: str = Field(default_factory=now_iso)
    files: dict[str, str] = Field(default_factory=dict)      # stem_key -> 相对路径
    children: dict[str, "StemNode"] = Field(default_factory=dict)
    peak_scale: float = 1.0


class TrackMix(BaseModel):
    gain_db: float = 0.0
    muted: bool = False
    soloed: bool = False


class MixState(BaseModel):
    tracks: dict[str, TrackMix] = Field(default_factory=dict)
    group_gain_db: dict[str, float] = Field(default_factory=dict)
    master_gain_db: float = 0.0


class Project(BaseModel):
    """project.json 的根结构。"""

    version: int = SCHEMA_VERSION
    id: str = Field(default_factory=new_id)
    name: str
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)
    source: SourceInfo
    stems: dict[str, StemNode] = Field(default_factory=dict)
    mix: MixState = Field(default_factory=MixState)
    active_expansions: list[str] = Field(default_factory=list)

    def touch(self) -> None:
        self.updated_at = now_iso()

    def stem_path(self, project_dir: Path, node_key: str, stem_key: str) -> Path:
        node = self.stems[node_key]
        return Path(project_dir) / node.files[stem_key]

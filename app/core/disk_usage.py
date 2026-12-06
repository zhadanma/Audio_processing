"""磁盘占用统计：按项目内的目录给用户一份"谁占了空间"的清单（FR-604）。

只做只读扫描，删除动作由控制器负责（要同时改 project.json）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.project.schema import Project, StemNode

# 与项目无关的杂项归类
OTHER_LABEL = "其他（缓存/临时）"


@dataclass(frozen=True)
class UsageItem:
    key: str                 # 节点 key / "original" / "exports" / "other"
    label: str
    path: Path
    size_bytes: int
    files: int
    kind: str                # node | original | exports | other
    removable: bool


def dir_size(path: Path) -> tuple[int, int]:
    """返回 (字节数, 文件数)；目录不存在返回 (0, 0)。"""
    if not path.exists():
        return 0, 0
    total = 0
    count = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
                count += 1
        except OSError:      # 文件被占用/权限问题：跳过而不是让对话框炸掉
            continue
    return total, count


def node_dir(project_dir: Path, node: StemNode) -> Path:
    """节点对应的磁盘目录（取第一轨的父目录，如 stems/bs_roformer_sw6）。"""
    for rel in node.files.values():
        return (Path(project_dir) / rel).parent
    return Path(project_dir)


def project_usage(project: Project, project_dir: Path) -> list[UsageItem]:
    """列出项目内各块的占用，按体积从大到小。"""
    project_dir = Path(project_dir)
    items: list[UsageItem] = []

    known: set[Path] = set()

    def add_node(key: str, node: StemNode) -> None:
        path = node_dir(project_dir, node)
        if path in known:
            return
        known.add(path)
        size, files = dir_size(path)
        items.append(UsageItem(
            key=key,
            label=f"{node.model_id}（{len(node.files)} 轨）",
            path=path, size_bytes=size, files=files,
            kind="node", removable=True))

    def walk(key: str, node: StemNode) -> None:
        add_node(key, node)
        for child_key, child in node.children.items():
            walk(child_key, child)

    for key, node in project.stems.items():
        walk(key, node)

    for key, label, kind in (("original", "原始音频", "original"),
                             ("exports", "导出文件", "exports"),
                             ("cache", "波形缓存", "cache")):
        path = project_dir / key
        size, files = dir_size(path)
        if files:
            items.append(UsageItem(key=key, label=label, path=path,
                                   size_bytes=size, files=files, kind=kind,
                                   removable=(kind in ("exports", "cache"))))

    # 其余文件（project.json、未被节点引用的旧文件等）
    accounted = sum(i.size_bytes for i in items)
    accounted_files = sum(i.files for i in items)
    total, total_files = dir_size(project_dir)
    other = max(0, total - accounted)
    if other:
        items.append(UsageItem(key="other", label=OTHER_LABEL, path=project_dir,
                               size_bytes=other,
                               files=max(0, total_files - accounted_files),
                               kind="other", removable=False))

    items.sort(key=lambda i: i.size_bytes, reverse=True)
    return items


def total_usage(items: list[UsageItem]) -> int:
    return sum(i.size_bytes for i in items)

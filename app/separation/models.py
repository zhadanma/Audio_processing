"""模型清单与状态检查（FR-207 / FR-702 的离线形态）。

本版本权重随项目分发（`models/` 与 `vendor/msst/configs/`），不需要联网下载；
这里只负责"有没有、全不全、放哪"，供模型管理界面展示与排错。

文件大小用于发现"下载/复制中断"，SHA256 与 docs/model-manifest.md 一致，
可据此手工复核（界面里的「校验」按钮就是按这个跑的）。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class ModelFile:
    label: str
    path: Path
    expected_bytes: int | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class ModelSpec:
    key: str
    name: str
    purpose: str
    files: tuple[ModelFile, ...]
    wired: bool = True           # 是否已接入应用（预留：将来加回退模型时用）
    license_note: str = ""


@dataclass(frozen=True)
class ModelStatus:
    spec: ModelSpec
    ready: bool
    problems: tuple[str, ...]     # 缺失 / 大小不符
    size_bytes: int

    @property
    def key(self) -> str:
        return self.spec.key

    def summary(self) -> str:
        if not self.spec.wired:
            return "未接入"
        if self.ready:
            return "就绪"
        return "缺失" if any("缺少" in p for p in self.problems) else "异常"


def _sha(name: str) -> str:
    return {
        "sw6": "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e",
        "drumsep": "aefaa8543c9b9c75e22f5f32b53ab86dfe416457849af1383ff1aef83401423f",
    }[name]


def build_registry(root: Path, models_dir: Path) -> list[ModelSpec]:
    """按项目布局构造模型清单（路径随 `models_dir` 变化）。

    只列**真正参与分离**的两个模型。M0 选型阶段用过的备选
    （htdemucs_6s、BS-RoFormer 2 轨）已随权重一起移除：它们的适配器从未接入，
    留着只会让"模型缺失"的提示变吵，还平白占 ~660 MB。
    """
    root = Path(root)
    models = Path(models_dir)
    msst = root / "vendor" / "msst"

    return [
        ModelSpec(
            key="bs_roformer_sw6",
            name="BS-RoFormer 6 轨",
            purpose="一级分离（人声/鼓/贝斯/吉他/钢琴/其他）",
            files=(
                ModelFile("配置", models / "roformer" / "sw6" / "config.yaml", 4613),
                ModelFile("权重", models / "roformer" / "sw6" / "model.ckpt",
                          699412152, _sha("sw6")),
            ),
            license_note="许可 unknown，发布前必须澄清（M0-1）",
        ),
        ModelSpec(
            key="drumsep_htdemucs",
            name="DrumSep（DrumSep HDemucs）",
            purpose="鼓组细分（底鼓/军鼓/嗵鼓/镲片）",
            files=(
                ModelFile("配置", msst / "configs" / "config_drumsep.yaml", None),
                ModelFile("权重", models / "drumsep" / "model_drumsep_htdemucs.th",
                          167400043, _sha("drumsep")),
            ),
            license_note="以权重发布页为准，待复核",
        ),
    ]


def inspect(spec: ModelSpec) -> ModelStatus:
    """检查模型文件是否齐全、大小是否与清单一致。"""
    problems: list[str] = []
    total = 0
    for item in spec.files:
        path = Path(item.path)
        if not path.exists():
            problems.append(f"缺少{item.label}：{path}")
            continue
        size = path.stat().st_size
        total += size
        if item.expected_bytes is not None and size != item.expected_bytes:
            problems.append(
                f"{item.label}大小不符：{size} 字节，清单 {item.expected_bytes} 字节")
    ready = not problems
    return ModelStatus(spec=spec, ready=ready, problems=tuple(problems),
                       size_bytes=total)


def verify_sha256(path: Path, expected: str) -> bool:
    """按块计算 SHA256，和清单比对（用于手工/界面校验）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest().lower() == expected.lower()

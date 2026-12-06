"""混音参数解析：把项目树 + M/S/增益换算成每条叶子轨的有效参数。

规则（需求 §3.3.1 / §3.3.2）：

- 叶子轨有效增益 = 自身增益 × 所有祖先组增益
- 有效静音 = 自身或**任一祖先**被静音
- 任意轨独奏时，只有独奏轨（及独奏组的全部后代）发声；静音优先级更高
  （静音 + 独奏 = 不发声）
- 另乘 `1/peak_scale`：分离落盘时为避免削波对整组做过统一衰减，
  播放/导出必须还原原始相对电平

M1 只有一级（6 轨平铺），但这里按树实现，M2 的级联细分无需改混音数学。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from app.core.eq import EqParams
from app.project.schema import EqState, MixState, Project, StemNode, TrackMix

# 叶子轨在 MixState.tracks 里的键前缀；组用 node_key 本身作键
LEAF_SEP = ":"

# 还没分离时，用原始音频当作"预览轨"，让用户可以看波形、试听整首歌
SOURCE_KEY = "source:original"
SOURCE_NODE = "source"
SOURCE_STEM = "original"


def leaf_key(node_key: str, stem_key: str) -> str:
    return f"{node_key}{LEAF_SEP}{stem_key}"


def db_to_linear(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def linear_to_db(value: float) -> float:
    if value <= 1e-9:
        return -60.0
    return float(20.0 * math.log10(value))


@dataclass(frozen=True)
class TrackSpec:
    """一条叶子轨的静态信息（与混音状态无关）。"""

    key: str                              # MixState 里的键：`<node_key>:<stem_key>`
    node_key: str
    stem_key: str
    label: str
    path: Path
    peak_scale: float = 1.0
    ancestors: tuple[str, ...] = ()       # 从近到远的祖先组键


@dataclass(frozen=True)
class ResolvedTrack:
    """叶子轨的有效播放参数。"""

    spec: TrackSpec
    gain_db: float          # 已含祖组增益
    muted: bool             # 已含祖组静音
    soloed: bool            # 自身或祖组独奏
    audible: bool
    eq: EqParams = EqParams()   # 该轨自己的 5 段 EQ（组行没有 EQ，不向下继承）

    @property
    def key(self) -> str:
        return self.spec.key

    @property
    def path(self) -> Path:
        return self.spec.path

    @property
    def label(self) -> str:
        return self.spec.label

    @property
    def linear_gain(self) -> float:
        """含 peak_scale 还原的总线性增益。"""
        return db_to_linear(self.gain_db) / max(self.spec.peak_scale, 1e-6)

    @property
    def linear_gain_db(self) -> float:
        """`linear_gain` 的 dB 形式，供 Mixer（只认 dB）直接使用。"""
        return linear_to_db(self.linear_gain)


@dataclass(frozen=True)
class ResolvedMix:
    tracks: tuple[ResolvedTrack, ...]
    any_solo: bool
    master_gain_db: float
    duration_s: float
    sample_rate: int

    @property
    def audible_tracks(self) -> tuple[ResolvedTrack, ...]:
        return tuple(t for t in self.tracks if t.audible)

    def track(self, key: str) -> ResolvedTrack | None:
        for t in self.tracks:
            if t.key == key:
                return t
        return None


def _mix_of(mix: MixState, key: str) -> TrackMix:
    return mix.tracks.get(key) or TrackMix()


def collect_specs(project: Project, project_dir: Path) -> list[TrackSpec]:
    """展开项目树，按 DFS 顺序返回全部叶子轨。

    - 子节点带 `parent_stem` 时只替换父节点的这一条 stem（如 DrumSep 替换 drums），
      其余兄弟轨照常参与混音；被替换的那条 stem 变成"组"，其增益/静音/独奏
      经由 `ancestors` 作用于子轨（FR-308）。
    - 子节点不带 `parent_stem` 时替换整个父节点（父节点降级为组头）。
    """
    specs: list[TrackSpec] = []
    seen: set[str] = set()
    base = Path(project_dir)

    def walk(node_key: str, node: StemNode, ancestors: tuple[str, ...]) -> None:
        if node_key in seen:          # 防御重复键/自引用的坏项目文件
            return
        seen.add(node_key)
        replaced = {child.parent_stem for child in node.children.values()
                    if child.parent_stem}
        if any(child.parent_stem is None for child in node.children.values()):
            replaced = set(node.files)      # 整节点替换：父轨全部让位
        for stem_key, rel in node.files.items():
            if stem_key in replaced:
                continue
            specs.append(TrackSpec(
                key=leaf_key(node_key, stem_key),
                node_key=node_key,
                stem_key=stem_key,
                label=stem_key,
                path=base / rel,
                peak_scale=float(node.peak_scale or 1.0),
                ancestors=ancestors,
            ))
        for child_key, child in node.children.items():
            if child.parent_stem:
                child_ancestors = ancestors + (leaf_key(node_key, child.parent_stem),)
            else:
                child_ancestors = ancestors + (node_key,)
            walk(child_key, child, child_ancestors)

    for node_key, node in project.stems.items():
        walk(node_key, node, ())
    return specs


def source_specs(project: Project, project_dir: Path) -> list[TrackSpec]:
    """还没分离时的"预览轨"：把归一化后的原始音频当作一条轨。

    - 优先用导入时落盘的 `original/normalized.wav`（44.1 kHz / 立体声 / float），
      与分离输入完全一致，波形与播放使用同一份数据；
    - 没有归一化文件时退回项目记录的源文件（老项目 / 手工构造的项目）；
    - 两个都不存在就返回空（界面维持空状态）。
    """
    base = Path(project_dir)
    candidates = [base / "original" / "normalized.wav", base / project.source.path]
    path = next((candidate for candidate in candidates if candidate.exists()), None)
    if path is None:
        return []
    return [TrackSpec(key=SOURCE_KEY, node_key=SOURCE_NODE, stem_key=SOURCE_STEM,
                      label=SOURCE_STEM, path=path, peak_scale=1.0, ancestors=())]


def resolve_mix(project: Project, project_dir: Path,
                master_gain_db: float | None = None) -> ResolvedMix:
    """计算每条叶子轨的有效增益/静音/独奏。"""
    mix = project.mix or MixState()
    specs = collect_specs(project, project_dir)
    if not specs:
        # 还没分离：用原始音频当预览轨，未导入/源文件缺失时为空
        specs = source_specs(project, project_dir)

    # 独奏是全局开关：任意一条轨（含组）独奏，其余全部静音
    any_solo = any(m.soloed for m in mix.tracks.values())

    tracks: list[ResolvedTrack] = []
    for spec in specs:
        own = _mix_of(mix, spec.key)
        muted, soloed, gain_db = own.muted, own.soloed, own.gain_db
        for ancestor_key in spec.ancestors:
            gm = _mix_of(mix, ancestor_key)
            gain_db += gm.gain_db
            muted = muted or gm.muted
            soloed = soloed or gm.soloed
        audible = (not muted) and ((not any_solo) or soloed)
        tracks.append(ResolvedTrack(
            spec=spec, gain_db=gain_db, muted=muted, soloed=soloed,
            audible=audible, eq=own.eq.to_params()))

    return ResolvedMix(
        tracks=tuple(tracks),
        any_solo=any_solo,
        master_gain_db=float(master_gain_db if master_gain_db is not None
                             else mix.master_gain_db),
        duration_s=float(project.source.duration_s),
        sample_rate=int(project.source.sample_rate or 44100),
    )


def update_track_mix(mix: MixState, key: str, *, gain_db: float | None = None,
                     muted: bool | None = None, soloed: bool | None = None) -> None:
    """就地修改一条轨的混音状态（None 表示该字段不变）。"""
    current = mix.tracks.get(key) or TrackMix()
    data = current.model_dump()
    if gain_db is not None:
        data["gain_db"] = max(-60.0, min(12.0, float(gain_db)))
    if muted is not None:
        data["muted"] = bool(muted)
    if soloed is not None:
        data["soloed"] = bool(soloed)
    mix.tracks[key] = TrackMix(**data)


def update_track_eq(mix: MixState, key: str, params: EqParams) -> None:
    """就地替换一条轨的 EQ 参数（越界值由 `EqState.from_params` 夹好）。"""
    current = mix.tracks.get(key) or TrackMix()
    data = current.model_dump()
    data["eq"] = EqState.from_params(params)
    mix.tracks[key] = TrackMix(**data)

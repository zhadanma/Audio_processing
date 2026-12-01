"""一级分离：6 轨 BS-RoFormer（vocals/drums/bass/guitar/piano/other）。

实现在 `MSSTAdapter` 基类里，这里只声明模型身份与文件位置。
"""
from __future__ import annotations

from pathlib import Path

from app.separation.adapters.msst import MSSTAdapter, parse_progress

__all__ = ["RoFormer6Adapter", "parse_progress", "STEM_KEYS"]

STEM_KEYS = ("vocals", "drums", "bass", "guitar", "piano", "other")


class RoFormer6Adapter(MSSTAdapter):
    """BS-RoFormer sw6：一次前向出 6 轨。"""

    model_id = "bs_roformer_sw6"
    model_type = "bs_roformer"
    stems = STEM_KEYS

    def locate(self) -> tuple[Path, Path]:
        base = self.models_dir / "roformer" / "sw6"
        return base / "config.yaml", base / "model.ckpt"

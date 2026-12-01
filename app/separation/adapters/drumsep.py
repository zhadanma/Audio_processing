"""二级细分：DrumSep（kick/snare/toms/cymbals）把鼓组拆成 4 轨。

模型配置在 `vendor/msst/configs/config_drumsep.yaml`，权重在 `models/drumsep/`。
注意配置里默认 `inference.batch_size: 8`、`training.segment: 40`，8 GB 显存上
必须降到 batch 1（M0 实测：batch 8 会打满显存、GPU 100% 但功耗仅 31 W，
二十多分钟没有输出）。基类会按 `batch_size` 自动生成配置副本。
"""
from __future__ import annotations

from pathlib import Path

from app.separation.adapters.msst import MSSTAdapter

DRUM_STEMS = ("kick", "snare", "toms", "cymbals")


class DrumSepAdapter(MSSTAdapter):
    """DrumSep（htdemucs 结构）：输入一条鼓轨，输出 4 条子轨。"""

    model_id = "drumsep_htdemucs"
    model_type = "htdemucs"
    stems = DRUM_STEMS
    default_batch_size = 1

    def locate(self) -> tuple[Path, Path]:
        return (self.msst_dir / "configs" / "config_drumsep.yaml",
                self.models_dir / "drumsep" / "model_drumsep_htdemucs.th")

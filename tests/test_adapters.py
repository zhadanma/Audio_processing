"""适配器：模型路径、命令行构造、batch 配置变体、就绪检查。"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.separation.adapters.drumsep import DRUM_STEMS, DrumSepAdapter
from app.separation.adapters.msst import MSSTAdapter, parse_progress
from app.separation.adapters.roformer6 import STEM_KEYS, RoFormer6Adapter
from app.separation.errors import ModelUnavailable, SimpleCancelToken


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return tmp_path


def test_roformer6_paths(root):
    adapter = RoFormer6Adapter(project_root=root)
    assert adapter.model_id == "bs_roformer_sw6"
    assert adapter.stems == STEM_KEYS
    assert adapter.config == root / "models" / "roformer" / "sw6" / "config.yaml"
    assert adapter.weights == root / "models" / "roformer" / "sw6" / "model.ckpt"


def test_drumsep_paths_and_stems(root):
    adapter = DrumSepAdapter(project_root=root)
    assert adapter.model_id == "drumsep_htdemucs"
    assert adapter.stems == DRUM_STEMS == ("kick", "snare", "toms", "cymbals")
    assert adapter.config == root / "vendor" / "msst" / "configs" / "config_drumsep.yaml"
    assert adapter.weights == root / "models" / "drumsep" / "model_drumsep_htdemucs.th"
    assert adapter.batch_size == 1          # 8 GB 显存的产品默认值


def test_missing_parts_reported(root):
    adapter = RoFormer6Adapter(project_root=root)
    gaps = adapter.missing_parts()
    assert len(gaps) == 3                   # 引擎、配置、权重
    with pytest.raises(ModelUnavailable):
        adapter.ensure_ready(lambda *_a: None, SimpleCancelToken())


def test_build_command_uses_model_type_and_flat_template(root):
    adapter = DrumSepAdapter(project_root=root)
    cmd = adapter.build_command(Path("cfg.yaml"), Path("in"), Path("out"))
    assert cmd[1].endswith("inference.py")
    assert cmd[cmd.index("--model_type") + 1] == "htdemucs"
    assert cmd[cmd.index("--filename_template") + 1] == "{instr}"
    assert "--device_ids" in cmd and "0" in cmd


def test_cpu_device_forces_cpu(root):
    adapter = RoFormer6Adapter(project_root=root, device="cpu")
    cmd = adapter.build_command(Path("cfg.yaml"), Path("in"), Path("out"))
    assert "--force_cpu" in cmd and "--device_ids" not in cmd


def test_batch_override_writes_config_variant(root):
    adapter = DrumSepAdapter(project_root=root)
    cfg = root / "config_drumsep.yaml"
    cfg.write_text("inference:\n  batch_size: 8\n  num_overlap: 4\n"
                   "audio:\n  chunk_size: 1764000\n", encoding="utf-8")
    adapter.config = cfg

    work = root / "work"
    work.mkdir()
    variant = adapter._config_with_batch(work)

    assert variant != cfg and variant.exists()
    from omegaconf import OmegaConf
    loaded = OmegaConf.load(str(variant))
    assert loaded.inference.batch_size == 1
    assert loaded.inference.num_overlap == 4          # 其余字段原样保留
    assert loaded.audio.chunk_size == 1764000


def test_batch_override_skipped_when_already_matching(root):
    adapter = DrumSepAdapter(project_root=root)
    cfg = root / "config.yaml"
    cfg.write_text("inference:\n  batch_size: 1\n", encoding="utf-8")
    adapter.config = cfg
    work = root / "work"
    work.mkdir()
    assert adapter._config_with_batch(work) == cfg


def test_parse_progress_is_exported_from_both_modules():
    assert parse_progress("50%|##") == 50
    from app.separation.adapters import roformer6
    assert roformer6.parse_progress("87%|#####") == 87


def test_msst_base_requires_locate():
    with pytest.raises(NotImplementedError):
        MSSTAdapter(project_root=Path("."))

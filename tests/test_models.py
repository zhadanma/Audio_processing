"""模型清单：路径、状态检查、SHA256 校验；模型管理对话框能正常构建。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from app.separation.models import (
    ModelFile,
    ModelSpec,
    build_registry,
    inspect,
    verify_sha256,
)


def test_registry_paths_follow_models_dir(tmp_path):
    root = Path(__file__).resolve().parents[1]
    models = tmp_path / "custom_models"
    registry = {spec.key: spec for spec in build_registry(root, models)}
    assert set(registry) == {"bs_roformer_sw6", "drumsep_htdemucs",
                             "htdemucs_6s", "bs_roformer_ep317"}
    sw6 = registry["bs_roformer_sw6"]
    assert sw6.files[1].path == models / "roformer" / "sw6" / "model.ckpt"
    # DrumSep 的配置在 vendor/msst 下，不随 models_dir 变化
    assert registry["drumsep_htdemucs"].files[0].path == (
        root / "vendor" / "msst" / "configs" / "config_drumsep.yaml")
    assert registry["htdemucs_6s"].wired is False


def make_spec(tmp_path, *, create: bool = True) -> ModelSpec:
    cfg = tmp_path / "cfg.yaml"
    weights = tmp_path / "model.ckpt"
    if create:
        cfg.write_text("abc", encoding="utf-8")
        weights.write_bytes(b"0123456789")
    return ModelSpec(
        key="demo", name="Demo", purpose="测试",
        files=(ModelFile("配置", cfg, 3), ModelFile("权重", weights, 10,
                                                    hashlib.sha256(b"0123456789").hexdigest())),
    )


def test_inspect_ready_when_files_match(tmp_path):
    status = inspect(make_spec(tmp_path))
    assert status.ready is True
    assert status.summary() == "就绪"
    assert status.size_bytes == 13


def test_inspect_reports_missing_files(tmp_path):
    status = inspect(make_spec(tmp_path, create=False))
    assert status.ready is False
    assert status.summary() == "缺失"
    assert len(status.problems) == 2 and all("缺少" in p for p in status.problems)


def test_inspect_reports_size_mismatch(tmp_path):
    spec = make_spec(tmp_path)
    (tmp_path / "model.ckpt").write_bytes(b"short")
    status = inspect(spec)
    assert status.ready is False
    assert status.summary() == "异常"
    assert any("大小不符" in p for p in status.problems)


def test_verify_sha256(tmp_path):
    path = tmp_path / "blob.bin"
    path.write_bytes(b"hello")
    assert verify_sha256(path, hashlib.sha256(b"hello").hexdigest()) is True
    assert verify_sha256(path, "0" * 64) is False
    assert verify_sha256(path, hashlib.sha256(b"hello").hexdigest().upper()) is True


def test_controller_model_report_has_all_models(tmp_path, qapp):
    from tests.test_controller import make_controller
    controller = make_controller(tmp_path)
    report = controller.model_report()
    assert len(report) == 4
    assert {s.key for s in report} == {"bs_roformer_sw6", "drumsep_htdemucs",
                                       "htdemucs_6s", "bs_roformer_ep317"}
    assert all(s.spec.purpose for s in report)
    controller.shutdown()


def test_models_dialog_builds(tmp_path, qapp):
    from app.ui.models_dialog import ModelsDialog
    from app.separation.models import ModelStatus

    ready = inspect(make_spec(tmp_path))
    missing = inspect(make_spec(tmp_path / "gone", create=False))
    dialog = ModelsDialog([ready, missing], tmp_path)
    assert dialog.table.rowCount() == 2
    dialog.table.setCurrentCell(1, 0)
    assert "缺少" in dialog.detail.text()

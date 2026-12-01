"""错误文案与自检：每条都给"原因 + 建议动作"。"""
from __future__ import annotations

import errno
from pathlib import Path

from app.core.selfcheck import LEVEL_FAIL, LEVEL_OK, LEVEL_WARN, overall_level, run_selfcheck
from app.io.ffmpeg import FFmpegMissing
from app.separation.errors import ModelUnavailable
from app.user_errors import friendly_error, friendly_failure

ROOT = Path(__file__).resolve().parents[1]


# ---------- 错误文案 ----------
def test_ffmpeg_missing_message_is_actionable():
    text = friendly_error(FFmpegMissing("ffmpeg not found"))
    assert "ffmpeg" in text
    assert "vendor/ffmpeg" in text and "设置" in text


def test_model_unavailable_is_passed_through():
    text = friendly_error(ModelUnavailable("模型不完整"))
    assert text == "模型不完整"


def test_cuda_oom_explains_options():
    text = friendly_error(RuntimeError("CUDA out of memory. Tried to allocate 2 GiB"))
    assert "显存" in text and "CPU" in text


def test_disk_full_message():
    text = friendly_error(OSError(errno.ENOSPC, "No space left on device"))
    assert "磁盘" in text


def test_missing_file_message():
    text = friendly_error(FileNotFoundError("D:/x/y.wav"))
    assert "文件不存在" in text


def test_generic_error_is_unchanged():
    assert friendly_error(ValueError("随便什么")) == "随便什么"


def test_friendly_failure_detects_oom_and_empty():
    assert "显存" in friendly_failure("RuntimeError: CUDA out of memory")
    assert "日志" in friendly_failure("")


# ---------- 自检 ----------
def test_selfcheck_returns_all_checks(tmp_path):
    results = run_selfcheck(ROOT, ROOT / "models", tmp_path / "app")
    assert [r.key for r in results] == ["models", "ffmpeg", "audio", "gpu", "disk"]
    assert all(r.label and r.level in (LEVEL_OK, LEVEL_WARN, LEVEL_FAIL) for r in results)
    assert overall_level(results) in (LEVEL_OK, LEVEL_WARN, LEVEL_FAIL)


def test_selfcheck_flags_missing_models(tmp_path):
    results = run_selfcheck(ROOT, tmp_path / "empty_models", tmp_path / "app")
    models = results[0]
    assert models.level == LEVEL_FAIL
    assert "不完整" in models.detail
    assert "model-manifest" in models.action


def test_selfcheck_flags_unwritable_data_dir(tmp_path):
    blocker = tmp_path / "blocked"
    blocker.write_text("x", encoding="utf-8")
    results = run_selfcheck(ROOT, ROOT / "models", blocker / "app")
    disk = next(r for r in results if r.key == "disk")
    assert disk.level == LEVEL_FAIL


def test_selfcheck_flags_missing_ffmpeg(tmp_path, monkeypatch):
    from app.core import selfcheck as module
    monkeypatch.setattr(module, "find_binary", lambda *a, **k: None)
    results = module.run_selfcheck(ROOT, ROOT / "models", tmp_path / "app")
    ffmpeg = next(r for r in results if r.key == "ffmpeg")
    assert ffmpeg.level == LEVEL_FAIL
    assert "vendor/ffmpeg" in ffmpeg.action


# ---------- 对话框 ----------
def test_selfcheck_dialog_runs_and_reruns(tmp_path, qapp):
    from app.ui.selfcheck_dialog import SelfcheckDialog

    calls = {"n": 0}

    def rerun():
        calls["n"] += 1
        return run_selfcheck(ROOT, ROOT / "models", tmp_path / "app2")

    dialog = SelfcheckDialog(run_selfcheck(ROOT, ROOT / "models", tmp_path / "app"),
                             rerun_fn=rerun)
    assert dialog.table.rowCount() == 5
    dialog._on_rerun()
    assert calls["n"] == 1
    assert dialog.table.rowCount() == 5


def test_about_dialog_lists_components_and_models(tmp_path, qapp):
    from app.separation.models import build_registry
    from app.ui.about_dialog import AboutDialog

    models = build_registry(ROOT, ROOT / "models")
    dialog = AboutDialog(models, tmp_path / "logs", tmp_path / "data")
    assert dialog.windowTitle().startswith("关于")

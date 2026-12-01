"""SeparationJob 的线程/信号行为（用替身适配器，不跑 GPU）。"""
from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.separation.errors import SeparationCancelled, SimpleCancelToken  # noqa: E402
from app.separation.job import SeparationJob  # noqa: E402


class FakeAdapter:
    model_id = "fake"
    output_stems = ("vocals", "drums")

    def __init__(self, delay: float = 0.0, cancel_after: int | None = None) -> None:
        self.delay = delay
        self.cancel_after = cancel_after
        self.calls = 0

    def ensure_ready(self, progress, cancel) -> None:
        progress(0.01, "ready")

    def separate(self, input_wav, out_dir, progress, cancel):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(4):
            if cancel.is_set():
                raise SeparationCancelled("cancelled")
            time.sleep(self.delay)
            progress((i + 1) / 4, f"step {i + 1}")
        paths = {}
        for key in self.output_stems:
            p = out_dir / f"{key}.flac"
            p.write_bytes(b"fake")
            paths[key] = p
        return paths


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _run(job: SeparationJob, timeout_ms: int = 5000) -> dict:
    loop = QEventLoop()
    state: dict = {}
    job.signals.finished.connect(lambda p: (state.update(ok=len(p)), loop.quit()))
    job.signals.failed.connect(lambda m: (state.update(err=m), loop.quit()))
    job.signals.cancelled.connect(lambda: (state.update(cancelled=True), loop.quit()))
    QTimer.singleShot(timeout_ms, loop.quit)
    job.start()
    loop.exec()
    job.wait(2000)
    return state


def test_finishes_and_reports_outputs(qapp, tmp_path):
    job = SeparationJob(FakeAdapter(), tmp_path / "in.wav", tmp_path / "out")
    state = _run(job)
    assert state.get("ok") == 2
    assert (tmp_path / "out" / "vocals.flac").exists()


def test_cancel_propagates(qapp, tmp_path):
    adapter = FakeAdapter(delay=0.05)
    job = SeparationJob(adapter, tmp_path / "in.wav", tmp_path / "out")
    # 起跑后立刻取消
    loop = QEventLoop()
    state: dict = {}
    job.signals.cancelled.connect(lambda: (state.update(cancelled=True), loop.quit()))
    job.signals.finished.connect(lambda p: loop.quit())
    QTimer.singleShot(60, job.cancel)
    QTimer.singleShot(5000, loop.quit)
    job.start()
    loop.exec()
    job.wait(2000)
    assert state.get("cancelled") is True


def test_failure_is_reported_not_raised(qapp, tmp_path):
    class Boom(FakeAdapter):
        def separate(self, *a, **kw):
            raise RuntimeError("boom")

    job = SeparationJob(Boom(), tmp_path / "in.wav", tmp_path / "out")
    state = _run(job)
    assert "boom" in state.get("err", "")

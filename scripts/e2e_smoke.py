"""端到端冒烟：导入 → 分离 → 波形 → 播放混音 → 导出（offscreen，无人工交互）。

用法：
    $env:QT_QPA_PLATFORM='offscreen'
    .\\runtime\\python\\python.exe -u scripts/e2e_smoke.py [音频文件] [超时秒数]

退出码 0 表示全流程通过；非 0 表示失败（打印原因）。
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from app.core.mix_params import leaf_key
from app.core.mixdown import build_mixer
from app.settings import SettingsStore
from app.ui import main_window as main_window_module
from app.ui.main_window import MainWindow

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".scratch" / "m1"


class SilentMessageBox:
    """离屏冒烟里替换 QMessageBox：模态框会一直等人点，脚本会挂死。"""

    @staticmethod
    def information(*args, **kwargs) -> None:
        print(f"  dialog: {args[1] if len(args) > 1 else ''}", flush=True)

    @staticmethod
    def warning(*args, **kwargs) -> None:
        print(f"  warning: {args[2] if len(args) > 2 else args}", flush=True)

    @staticmethod
    def about(*args, **kwargs) -> None:
        pass

    @staticmethod
    def critical(*args, **kwargs) -> None:
        print(f"  critical: {args[2] if len(args) > 2 else args}", flush=True)


def wait_for(signal, timeout_s: float) -> dict:
    """跑事件循环直到 signal 触发或超时。"""
    loop = QEventLoop()
    result: dict = {}
    signal.connect(lambda *args: (result.update(args=args), loop.quit()))
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(int(timeout_s * 1000))
    loop.exec()
    timer.stop()
    return result


def main(argv: list[str]) -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    (SCRATCH / "logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(threadName)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(SCRATCH / "logs" / "e2e.log", mode="w",
                                      encoding="utf-8")],
        force=True)
    audio = Path(argv[1]) if len(argv) > 1 else ROOT / "songs" / "BENI - 瞳をとじて.mp3"
    timeout_s = float(argv[2]) if len(argv) > 2 else 420.0
    app_dir = SCRATCH / "app"
    if app_dir.exists():
        import shutil
        shutil.rmtree(app_dir)

    app = QApplication(sys.argv[:1])
    store = SettingsStore(app_dir=app_dir)
    settings = store.load()
    settings.selfcheck_done = True      # 冒烟脚本不走首次运行自检（模态框会卡住无人值守运行）
    controller = AppController(store, settings, project_root=ROOT)
    window = MainWindow(settings, controller)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    main_window_module.QMessageBox = SilentMessageBox
    window.show()
    print("stage: 窗口就绪", flush=True)

    t0 = time.perf_counter()
    if not controller.import_file(audio):
        print("FAIL: 导入失败", flush=True)
        return 1
    print(f"stage: 导入完成 {time.perf_counter() - t0:.1f}s "
          f"({controller.project.name}, {controller.project.source.duration_s:.0f}s)",
          flush=True)

    controller.statusChanged.connect(lambda m: print(f"  status: {m}", flush=True))
    controller.progressChanged.connect(
        lambda f, m: print(f"  progress: {f:.2f} {m}", flush=True) if f >= 0.9 else None)

    t1 = time.perf_counter()
    if not controller.start_separation():
        print("FAIL: 分离未启动", flush=True)
        return 1
    result = wait_for(controller.separationFinished, timeout_s)
    elapsed = time.perf_counter() - t1
    if "args" not in result:
        print(f"FAIL: 分离未完成（{elapsed:.1f}s）", flush=True)
        controller.cancel_separation()
        return 1
    print(f"stage: 分离完成 {elapsed:.1f}s", flush=True)

    node = list(controller.project.stems.values())[0]
    print(f"stage: 轨道面板 {len(window.track_panel.rows)} 行，"
          f"进度条 {window.progress.value()}%，peak_scale {node.peak_scale:.3f}", flush=True)

    # 波形：等后台包络算完
    result = wait_for(window._peaks_loader.loaded, 120.0)
    lanes = len(window.waveform._lanes)
    print(f"stage: 波形 {lanes} 轨{'（超时）' if 'args' not in result else ''}", flush=True)

    # 播放链路：用与引擎同一份混音器离线渲染 2 秒
    mix = controller.resolved_mix()
    assert mix is not None and len(mix.tracks) == 6, "解析出的轨道数不对"
    mixer = build_mixer(mix)
    block = mixer.render(44100 * 2)
    rms = float(np.sqrt(np.mean(block ** 2)))
    print(f"stage: 离线混音 2 s，RMS {rms:.4f}，峰值 {float(np.abs(block).max()):.3f}",
          flush=True)
    mixer.close()

    # 静音/独奏：只留人声
    vocals = leaf_key(node.model_id, "vocals")
    for key in node.files:
        if key != "vocals":
            controller.set_track_mix(leaf_key(node.model_id, key), muted=True)
    solo_mix = controller.resolved_mix()
    audible = [t.spec.stem_key for t in solo_mix.audible_tracks]
    print(f"stage: 静音 5 轨后可听 {audible}", flush=True)

    # 导出（后台任务）
    out = SCRATCH / "export" / "smoke_mix.wav"
    if not controller.start_export(out, "wav24", True):
        print("FAIL: 导出未启动", flush=True)
        return 1
    result = wait_for(controller.exportFinished, 180.0)
    if "args" not in result:
        print("FAIL: 导出未完成", flush=True)
        return 1
    exported = result["args"][0]
    size_mb = exported.path.stat().st_size / 1e6
    print(f"stage: 导出 {exported.path.name} {size_mb:.1f} MB，"
          f"峰值 {exported.peak_dbfs:.1f} dBFS，衰减 {exported.applied_scale:.3f}",
          flush=True)

    window.grab().save(str(SCRATCH / "ui_after_m1.png"))
    print("PASS", flush=True)
    controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

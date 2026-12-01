"""端到端冒烟：导入 → 分离 → 项目落盘（offscreen，无人工交互）。

用法：
    $env:QT_QPA_PLATFORM='offscreen'
    .\\runtime\\python\\python.exe -u scripts/e2e_smoke.py [音频文件]

退出码 0 表示全流程通过；非 0 表示失败（打印原因）。
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from app.settings import SettingsStore
from app.ui.main_window import MainWindow


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO,
                        format='%(asctime)s %(threadName)s %(name)s: %(message)s',
                        handlers=[logging.FileHandler('.scratch/m0/e2e_app.log', mode='w', encoding='utf-8')],
                        force=True)
    audio = Path(argv[1]) if len(argv) > 1 else Path(".scratch/m0/clips/clip60_150.wav")
    app_dir = Path(".scratch/m0/_e2e_app")
    timeout_s = float(argv[2]) if len(argv) > 2 else 300.0

    app = QApplication(sys.argv[:1])
    store = SettingsStore(app_dir=app_dir)
    controller = AppController(store, store.load(), project_root=Path("."))
    window = MainWindow(store.load(), controller)
    window.show()
    print("stage: 窗口就绪", flush=True)

    t0 = time.perf_counter()
    if not controller.import_file(audio):
        print("FAIL: 导入失败", flush=True)
        return 1
    print(f"stage: 导入完成 {time.perf_counter() - t0:.1f}s "
          f"({controller.project.name}, {controller.project.source.duration_s}s)", flush=True)

    loop = QEventLoop()
    result: dict = {}
    controller.separationFinished.connect(lambda p: (result.update(ok=True), loop.quit()))
    controller.errorOccurred.connect(lambda m: (result.update(ok=False, msg=m), loop.quit()))
    controller.statusChanged.connect(lambda m: print(f"  status: {m}", flush=True))
    controller.progressChanged.connect(
        lambda f, m: print(f"  progress: {f:.2f} {m}", flush=True) if f >= 0.9 else None)

    if not controller.start_separation():
        print("FAIL: 分离未启动", flush=True)
        return 1
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(int(timeout_s * 1000))

    t1 = time.perf_counter()
    loop.exec()
    elapsed = time.perf_counter() - t1
    if not result.get("ok"):
        print(f"FAIL: 分离未完成（{elapsed:.1f}s）：{result.get('msg', '超时')}", flush=True)
        controller.cancel_separation()
        return 1

    print(f"stage: 分离完成 {elapsed:.1f}s", flush=True)
    node = list(controller.project.stems.values())[0]
    print(f"stage: 轨道树 {window.track_tree.topLevelItemCount()} 行，"
          f"进度条 {window.progress.value()}%，peaks scale {node.peak_scale:.3f}", flush=True)
    flacs = list((controller.project_store.dir / "stems" / node.model_id).glob("*.flac"))
    print(f"stage: 项目 {controller.project_store.dir.name}，"
          f"{len(node.files)} 轨 / {len(flacs)} 个 FLAC", flush=True)
    window.grab().save(str(Path(".scratch/m0/_ui_after_sep.png")))
    print("PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""声卡自检：验证 AudioEngine 能真正打开输出设备并连续出块。

用法：
    .\\runtime\\python\\python.exe scripts/audio_device_check.py

无可用输出设备时打印 SKIP（退出码 0），便于在无头环境里跳过。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from PySide6.QtCore import QCoreApplication

from app.core.audio_engine import AudioEngine
from app.core.mix_params import resolve_mix
from app.project.schema import Project, SourceInfo, StemNode

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".scratch" / "audio_check"


def make_project() -> tuple[Project, Path]:
    WORK.mkdir(parents=True, exist_ok=True)
    sr = 44100
    t = np.arange(sr * 3) / sr
    left = (0.12 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    right = (0.10 * np.sin(2 * np.pi * 660 * t)).astype(np.float32)
    for name, data in (("vocals", left), ("bass", right)):
        sf.write(str(WORK / f"{name}.wav"), np.stack([data, data], axis=1), sr,
                 subtype="PCM_24")
    project = Project(
        name="audio_check",
        source=SourceInfo(path="original/x.wav", sha256="0" * 64, duration_s=3.0,
                          sample_rate=sr, channels=2),
        stems={"test": StemNode(model_id="test", files={
            "vocals": "vocals.wav", "bass": "bass.wav"})},
    )
    return project, WORK


def main() -> int:
    try:
        default_out = sd.query_devices(kind="output")
        print(f"默认输出设备：{default_out['name']}  "
              f"{default_out['default_samplerate']:.0f} Hz", flush=True)
    except Exception as exc:
        print(f"SKIP：没有可用的音频输出设备（{exc}）", flush=True)
        return 0

    app = QCoreApplication(sys.argv[:1])
    project, work = make_project()
    engine = AudioEngine()
    errors: list[str] = []
    engine.errorOccurred.connect(errors.append)

    if not engine.load(resolve_mix(project, work)):
        print(f"FAIL：加载失败 {errors}", flush=True)
        return 1
    print(f"采样率：{engine.sample_rate} Hz，时长 {engine.duration_s:.2f} s", flush=True)

    engine.play()
    if not engine.is_playing:
        print(f"FAIL：无法开始播放 {errors}", flush=True)
        return 1

    deadline = time.time() + 8.0
    while time.time() < deadline and engine.position_s < 1.2:
        app.processEvents()
        time.sleep(0.02)
    first = engine.position_s
    print(f"播放 1.2 s 检查：位置 {first:.2f} s", flush=True)

    # 播放中改增益/静音不应中断（斜坡在回调里完成）
    engine.set_track_gain("test:vocals", -60.0, False)
    engine.set_master_db(-6.0)
    engine.seek(0.5)
    deadline = time.time() + 5.0
    while time.time() < deadline and 0.5 <= engine.position_s < 0.9:
        app.processEvents()
        time.sleep(0.02)
    print(f"seek + 静音后位置 {engine.position_s:.2f} s", flush=True)

    # 暂停/继续：应从上一次位置接着放
    engine.seek(1.0)
    time.sleep(0.2)
    engine.pause()
    paused_at = engine.position_s
    engine.play()
    deadline = time.time() + 4.0
    while time.time() < deadline and engine.position_s < paused_at + 0.3:
        app.processEvents()
        time.sleep(0.02)
    resumed = engine.position_s
    print(f"暂停于 {paused_at:.2f}s，继续后 {resumed:.2f}s（underflow {engine.underruns}）",
          flush=True)

    # A/B 循环：位置继续走、不报错、mixer 不越过 B 点太多
    engine.set_loop(0.5, 1.0)
    engine.set_loop_enabled(True)
    engine.seek(0.6)
    time.sleep(1.5)
    loop_pos = engine.mixer.position_s if engine.mixer else 0.0
    print(f"循环 0.5-1.0s 播放 1.5s 后 mixer 位置 {loop_pos:.2f}s，"
          f"underflow {engine.underruns}", flush=True)
    ok_loop = 0.4 <= loop_pos <= 1.15
    engine.clear_loop()

    engine.stop()
    engine.shutdown()

    ok = (first >= 1.0 and not errors and resumed >= paused_at + 0.25
          and ok_loop and engine.underruns == 0)
    print("PASS" if ok else f"FAIL：{errors}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

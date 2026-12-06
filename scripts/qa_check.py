"""QA 清单自动化（开发计划 §4.2）：能自动跑的项全部跑一遍，其余的给出结论与理由。

用法（离屏，不需要人工点）：
    $env:QT_QPA_PLATFORM='offscreen'
    .\\runtime\\python\\python.exe -u scripts\\qa_check.py [--skip-perf]

输出：控制台表格 + `.scratch/qa/report.md`；有 FAIL 时退出码 1。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".scratch" / "qa"
SONG = ROOT / "songs" / "BENI - 瞳をとじて.mp3"
FFMPEG = ROOT / "vendor" / "ffmpeg" / "ffmpeg.exe"

sys.path.insert(0, str(ROOT))

import numpy as np                     # noqa: E402
import soundfile as sf                 # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer   # noqa: E402
from PySide6.QtWidgets import QApplication      # noqa: E402

from app.controller import AppController        # noqa: E402
from app.core.mix_params import leaf_key, resolve_mix, update_track_mix   # noqa: E402
from app.core.mixdown import export_mix, export_stem   # noqa: E402
from app.io.importer import import_audio        # noqa: E402
from app.project.project_store import ProjectError, ProjectStore   # noqa: E402
from app.project.schema import Project, SourceInfo, StemNode, TrackMix   # noqa: E402
from app.settings import SettingsStore          # noqa: E402
from app.ui.main_window import MainWindow       # noqa: E402

RESULTS: list[tuple[str, str, str]] = []     # (状态, 项目, 详情)


def record(status: str, item: str, detail: str = "") -> None:
    RESULTS.append((status, item, detail))
    print(f"[{status:4s}] {item}" + (f" — {detail}" if detail else ""), flush=True)


def wait_signal(signal, timeout_s: float) -> dict:
    loop = QEventLoop()
    box: dict = {}

    def on(*args):
        box["args"] = args
        loop.quit()

    signal.connect(on)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(int(timeout_s * 1000))
    loop.exec()
    timer.stop()
    try:
        signal.disconnect(on)
    except (RuntimeError, TypeError):
        pass
    return box


def make_controller(app_dir: Path, **setting_overrides) -> AppController:
    store = SettingsStore(app_dir=app_dir)
    settings = store.load()
    settings.selfcheck_done = True
    for key, value in setting_overrides.items():
        setattr(settings, key, value)
    return AppController(store, settings, project_root=ROOT)


def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} 失败：{proc.stderr[-400:]}")


def gen_audio(seconds: float, out: Path, loop: bool = True) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y"]
    if SONG.exists():
        if loop:
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", str(SONG)]
    else:
        # QA 素材缺失时用合成音，保证清单在任何机器上都能跑
        print(f"[warn] 示例歌曲不存在，改用 440 Hz 合成音：{SONG}", flush=True)
        cmd += ["-f", "lavfi", "-i",
                f"sine=frequency=440:sample_rate=44100:duration={seconds}"]
    cmd += ["-t", str(seconds), "-ac", "2", "-ar", "44100",
            "-c:a", "pcm_s16le", str(out)]
    run(cmd)
    return out


# ---------------------------------------------------------------- QA 项
def qa_import_formats(app_dir: Path) -> None:
    """导入 wav/mp3/flac/m4a/ogg 各一；错误格式给提示。"""
    src = gen_audio(6, WORK / "media" / "qa_src.wav")
    variants = [
        (src, "wav"),
        (WORK / "media" / "qa_mp3.mp3", "mp3"),
        (WORK / "media" / "qa_flac.flac", "flac"),
        (WORK / "media" / "qa_m4a.m4a", "m4a"),
        (WORK / "media" / "qa_ogg.ogg", "ogg"),
    ]
    codecs = {"mp3": ["-c:a", "libmp3lame"], "flac": ["-c:a", "flac"],
              "m4a": ["-c:a", "aac"], "ogg": ["-c:a", "libvorbis"]}
    for path, ext in variants[1:]:
        run([str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y",
             "-i", str(src), *codecs[ext], str(path)])

    controller = make_controller(app_dir)
    failures = []
    for path, ext in variants:
        if not controller.import_file(path):
            failures.append(ext)
            continue
        duration = controller.project.source.duration_s
        if abs(duration - 6.0) > 0.15:
            failures.append(f"{ext}(时长 {duration:.1f}s)")
    controller.shutdown()
    if failures:
        record("FAIL", "导入 wav/mp3/flac/m4a/ogg", "失败：" + ", ".join(failures))
    else:
        record("PASS", "导入 wav/mp3/flac/m4a/ogg", "五种格式均可导入，时长一致")

    bad = WORK / "media" / "not_audio.txt"
    bad.write_text("这不是音频", encoding="utf-8")
    controller = make_controller(app_dir / "bad")
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    controller.import_file(bad)
    controller.shutdown()
    ok = bool(errors) and ("不支持" in errors[0] or "格式" in errors[0])
    record("PASS" if ok else "FAIL", "错误格式给出提示",
           (errors[0].splitlines()[-1] if errors else "没有产生错误提示"))


def sample_vram(stop: dict, peak: list[int]) -> None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return
    while not stop.get("stop"):
        try:
            out = subprocess.run(
                [exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
            if out:
                peak[0] = max(peak[0], int(out[0]))
        except Exception:
            pass
        time.sleep(0.5)


def qa_perf(app_dir: Path) -> None:
    """3/6/10 分钟歌曲的分离耗时与显存。"""
    controller = make_controller(app_dir)
    rows = []
    for minutes in (3, 6, 10):
        path = gen_audio(minutes * 60, WORK / "media" / f"qa_{minutes}min.wav")
        if not controller.import_file(path):
            record("FAIL", f"{minutes} 分钟分离", "导入失败")
            controller.shutdown()
            return

        stop: dict = {}
        peak = [0]
        import threading
        sampler = threading.Thread(target=sample_vram, args=(stop, peak), daemon=True)
        sampler.start()

        started = time.perf_counter()
        if not controller.start_separation():
            stop["stop"] = True
            record("FAIL", f"{minutes} 分钟分离", "未启动")
            controller.shutdown()
            return
        box = wait_signal(controller.separationFinished, minutes * 60 * 2)
        elapsed = time.perf_counter() - started
        stop["stop"] = True
        if "args" not in box:
            record("FAIL", f"{minutes} 分钟分离", f"超时（{elapsed:.0f}s）")
            controller.cancel_separation()
            controller.shutdown()
            return
        rows.append((minutes, elapsed, peak[0]))
        print(f"      {minutes} 分钟：{elapsed:.1f}s，显存峰值 {peak[0]} MB", flush=True)

    controller.shutdown()
    if rows:
        detail = "；".join(f"{m}min {e:.0f}s/{v}MB" for m, e, v in rows)
        worst = max(rows, key=lambda r: r[1] / (r[0] * 60))
        ok = worst[1] / (worst[0] * 60) < 0.35        # 0.21 倍基准，留余量
        record("PASS" if ok else "FAIL", "3/6/10 分钟分离耗时与显存", detail)


def qa_cancel(app_dir: Path) -> None:
    controller = make_controller(app_dir)
    controller.import_file(gen_audio(180, WORK / "media" / "qa_cancel.wav"))
    if not controller.start_separation():
        record("FAIL", "分离中取消", "未启动")
        controller.shutdown()
        return
    time.sleep(6)
    controller.cancel_separation()
    deadline = time.time() + 40
    while time.time() < deadline:
        if controller.job is None or not controller.job.isRunning():
            break
        QApplication.processEvents()
        time.sleep(0.1)
    time.sleep(0.5)
    stems = controller.project_store.dir / "stems" / controller.adapter.model_id
    leftovers = [p for p in stems.glob("**/*") if p.is_file()] if stems.exists() else []
    busy = controller.job is not None and controller.job.isRunning()
    mix = controller.resolved_mix()
    track_count = len(mix.tracks) if mix else 0
    controller.shutdown()
    if leftovers or busy:
        record("FAIL", "分离中取消 → 无半成品",
               f"残留 {len(leftovers)} 个文件，busy={busy}")
    else:
        record("PASS", "分离中取消 → 无半成品",
               f"无残留文件，项目仍可用（音轨数 {track_count}）")


def qa_close_during_separation(app_dir: Path) -> None:
    controller = make_controller(app_dir)
    window = MainWindow(controller.settings, controller)
    window.show()
    controller.import_file(gen_audio(180, WORK / "media" / "qa_close.wav"))
    controller.start_separation()
    time.sleep(5)
    started = time.perf_counter()
    window.close()
    elapsed = time.perf_counter() - started
    running = controller.job is not None and controller.job.isRunning()
    stems = controller.project_store.dir / "stems" / controller.adapter.model_id
    leftovers = [p for p in stems.glob("**/*") if p.is_file()] if stems.exists() else []
    if running or leftovers:
        record("FAIL", "分离中关闭窗口", f"任务仍在跑={running}，残留 {len(leftovers)}")
    else:
        reopened = make_controller(app_dir)
        ok = reopened.open_project(controller.project_store.dir)
        reopened.shutdown()
        record("PASS" if ok else "FAIL", "分离中关闭窗口",
               f"取消并释放耗时 {elapsed:.1f}s，项目可重新打开" if ok else "项目打不开")


def qa_slider_storm(app_dir: Path) -> None:
    """播放中快速改增益/静音/独奏，确认不崩、位置继续走。"""
    try:
        import sounddevice as sd
        sd.query_devices(kind="output")
    except Exception as exc:
        record("N-A", "播放中快速拖动滑块", f"无音频输出设备（{exc}）")
        return

    controller = make_controller(WORK / "app_perf")
    controller.open_project(WORK / "app_perf" / "projects" / "qa_3min")
    mix = controller.resolved_mix()
    if mix is None or not mix.tracks:
        record("N-A", "播放中快速拖动滑块", "没有可分轨的素材（需先分离）")
        controller.shutdown()
        return

    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    controller.play()
    time.sleep(0.5)
    start_pos = controller.engine.position_s
    keys = [t.key for t in mix.tracks]
    for i in range(60):
        key = keys[i % len(keys)]
        controller.set_track_mix(key, gain_db=(-12.0 if i % 2 else 6.0),
                                 muted=bool(i % 7 == 0),
                                 soloed=bool(i % 11 == 0))
        time.sleep(0.01)
    time.sleep(0.4)
    end_pos = controller.engine.position_s
    controller.stop()
    # 复位：这一项会故意乱改增益/静音/独奏，不能让状态留在项目里影响后续用例
    for track in (controller.resolved_mix() or mix).tracks:
        controller.set_track_mix(track.key, gain_db=0.0, muted=False, soloed=False)
    controller.save_project()
    controller.shutdown()
    ok = not errors and end_pos > start_pos
    record("PASS" if ok else "FAIL", "播放中快速拖动滑块",
           f"60 次参数变更，位置 {start_pos:.2f}s→{end_pos:.2f}s"
           + (f"，错误 {errors[:2]}" if errors else "，无异常"))


def _build_group_project(tmp: Path) -> Project:
    """鼓组细分后的最小项目：drums 变组，kick 是它的子轨。"""
    (tmp / "stems" / "p").mkdir(parents=True, exist_ok=True)
    (tmp / "stems" / "d").mkdir(parents=True, exist_ok=True)
    for name, path in (("vocals", tmp / "stems" / "p" / "vocals.wav"),
                       ("drums", tmp / "stems" / "p" / "drums.wav"),
                       ("kick", tmp / "stems" / "d" / "kick.wav")):
        sf.write(str(path), np.full((8000, 2), 0.1, np.float32), 8000,
                 subtype="PCM_16")
    child = StemNode(model_id="d", parent="p", parent_stem="drums",
                     files={"kick": "stems/d/kick.wav"})
    parent = StemNode(model_id="p", files={"vocals": "stems/p/vocals.wav",
                                           "drums": "stems/p/drums.wav"},
                      children={"p__d": child})
    return Project(name="G", source=SourceInfo(
        path="x", sha256="0" * 64, duration_s=1.0, sample_rate=8000, channels=2),
        stems={"p": parent})


def qa_truth_table(app_dir: Path) -> None:
    project = _build_group_project(WORK / "truth")
    group = leaf_key("p", "drums")
    child = leaf_key("p__d", "kick")
    vocals = leaf_key("p", "vocals")

    cases = {
        (0, 0, 0, 0): {"vocals", "kick"},
        (1, 0, 0, 0): {"vocals"},
        (0, 0, 1, 0): {"vocals"},
        (0, 0, 0, 1): {"kick"},
        (0, 1, 0, 0): {"kick"},
        (0, 1, 1, 0): set(),
        (1, 0, 0, 1): set(),
        (1, 1, 0, 0): set(),
        (0, 1, 0, 1): {"kick"},
    }
    failures = []
    for (gm, gs, cm, cs), expected in cases.items():
        project.mix.tracks.clear()
        project.mix.tracks[group] = TrackMix(muted=bool(gm), soloed=bool(gs))
        project.mix.tracks[child] = TrackMix(muted=bool(cm), soloed=bool(cs))
        mix = resolve_mix(project, WORK / "truth")
        audible = {("vocals" if t.key == vocals else t.spec.stem_key)
                   for t in mix.audible_tracks}
        if audible != expected:
            failures.append(f"组M{gm}S{gs}/子M{cm}S{cs} 得到 {sorted(audible)}")
    record("PASS" if not failures else "FAIL", "独奏+静音组规则真值表（9 组）",
           "；".join(failures) if failures else "9 种组合全部符合 §3.3.2")


def qa_collapse(app_dir: Path) -> None:
    from app.ui.track_panel import RowSpec, TrackPanel

    panel = TrackPanel()
    specs = [
        RowSpec(key="p:vocals", label="人声"),
        RowSpec(key="p:drums", label="鼓（细分）", is_group=True),
        RowSpec(key="p__d:kick", label="底鼓", depth=1, ancestors=("p:drums",)),
        RowSpec(key="p__d:snare", label="军鼓", depth=1, ancestors=("p:drums",)),
    ]
    panel.set_rows(specs)
    visible_before = [k for k, row in panel.rows.items() if not row.isHidden()]
    panel._on_toggle("p:drums")
    visible_collapsed = [k for k, row in panel.rows.items() if not row.isHidden()]
    panel._on_toggle("p:drums")
    visible_again = [k for k, row in panel.rows.items() if not row.isHidden()]
    ok = (len(visible_before) == 4 and len(visible_collapsed) == 2
          and len(visible_again) == 4)
    record("PASS" if ok else "FAIL", "展开/收起细分组",
           f"展开 {len(visible_before)} 行 → 收起 {len(visible_collapsed)} 行 → 再展开 {len(visible_again)} 行")


def qa_bass_only_vs_stem(app_dir: Path) -> None:
    """静音其余轨导出的混音 == 只导出贝斯单轨（同一份混音数学）。"""
    controller = make_controller(WORK / "app_perf")
    controller.open_project(WORK / "app_perf" / "projects" / "qa_3min")
    mix = controller.resolved_mix()
    bass = leaf_key("bs_roformer_sw6", "bass")
    # 在副本上改混音状态，避免把"只留贝斯"写回项目
    scratch = controller.project.model_copy(deep=True)
    for track in mix.tracks:
        update_track_mix(scratch.mix, track.key, muted=(track.key != bass))
    resolved = resolve_mix(scratch, controller.project_store.dir)
    out_mix = WORK / "cmp" / "bass_mix.wav"
    out_stem = WORK / "cmp" / "bass_stem.wav"
    export_mix(resolved, out_mix, "wav24", normalize_peak=False)
    export_stem(resolved, bass, out_stem, "wav24", apply_gain=True,
                normalize_peak=False)
    controller.shutdown()

    a, _ = sf.read(str(out_mix), dtype="float32")
    b, _ = sf.read(str(out_stem), dtype="float32")
    n = min(len(a), len(b))
    diff = float(np.abs(a[:n] - b[:n]).max())
    record("PASS" if diff < 1e-4 else "FAIL",
           "静音其余轨导出 == 单轨导出贝斯", f"最大样本差 {diff:.2e}")


def qa_reimport_export(app_dir: Path) -> None:
    controller = make_controller(WORK / "app_perf")
    controller.open_project(WORK / "app_perf" / "projects" / "qa_3min")
    resolved = controller.resolved_mix()
    controller.shutdown()

    failures = []
    for fmt, ext in (("wav24", ".wav"), ("flac", ".flac")):
        out = WORK / "reimport" / f"mix{ext}"
        result = export_mix(resolved, out, fmt, normalize_peak=False)
        imported = import_audio(out, WORK / "reimport" / f"proj_{fmt}")
        duration_ok = abs(imported.info.duration_s - result.duration_s) < 0.1
        peak = float(np.abs(imported.audio).max())
        peak_ok = abs(20 * np.log10(max(peak, 1e-9)) - result.peak_dbfs) < 1.0
        if not (duration_ok and peak_ok):
            failures.append(f"{fmt}: 时长差 {imported.info.duration_s - result.duration_s:.2f}s，"
                            f"峰值差 {20 * np.log10(max(peak, 1e-9)) - result.peak_dbfs:.2f} dB")
    normalized = export_mix(resolved, WORK / "reimport" / "norm.wav", "wav24",
                            normalize_peak=True)
    data, _ = sf.read(str(normalized.path), dtype="float32")
    peak_ok = float(np.abs(data).max()) <= 0.995
    if not peak_ok:
        failures.append("归一化后峰值 %.3f 超过 0.995" % float(np.abs(data).max()))

    record("PASS" if not failures else "FAIL", "导出 WAV/FLAC 重新导入校验",
           "；".join(failures) if failures
           else "时长与峰值一致（±0.1 s / ±1 dB），归一化峰值 ≤ 0.995")


def qa_project_recovery(app_dir: Path) -> None:
    store, project = ProjectStore.create(WORK / "recovery", "Recover", SourceInfo(
        path="x", sha256="0" * 64, duration_s=1.0, sample_rate=44100, channels=2))
    project.mix.tracks["k"] = TrackMix(gain_db=-3.0)
    store.save(project)
    store.save(project)
    store.path.write_text("{ 坏掉的 json", encoding="utf-8")
    try:
        recovered = store.load()
        restored = recovered.mix.tracks.get("k") is not None
    except Exception as exc:
        restored = False
        recovered = None
        print("      recovery error:", exc, flush=True)

    store2, project2 = ProjectStore.create(WORK / "recovery2", "Dead", SourceInfo(
        path="x", sha256="0" * 64, duration_s=1.0, sample_rate=44100, channels=2))
    store2.save(project2)
    store2.save(project2)
    store2.path.write_text("{ 坏", encoding="utf-8")
    store2.backup.write_text("{ 也坏", encoding="utf-8")
    try:
        store2.load()
        gave_error = False
    except ProjectError:
        gave_error = True

    ok = restored and gave_error
    record("PASS" if ok else "FAIL", "损坏 project.json 从 .bak 恢复",
           "单坏可恢复且双坏给出提示" if ok else "恢复行为不符")


def qa_model_missing(app_dir: Path) -> None:
    """模型目录缺失时的行为：明确报错而不是崩溃（本项目不做自动下载）。"""
    empty = WORK / "empty_models"
    empty.mkdir(parents=True, exist_ok=True)
    controller = make_controller(app_dir / "nomodel", models_dir=str(empty))
    controller.import_file(gen_audio(6, WORK / "media" / "qa_nomodel.wav"))
    errors: list[str] = []
    controller.errorOccurred.connect(errors.append)
    controller.start_separation()
    wait_signal(controller.errorOccurred, 30)
    controller.shutdown()
    text = errors[0] if errors else ""
    ok = ("模型不完整" in text or "缺少" in text) and "补齐" in text
    record("PASS" if ok else "FAIL", "模型缺失时分离行为（替代「自动重新下载」）",
           (text.splitlines()[-1] if text else "没有报错"))


def qa_offline(app_dir: Path) -> None:
    """运行时无网络调用：静态扫描 app/ 里的网络模块。"""
    patterns = re.compile(r"(import\s+requests|urllib\.request|http\.client|"
                          r"socket\.socket|aiohttp|httpx)", re.I)
    hits = []
    for path in (ROOT / "app").rglob("*.py"):
        for match in patterns.finditer(path.read_text(encoding="utf-8", errors="replace")):
            hits.append(f"{path.relative_to(ROOT)}:{match.group(0)}")
    # 自检里用 socket 探测端口？没有；这里只允许完全无命中
    record("PASS" if not hits else "FAIL", "断网状态：运行时不访问网络",
           "未发现网络调用" if not hits else "；".join(hits[:4]))


def main(argv: list[str]) -> int:
    skip_perf = "--skip-perf" in argv
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    if not FFMPEG.exists():
        print("FAIL: 找不到内置 ffmpeg", flush=True)
        return 1
    app = QApplication(argv[:1])
    started = time.perf_counter()

    qa_import_formats(WORK / "app_import")
    if skip_perf:
        record("N-A", "3/6/10 分钟分离耗时与显存", "--skip-perf")
        # 仍然要有一个项目供后续用例使用
        controller = make_controller(WORK / "app_perf")
        controller.import_file(gen_audio(180, WORK / "media" / "qa_3min.wav"))
        controller.start_separation()
        wait_signal(controller.separationFinished, 300)
        controller.shutdown()
    else:
        qa_perf(WORK / "app_perf")

    qa_cancel(WORK / "app_cancel")
    qa_close_during_separation(WORK / "app_close")
    qa_slider_storm(WORK / "app_play")
    qa_truth_table(WORK / "app_truth")
    qa_collapse(WORK / "app_collapse")
    qa_bass_only_vs_stem(WORK / "app_bass")
    qa_reimport_export(WORK / "app_reimport")
    qa_project_recovery(WORK / "app_recovery")
    qa_model_missing(WORK / "app_nomodel")
    qa_offline(WORK / "app_offline")

    elapsed = time.perf_counter() - started
    lines = ["# QA 清单执行结果", "",
             f"生成：{time.strftime('%Y-%m-%d %H:%M:%S')}，耗时 {elapsed / 60:.1f} 分钟", "",
             "| 结果 | 检查项 | 详情 |", "|---|---|---|"]
    for status, item, detail in RESULTS:
        lines.append(f"| {status} | {item} | {detail.replace('|', '/')} |")
    report = "\n".join(lines) + "\n"
    (WORK / "report.md").write_text(report, encoding="utf-8")
    print("\n" + report, flush=True)

    failed = [r for r in RESULTS if r[0] == "FAIL"]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))


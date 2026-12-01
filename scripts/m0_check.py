#!/usr/bin/env python
"""M0 验证脚本：环境报告 + MSST(htdemucs_6s) 分离耗时/显存 + 可选 DrumSep 二级验证。

用法:
    python scripts/m0_check.py --input path/to/song.mp3
    python scripts/m0_check.py --synthetic --minutes 4
    python scripts/m0_check.py --synthetic --minutes 4 --drumsep
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / ".scratch" / "m0"
MSST_DIR = ROOT / ".scratch" / "tools" / "msst"

HTDEMUCS_6S = {
    "name": "htdemucs_6s",
    "model_type": "htdemucs",
    "config": MSST_DIR / "configs" / "config_htdemucs_6stems.yaml",
    "weights": ROOT / ".scratch" / "tools" / "demucs_6s.th",
}
DRUMSEP = {
    "name": "drumsep_htdemucs",
    "model_type": "htdemucs",
    "config": MSST_DIR / "configs" / "config_drumsep.yaml",
    "weights": ROOT / ".scratch" / "tools" / "drumsep" / "model_drumsep_htdemucs.th",
}
# 2 轨（Vocals / Instrumental）BS-RoFormer，用于级联的第一级：
# 先用它拿到干净人声与伴奏，再让 htdemucs_6s 只在伴奏上拆 5 轨。
ROFORMER = {
    "name": "bs_roformer_ep317",
    "model_type": "bs_roformer",
    "config": ROOT / ".scratch" / "tools" / "roformer" / "bs_roformer_ep317" / "config.yaml",
    "weights": ROOT / ".scratch" / "tools" / "roformer" / "bs_roformer_ep317" / "model.ckpt",
    "extract_instrumental": True,
}
# 6 轨 BS-RoFormer（bass/drums/other/vocals/guitar/piano）。
# 一次前向出全部 6 轨，六轨求和残差 -30.5 dB（htdemucs_6s 仅 -15.9 dB），
# 耗时约为 htdemucs_6s 的 1.2 倍，远快于"2 轨 RoFormer + htdemucs"的级联。
ROFORMER6 = {
    "name": "bs_roformer_sw6",
    "model_type": "bs_roformer",
    "config": ROOT / ".scratch" / "tools" / "roformer" / "sw6" / "config.yaml",
    "weights": ROOT / ".scratch" / "tools" / "roformer" / "sw6" / "model.ckpt",
}


def env_report(device_arg: str) -> dict:
    import torch

    rep = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "torch_cuda": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
    }
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        rep["gpu"] = props.name
        rep["vram_gb"] = round(props.total_memory / 1024**3, 1)
    rep["device_used"] = "cuda" if (torch.cuda.is_available() and device_arg != "cpu") else "cpu"

    try:
        import sounddevice as sd

        rep["audio_output"] = str(sd.query_devices(kind="output")["name"])
    except Exception as exc:
        rep["audio_output"] = f"unavailable: {exc}"
    return rep


def gen_synthetic(path: Path, minutes: float, sr: int = 44100) -> None:
    """合成一段"有鼓/贝斯/和弦"的测试音频（仅用于计时与流水线验证，不用于质量评估）。"""
    import numpy as np

    total = int(sr * minutes * 60)
    mono = np.zeros(total, dtype=np.float32)
    beat = 0.5  # 120 BPM
    beats = int(total / sr / beat)
    rng = np.random.default_rng(42)

    def add(sig: np.ndarray, at: float) -> None:
        i = int(at * sr)
        if i >= total:
            return
        end = min(i + len(sig), total)
        mono[i:end] += sig[: end - i]

    tt = np.arange(int(sr * 0.4)) / sr
    kick = (np.exp(-tt * 18) * np.sin(2 * np.pi * 55 * tt)).astype(np.float32) * 0.5
    hat_env = np.exp(-np.arange(int(sr * 0.05)) / sr * 60).astype(np.float32)

    bass_notes = [55.0, 55.0, 82.41, 73.42]
    chords = [
        (220.0, 261.63, 329.63),
        (196.0, 246.94, 293.66),
        (174.61, 220.0, 261.63),
        (196.0, 246.94, 329.63),
    ]

    for b in range(beats):
        t0 = b * beat
        add(kick, t0)
        if b % 2 == 1:
            sn = (rng.standard_normal(int(sr * 0.08)) * 0.15).astype(np.float32)
            sn *= np.exp(-np.arange(len(sn)) / sr * 30).astype(np.float32)
            add(sn, t0)
        add((rng.standard_normal(len(hat_env)) * 0.03).astype(np.float32) * hat_env, t0 + beat / 2)

        f = bass_notes[b % 4]
        tb = np.arange(int(sr * 0.45)) / sr
        bass = (0.25 * np.sin(2 * np.pi * f * tb) * np.minimum(1, tb * 20)).astype(np.float32)
        add(bass, t0)

        if b % 2 == 0:
            dur = beat * 2 * 0.9
            tc = np.arange(int(sr * dur)) / sr
            env = np.minimum(1.0, np.minimum(tc * 10, (dur - tc) * 10)).astype(np.float32)
            chord = np.zeros_like(env)
            for cf in chords[(b // 2) % 4]:
                chord += (
                    np.sin(2 * np.pi * cf * tc).astype(np.float32)
                    + 0.3 * np.sin(2 * np.pi * cf * 2 * tc).astype(np.float32)
                )
            add(chord * env * 0.04, t0)

    mono = np.tanh(mono).astype(np.float32)
    stereo = np.stack([mono, mono * 0.9])
    pcm16 = (np.clip(stereo, -1, 1).T * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm16.tobytes())


def audio_info(path: Path) -> dict:
    import soundfile as sf

    info = sf.info(str(path))
    return {
        "path": str(path),
        "duration_s": round(info.duration, 1),
        "sample_rate": info.samplerate,
        "channels": info.channels,
    }


def _vram_sampler(stop: dict, result: dict) -> None:
    peak = 0
    while not stop.get("stop"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            )
            val = int(out.stdout.strip().splitlines()[0])
            peak = max(peak, val)
        except Exception:
            pass
        time.sleep(0.5)
    result["peak_mb"] = peak


def config_variant(src: Path, out_dir: Path, chunk_s: float = 0.0, batch: int = 0,
                   sample_rate: int = 44100, overlap: int = 0, fp32: bool = False) -> Path:
    """生成推理配置变体，用于在显存受限时覆盖 chunk_size / batch_size / num_overlap，
    或把推理精度从 fp16 混合精度切到 fp32（提升弱源清晰度，代价是显存与耗时上升）。

    MSST 的配置里 chunk_size(采样数) 与 inference.batch_size 决定单次前向的音频量：
    DrumSep 默认 40 s × batch 8 = 320 s 音频，在 8 GB 卡上会打满显存并触发
    WDDM 分页颠簸（GPU 100% 但功耗低、耗时暴涨数十倍）。此函数用于降配重测。

    num_overlap 影响分块重叠：demucs 对每个 chunk 独立做归一化，块与块之间的
    增益不一致会表现为"音量时大时小"，提高重叠可显著缓解（代价是耗时线性增加）。
    """
    if not chunk_s and not batch and not overlap and not fp32:
        return src

    from omegaconf import OmegaConf

    cfg = OmegaConf.load(str(src))
    if chunk_s:
        # MSST 的 demucs 分支（model_type=htdemucs）用的是 training.segment（秒），
        # 而 audio.chunk_size（采样数）只对 generic 分支生效，两者都要写。
        cfg.training.segment = int(round(chunk_s))
        cfg.audio.chunk_size = int(round(sample_rate * chunk_s))
    if batch:
        cfg.inference.batch_size = int(batch)
    if overlap:
        cfg.inference.num_overlap = int(overlap)
    if fp32:
        cfg.training.use_amp = False
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / (f"{src.stem}__c{chunk_s or 'def'}s_b{batch or 'def'}"
                     f"_o{overlap or 'def'}{'_fp32' if fp32 else ''}.yaml")
    OmegaConf.save(cfg, str(dst))
    return dst


def run_msst(job: dict, src: Path, out_dir: Path, device: str = "cuda",
             config_path: Path | None = None, tta: bool = False,
             bigshifts: int = 0) -> dict:
    # 所有传给 MSST 的路径必须是绝对路径：子进程的 cwd 会被切到 MSST 目录
    src = Path(src).resolve()
    out_dir = Path(out_dir).resolve()
    in_dir = out_dir / "input"
    stems_dir = out_dir / "stems"
    in_dir.mkdir(parents=True, exist_ok=True)
    stems_dir.mkdir(parents=True, exist_ok=True)
    target = in_dir / src.name
    if target != src:
        shutil.copy2(src, target)

    cmd = [
        sys.executable, str(MSST_DIR / "inference.py"),
        "--model_type", job["model_type"],
        "--config_path", str(Path(config_path or job["config"]).resolve()),
        "--start_check_point", str(Path(job["weights"]).resolve()),
        "--input_folder", str(in_dir),
        "--store_dir", str(stems_dir),
        # MSST 默认模板是 "{file_name}/{instr}"，会为每首歌建一层子目录；
        # 这里改成扁平的 "{instr}.flac"，便于直接按 stem 名取文件
        "--filename_template", "{instr}",
    ]
    if device == "cpu":
        cmd.append("--force_cpu")
    else:
        cmd += ["--device_ids", "0"]
    if tta:
        cmd.append("--use_tta")
    if bigshifts and bigshifts > 1:
        cmd += ["--bigshifts", str(int(bigshifts))]
    if job.get("extract_instrumental"):
        # 2 轨模型的 config 常带 target_instrument（只存目标轨），
        # 用该开关把伴奏轨一并导出
        cmd.append("--extract_instrumental")
    stop: dict = {}
    vram: dict = {}
    sampler = threading.Thread(target=_vram_sampler, args=(stop, vram), daemon=True)
    sampler.start()
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=str(MSST_DIR), capture_output=True, text=True)
        elapsed = time.perf_counter() - t0
    finally:
        stop["stop"] = True
        sampler.join(timeout=3)

    if proc.returncode != 0:
        tail = (proc.stdout + "\n" + proc.stderr)[-3000:]
        raise RuntimeError(f"MSST 推理失败（{job['name']}）:\n{tail}")

    files = sorted(str(p) for p in stems_dir.rglob("*") if p.is_file())
    return {
        "model": job["name"],
        "wall_s": round(elapsed, 1),
        "vram_used_peak_mb": vram.get("peak_mb"),
        "files": files,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="M0 可行性验证（MSST 推理）")
    ap.add_argument("--input", help="输入音频文件")
    ap.add_argument("--synthetic", action="store_true", help="生成合成测试音频")
    ap.add_argument("--minutes", type=float, default=4.0, help="合成音频时长（分钟）")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出目录")
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    ap.add_argument("--drumsep", action="store_true", help="对 drums 轨追加 DrumSep 二级验证")
    ap.add_argument("--cascade", action="store_true",
                    help="级联模式：先 BS-RoFormer 出人声/伴奏，再用 htdemucs_6s 在伴奏上拆 5 轨")
    ap.add_argument("--roformer6", action="store_true",
                    help="（已是默认，保留兼容）用 6 轨 BS-RoFormer 一次出全部六轨")
    ap.add_argument("--demucs6", action="store_true",
                    help="改用 htdemucs_6s 作为一级分离（兼容/CPU 回退/对照）")
    ap.add_argument("--stage1-chunk", type=float, default=0.0,
                    help="阶段1 分块秒数（0=用配置默认）")
    ap.add_argument("--stage1-batch", type=int, default=0,
                    help="阶段1 推理批大小（0=用配置默认；8 GB 显存建议 1）")
    ap.add_argument("--stage1-overlap", type=int, default=0,
                    help="阶段1 分块重叠次数（0=用配置默认；越大越平滑但越慢）")
    ap.add_argument("--stage1-tta", action="store_true",
                    help="阶段1 启用 TTA（时间平移测试增强，耗时翻倍、伪影更少）")
    ap.add_argument("--stage1-fp32", action="store_true",
                    help="阶段1 关闭 fp16 混合精度（use_amp=False），清晰度更好但更慢更占显存")
    ap.add_argument("--stage1-bigshifts", type=int, default=0,
                    help="阶段1 循环时移平均次数（>1 生效，耗时约线性增长、伪影更少）")
    ap.add_argument("--drumsep-chunk", type=float, default=0.0,
                    help="DrumSep 分块秒数（0=用配置默认；8 GB 显存建议 20）")
    ap.add_argument("--drumsep-batch", type=int, default=0,
                    help="DrumSep 推理批大小（0=用配置默认；显存紧张建议 1）")
    ap.add_argument("--reuse-stage1", metavar="DIR",
                    help="跳过阶段1，直接复用该目录下的 drums stem 跑阶段2")
    args = ap.parse_args()

    out_root = Path(args.out).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    report: dict = {"env": env_report(args.device)}

    t_all = time.perf_counter()

    if args.reuse_stage1:
        src = Path(args.reuse_stage1).expanduser().resolve()
        print(f"[m0] 复用阶段1结果: {src}")
        report["input"] = {"reused_stage1": str(src)}
        drums = next((p for p in sorted(src.rglob("drums.*")) if p.is_file()), None)
        if drums is None:
            raise SystemExit(f"在 {src} 下未找到 drums stem")
        print(f"[m0] 鼓轨输入: {drums}（{drums.stat().st_size / 1024**2:.1f} MB）")
        res1 = None
    else:
        if args.synthetic:
            src = out_root / f"synthetic_{args.minutes:g}min.wav"
            print(f"[m0] 生成合成测试音频 {src} ...")
            gen_synthetic(src, args.minutes)
        elif args.input:
            src = Path(args.input).expanduser().resolve()
        else:
            ap.error("需要 --input <音频文件> 或 --synthetic")

        if not src.exists():
            raise SystemExit(f"输入文件不存在: {src}")

        print(f"[m0] 输入音频: {src}")
        report["input"] = audio_info(src)
        print(f"[m0] 时长 {report['input']['duration_s']} s, "
              f"{report['input']['sample_rate']} Hz, {report['input']['channels']} ch")

        stage1_src = src
        vocals_path: Path | None = None

        if not args.demucs6 and not args.cascade:
            # 默认路径：6 轨 BS-RoFormer 一次前向出全部 6 轨。
            # 残差 -30.2 dB（htdemucs_6s 仅 -15.9 dB），耗时约为其 1.2 倍，显存更低。
            print("[m0] 阶段1: BS-RoFormer 六轨分离（默认）...")
            res1 = run_msst(ROFORMER6, src, out_root / "stage1_roformer6",
                            device=report["env"]["device_used"])
            report["roformer6"] = res1
            print(f"[m0]   完成: {res1['wall_s']} s（含模型加载），"
                  f"显存峰值约 {res1['vram_used_peak_mb']} MB")
            for f in res1["files"]:
                info = audio_info(Path(f))
                print(f"[m0]   - {Path(f).name}: {info['duration_s']} s")
        else:
            if args.cascade:
                # 级联：先用 BS-RoFormer（2 轨）分出干净的人声/伴奏，
                # 再让 htdemucs_6s 在"伴奏"上拆鼓/贝斯/吉他/钢琴/其他。
                # 听感上比直接从全曲拆 6 轨更干净（2026-12-01 人工试听结论）。
                print("[m0] 级联阶段0: BS-RoFormer 人声/伴奏二分 ...")
                res0 = run_msst(ROFORMER, src, out_root / "stage0_roformer",
                                device=report["env"]["device_used"])
                report["roformer"] = res0
                print(f"[m0]   完成: {res0['wall_s']} s，显存峰值约 {res0['vram_used_peak_mb']} MB")
                v = next((Path(f) for f in res0["files"]
                          if Path(f).stem.lower().startswith("vocal")), None)
                inst = next((Path(f) for f in res0["files"]
                             if "instrument" in Path(f).name.lower()), None)
                if v is None or inst is None:
                    raise SystemExit("RoFormer 未产出 vocals/instrumental，检查 --extract_instrumental")
                vocals_path = v
                stage1_src = inst
                # 统一成小写文件名，便于后续按 stem key 取用
                fixed = out_root / "stems"
                fixed.mkdir(parents=True, exist_ok=True)
                shutil.copy2(v, fixed / "vocals.wav")
                report["vocals"] = audio_info(v)
                print(f"[m0]   人声轨: {v.name} → stems/vocals.wav")

            print("[m0] 阶段1: htdemucs_6s 六轨分离 ...")
            cfg1 = config_variant(
                HTDEMUCS_6S["config"], out_root / "_configs",
                chunk_s=args.stage1_chunk, batch=args.stage1_batch,
                sample_rate=report["input"].get("sample_rate", 44100) or 44100,
                overlap=args.stage1_overlap, fp32=args.stage1_fp32,
            )
            if cfg1 != HTDEMUCS_6S["config"]:
                print(f"[m0] 阶段1 使用降配配置: {cfg1.name}")
            res1 = run_msst(HTDEMUCS_6S, stage1_src, out_root / "stage1_htdemucs_6s",
                            device=report["env"]["device_used"], config_path=cfg1,
                            tta=args.stage1_tta, bigshifts=args.stage1_bigshifts)
            res1["input"] = str(stage1_src)
            res1["config_used"] = str(cfg1)
            res1["override"] = {"chunk_s": args.stage1_chunk, "batch": args.stage1_batch,
                                "overlap": args.stage1_overlap, "tta": args.stage1_tta,
                                "fp32": args.stage1_fp32, "bigshifts": args.stage1_bigshifts}
            report["htdemucs_6s"] = res1
            print(f"[m0]   完成: {res1['wall_s']} s（含模型加载），显存峰值约 {res1['vram_used_peak_mb']} MB")
            for f in res1["files"]:
                info = audio_info(Path(f))
                print(f"[m0]   - {Path(f).name}: {info['duration_s']} s")

            if args.cascade:
                # 级联成品：RoFormer 的 vocals + htdemucs 的 5 轨，合并到 stems/
                fixed = out_root / "stems"
                fixed.mkdir(parents=True, exist_ok=True)
                for p in res1["files"]:
                    name = Path(p).name
                    if name.lower().startswith("vocal"):
                        continue  # 用 RoFormer 的人声替换
                    shutil.copy2(p, fixed / name)
                report["cascade_stems"] = sorted(str(p) for p in fixed.glob("*.wav"))
                print(f"[m0]   级联成品: {len(report['cascade_stems'])} 轨 → {fixed}")

        drums = next((Path(f) for f in res1["files"] if "drum" in Path(f).name.lower()), None)

    if args.drumsep:
        if drums is None:
            raise SystemExit("未找到 drums stem，无法运行 DrumSep")
        cfg_path = config_variant(
            DRUMSEP["config"], out_root / "_configs",
            chunk_s=args.drumsep_chunk, batch=args.drumsep_batch,
            sample_rate=report.get("input", {}).get("sample_rate", 44100) or 44100,
        )
        if cfg_path != DRUMSEP["config"]:
            print(f"[m0] DrumSep 使用降配配置: {cfg_path.name}")
        print(f"[m0] 阶段2: DrumSep 鼓组细分（输入 {drums.name}）...")
        res2 = run_msst(DRUMSEP, drums, out_root / "stage2_drumsep",
                        device=report["env"]["device_used"], config_path=cfg_path)
        res2["config_used"] = str(cfg_path)
        res2["override"] = {"chunk_s": args.drumsep_chunk, "batch": args.drumsep_batch}
        report["drumsep"] = res2
        print(f"[m0]   完成: {res2['wall_s']} s，显存峰值约 {res2['vram_used_peak_mb']} MB")
        for f in res2["files"]:
            info = audio_info(Path(f))
            print(f"[m0]   - {Path(f).name}: {info['duration_s']} s")

    report["total_wall_s"] = round(time.perf_counter() - t_all, 1)

    report_path = out_root / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[m0] 报告已写入 {report_path}")


if __name__ == "__main__":
    main()

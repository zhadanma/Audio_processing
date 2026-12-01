"""6 轨 BS-RoFormer 适配器：通过 MSST CLI 子进程推理。

选择子进程而不是进程内调用的理由（与架构 AD-3 的偏离，已在 base.py 说明）：
- 崩溃隔离：torch/CUDA 段错误不会带走 UI 进程；
- 内存：不需要把整首歌的多轨数组搬进主进程；
- 取消简单：终止子进程即可，不必打断 CUDA 内核。

进度来自 MSST 的 tqdm 输出（stderr，用 `\\r` 刷新），按行/回车切分后解析百分比。
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import IO

import numpy as np
import soundfile as sf

from app.separation.errors import (
    CancelToken,
    ModelUnavailable,
    ProgressFn,
    SeparationCancelled,
)

log = logging.getLogger(__name__)

PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
STEM_KEYS = ("vocals", "drums", "bass", "guitar", "piano", "other")


def parse_progress(line: str) -> int | None:
    """从 tqdm 片段里取出百分比（0~100），取不到返回 None。"""
    matches = PERCENT_RE.findall(line)
    if not matches:
        return None
    value = int(matches[-1])
    return value if 0 <= value <= 100 else None


class RoFormer6Adapter:
    """一级分离：BS-RoFormer 6 轨（bass/drums/other/vocals/guitar/piano）。"""

    model_id = "bs_roformer_sw6"
    output_stems = STEM_KEYS

    def __init__(self, project_root: Path | None = None,
                 models_dir: Path | None = None,
                 python_exe: Path | None = None) -> None:
        root = (Path(project_root) if project_root
                else Path(__file__).resolve().parents[3]).resolve()
        self.root = root
        self.msst_dir = root / "vendor" / "msst"
        self.models_dir = (Path(models_dir).resolve() if models_dir
                           else root / "models")
        self.config = self.models_dir / "roformer" / "sw6" / "config.yaml"
        self.weights = self.models_dir / "roformer" / "sw6" / "model.ckpt"
        self.python_exe = Path(python_exe) if python_exe else Path(sys.executable)

    # ---------- 就绪检查 ----------
    def missing_parts(self) -> list[str]:
        gaps = []
        if not (self.msst_dir / "inference.py").exists():
            gaps.append(f"推理引擎：{self.msst_dir}")
        if not self.config.exists():
            gaps.append(f"配置：{self.config}")
        if not self.weights.exists():
            gaps.append(f"权重：{self.weights}")
        return gaps

    def ensure_ready(self, progress: ProgressFn, cancel: CancelToken) -> None:
        gaps = self.missing_parts()
        if cancel.is_set():
            raise SeparationCancelled("用户取消")
        if gaps:
            raise ModelUnavailable(
                "分离模型不完整，缺少：\n  " + "\n  ".join(gaps)
                + "\n请按 docs/05-runtime.md 与 docs/model-manifest.md 补齐权重。")
        progress(0.02, "模型就绪")

    # ---------- 推理 ----------
    def separate(self, input_wav: Path, out_dir: Path,
                 progress: ProgressFn, cancel: CancelToken) -> dict[str, Path]:
        self.ensure_ready(progress, cancel)
        log.info("separate: ensure_ready 完成")
        input_wav = Path(input_wav).resolve()
        # 必须绝对路径：MSST 子进程的 cwd 会被切到 vendor/msst
        out_dir = Path(out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        work = out_dir / ".tmp"
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        in_dir = work / "in"
        raw_dir = work / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)
        staged_input = in_dir / input_wav.name
        if staged_input != input_wav:
            shutil.copy2(input_wav, staged_input)

        cmd = [
            str(self.python_exe), str(self.msst_dir / "inference.py"),
            "--model_type", "bs_roformer",
            "--config_path", str(self.config.resolve()),
            "--start_check_point", str(self.weights.resolve()),
            "--input_folder", str(in_dir),
            "--store_dir", str(raw_dir),
            "--filename_template", "{instr}",
            "--device_ids", "0",
        ]

        progress(0.05, "加载模型…")
        log.info("separate: 启动子进程 %s", " ".join(cmd[:3]))
        proc = subprocess.Popen(
            cmd, cwd=str(self.msst_dir), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        log.info("separate: 子进程已启动 pid=%s", proc.pid)

        cancelled = threading.Event()

        def pump(stream: IO[str] | None) -> None:
            """持续读取 stderr，解析百分比；同时响应取消。"""
            if stream is None:
                return
            buf = ""
            while True:
                char = stream.read(1)
                if not char:
                    break
                if char in "\r\n":
                    pct = parse_progress(buf)
                    if pct is not None:
                        # 留 5% 给模型加载、5% 给写盘
                        progress(0.05 + 0.90 * pct / 100.0, f"分离中… {pct}%")
                    buf = ""
                else:
                    buf += char
                    if len(buf) > 4096:
                        buf = buf[-1024:]

        reader = threading.Thread(target=pump, args=(proc.stderr,), daemon=True)
        reader.start()

        try:
            while proc.poll() is None:
                if cancel.is_set():
                    cancelled.set()
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                    break
                try:
                    proc.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            reader.join(timeout=2)

        rc = proc.returncode
        log.info("separate: 子进程结束 rc=%s", rc)
        if cancelled.is_set() or cancel.is_set():
            shutil.rmtree(work, ignore_errors=True)
            raise SeparationCancelled("用户取消分离")
        if rc != 0:
            err = ""
            if proc.stdout is not None:
                err = (proc.stdout.read() or "")[-800:]
            shutil.rmtree(work, ignore_errors=True)
            raise RuntimeError(f"分离进程失败（退出码 {rc}）：{err.strip()}")

        progress(0.96, "写入分轨文件…")
        try:
            return self._finalize(raw_dir, out_dir, work, progress)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # ---------- 落盘 ----------
    def _finalize(self, raw_dir: Path, out_dir: Path, work: Path,
                  progress: ProgressFn) -> dict[str, Path]:
        """把 MSST 输出的 wav 统一成 FLAC，并保证相对电平不变。

        峰值可能超过 1.0（float 输出），直接转 16-bit FLAC 会削波。
        做法：对整组 stem 乘同一个衰减系数 s = min(1, 1/峰值)，写成 PCM_24 FLAC；
        s 会返回给调用方记进 project.json，播放/导出时乘 1/s 还原。
        """
        found: dict[str, Path] = {}
        for key in self.output_stems:
            for ext in (".wav", ".flac"):
                candidate = raw_dir / f"{key}{ext}"
                if candidate.exists():
                    found[key] = candidate
                    break
        missing = [k for k in self.output_stems if k not in found]
        if missing:
            raise RuntimeError(f"分离结果缺少轨道：{', '.join(missing)}")

        peak = 0.0
        loaded: dict[str, np.ndarray] = {}
        for key, path in found.items():
            data, sr = sf.read(str(path), dtype="float32", always_2d=True)
            loaded[key] = data
            peak = max(peak, float(np.abs(data).max()))

        scale = 1.0 if peak <= 0.999 else 1.0 / peak
        result: dict[str, Path] = {}
        for key, data in loaded.items():
            dst = out_dir / f"{key}.flac"
            tmp = work / f"{key}.flac"
            sf.write(str(tmp), (data * scale).astype(np.float32), sr,
                     format="FLAC", subtype="PCM_24")
            tmp.replace(dst)
            result[key] = dst
        self.last_scale = scale
        progress(1.0, "分离完成")
        return result

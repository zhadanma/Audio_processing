"""MSST 通用适配器：子进程推理 + 进度解析 + 统一 FLAC 落盘。

一级分离（6 轨 BS-RoFormer）与二级细分（DrumSep）除了配置/权重/轨名不同，
其余流程完全一致，因此抽到这个基类；子类只需给出 `locate()` 与轨名。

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


def parse_progress(line: str) -> int | None:
    """从 tqdm 片段里取出百分比（0~100），取不到返回 None。"""
    matches = PERCENT_RE.findall(line)
    if not matches:
        return None
    value = int(matches[-1])
    return value if 0 <= value <= 100 else None


class MSSTAdapter:
    """基于 MSST CLI 的分离适配器基类。"""

    model_id: str = ""
    model_type: str = ""                 # bs_roformer | htdemucs
    stems: tuple[str, ...] = ()
    default_batch_size: int = 1          # 8 GB 显存上 batch > 1 会颠簸，见 M0 结论

    def __init__(self, project_root: Path | None = None,
                 models_dir: Path | None = None,
                 python_exe: Path | None = None,
                 device: str = "auto",
                 batch_size: int | None = None) -> None:
        root = (Path(project_root) if project_root
                else Path(__file__).resolve().parents[3]).resolve()
        self.root = root
        self.msst_dir = root / "vendor" / "msst"
        self.models_dir = (Path(models_dir).resolve() if models_dir
                           else root / "models")
        self.config, self.weights = self.locate()
        self.python_exe = Path(python_exe) if python_exe else Path(sys.executable)
        self.device = device
        self.batch_size = int(batch_size or self.default_batch_size)
        self.last_scale = 1.0

    # ---------- 子类实现 ----------
    def locate(self) -> tuple[Path, Path]:
        """返回 (配置, 权重) 的绝对路径。"""
        raise NotImplementedError

    @property
    def output_stems(self) -> tuple[str, ...]:
        return self.stems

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
        if cancel.is_set():
            raise SeparationCancelled("用户取消")
        gaps = self.missing_parts()
        if gaps:
            raise ModelUnavailable(
                "分离模型不完整，缺少：\n  " + "\n  ".join(gaps)
                + "\n请按 docs/05-runtime.md 与 docs/model-manifest.md 补齐权重。")
        progress(0.02, "模型就绪")

    # ---------- 推理 ----------
    def build_command(self, config_path: Path, in_dir: Path, raw_dir: Path) -> list[str]:
        cmd = [
            str(self.python_exe), str(self.msst_dir / "inference.py"),
            "--model_type", self.model_type,
            "--config_path", str(Path(config_path).resolve()),
            "--start_check_point", str(self.weights.resolve()),
            "--input_folder", str(in_dir),
            "--store_dir", str(raw_dir),
            # 默认模板是 "{file_name}/{instr}"，会为每首歌建子目录；
            # 这里扁平输出，便于按 stem 名直接取文件
            "--filename_template", "{instr}",
        ]
        if self.device == "cpu":
            cmd.append("--force_cpu")
        else:
            cmd += ["--device_ids", "0"]
        return cmd

    def separate(self, input_wav: Path, out_dir: Path,
                 progress: ProgressFn, cancel: CancelToken) -> dict[str, Path]:
        self.ensure_ready(progress, cancel)
        log.info("%s: ensure_ready 完成", self.model_id)
        # 必须绝对路径：MSST 子进程的 cwd 会被切到 vendor/msst
        input_wav = Path(input_wav).resolve()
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

        config_path = self._config_with_batch(work)
        cmd = self.build_command(config_path, in_dir, raw_dir)

        progress(0.05, "加载模型…")
        log.info("%s: 启动子进程 %s", self.model_id, " ".join(cmd[:3]))
        proc = subprocess.Popen(
            cmd, cwd=str(self.msst_dir), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        log.info("%s: 子进程已启动 pid=%s", self.model_id, proc.pid)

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
        log.info("%s: 子进程结束 rc=%s", self.model_id, rc)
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

    # ---------- 配置变体 ----------
    def _config_with_batch(self, work: Path) -> Path:
        """按 `batch_size` 生成配置副本。

        MSST 没有 batch 的命令行开关，只能改配置；8 GB 卡上 batch 8 会让显存
        打满并触发 WDDM 分页颠簸（M0 实测：GPU 100%、功耗 31 W、20 分钟无输出）。
        """
        try:
            from omegaconf import OmegaConf
            cfg = OmegaConf.load(str(self.config))
            current = int(cfg.get("inference", {}).get("batch_size", 0) or 0)
        except Exception:                  # 配置缺字段/无 omegaconf 时用原配置
            log.warning("无法读取 %s 的 batch_size，使用原配置", self.config)
            return self.config
        if current == self.batch_size:
            return self.config
        cfg.inference.batch_size = self.batch_size
        dst = work / f"{self.config.stem}__b{self.batch_size}.yaml"
        OmegaConf.save(cfg, str(dst))
        log.info("配置变体：batch_size %s → %s（%s）", current, self.batch_size, dst.name)
        return dst

    # ---------- 落盘 ----------
    def _finalize(self, raw_dir: Path, out_dir: Path, work: Path,
                  progress: ProgressFn) -> dict[str, Path]:
        """把 MSST 输出的 wav 统一成 FLAC，并保证相对电平不变。

        峰值可能超过 1.0（float 输出），直接转 16-bit FLAC 会削波。
        做法：对整组 stem 乘同一个衰减系数 s = min(1, 1/峰值)，写成 PCM_24 FLAC；
        s 会返回给调用方记进 project.json，播放/导出时乘 1/s 还原。
        """
        found: dict[str, Path] = {}
        for key in self.stems:
            for ext in (".wav", ".flac"):
                candidate = raw_dir / f"{key}{ext}"
                if candidate.exists():
                    found[key] = candidate
                    break
        missing = [k for k in self.stems if k not in found]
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

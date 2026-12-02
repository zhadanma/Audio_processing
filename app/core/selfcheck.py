"""首次运行/手动自检：模型、ffmpeg、音频输出、计算设备、数据目录（FR-801 的预防侧）。

设计取舍：
- 不 import torch（启动要 3~5 秒），GPU 检测用 `nvidia-smi`，百毫秒级；
- 每项都给出"通过 / 注意 / 失败 + 建议动作"，让非开发者也能自己修；
- 自检本身绝不抛异常——某项查不了就标成"注意"。
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.io.ffmpeg import find_binary
from app.separation.models import build_registry, inspect

LEVEL_OK = "ok"
LEVEL_WARN = "warn"
LEVEL_FAIL = "fail"


@dataclass(frozen=True)
class CheckResult:
    key: str
    label: str
    level: str
    detail: str
    action: str = ""

    @property
    def ok(self) -> bool:
        return self.level == LEVEL_OK


def _check_models(root: Path, models_dir: Path) -> CheckResult:
    try:
        registry = {spec.key: spec for spec in build_registry(root, models_dir)}
        required = inspect(registry["bs_roformer_sw6"])
        optional = inspect(registry["drumsep_htdemucs"])
    except Exception as exc:                     # 清单本身坏了也不该让自检崩
        return CheckResult("models", "分离模型", LEVEL_FAIL, f"无法读取模型清单：{exc}")

    if not required.ready:
        return CheckResult("models", "分离模型", LEVEL_FAIL,
                           "一级分离模型不完整：" + "；".join(required.problems),
                           "按 docs/model-manifest.md 的「重新获取」补齐，"
                           "或在「设置 → 模型状态」查看缺失文件。")
    size_mb = required.size_bytes / 1e6
    if optional.ready:
        return CheckResult("models", "分离模型", LEVEL_OK,
                           f"一级 6 轨模型 {size_mb:.0f} MB，鼓组细分模型就绪")
    return CheckResult("models", "分离模型", LEVEL_WARN,
                       f"一级 6 轨模型就绪（{size_mb:.0f} MB），但鼓组细分模型缺失",
                       "鼓组细分按钮会不可用；其余功能不受影响。")


def _check_ffmpeg(manual: str | None) -> CheckResult:
    path = find_binary("ffmpeg", manual)
    if path is None:
        return CheckResult("ffmpeg", "ffmpeg", LEVEL_FAIL,
                           "找不到 ffmpeg",
                           "放到 vendor/ffmpeg/ 或在「设置 → ffmpeg」指定；"
                           "缺失时只能导入 wav/flac/ogg。")
    try:
        proc = subprocess.run([str(path), "-version"], capture_output=True,
                              text=True, timeout=10)
        first = (proc.stdout or "").splitlines()[0] if proc.stdout else ""
    except (OSError, subprocess.SubprocessError) as exc:
        return CheckResult("ffmpeg", "ffmpeg", LEVEL_FAIL,
                           f"ffmpeg 无法执行：{exc}",
                           "可能是缺少系统运行库或文件损坏，换一个静态构建。")
    if proc.returncode != 0:
        return CheckResult("ffmpeg", "ffmpeg", LEVEL_WARN,
                           f"ffmpeg 返回码 {proc.returncode}",
                           "导入可能失败，建议换一个静态构建。")
    return CheckResult("ffmpeg", "ffmpeg", LEVEL_OK, first[:120])


def _check_audio_output() -> CheckResult:
    try:
        import sounddevice as sd
        info = sd.query_devices(kind="output")
        name = str(info.get("name", "默认设备"))
        try:
            sd.check_output_settings(samplerate=44100, channels=2, dtype="float32")
            detail = f"{name}（44.1 kHz 立体声）"
        except Exception:
            detail = f"{name}（不支持 44.1 kHz，播放会自动重采样）"
    except Exception as exc:
        return CheckResult("audio", "音频输出", LEVEL_FAIL, f"无法枚举音频设备：{exc}",
                           "检查声卡驱动；没有输出设备时仍可分轨与导出。")
    return CheckResult("audio", "音频输出", LEVEL_OK, detail)


def _check_gpu() -> CheckResult:
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return CheckResult("gpu", "计算设备", LEVEL_WARN,
                           "未检测到 NVIDIA GPU，将使用 CPU",
                           "CPU 分离可用但慢得多：实测约 9 倍实时（16 核），"
                           "5 分钟的歌约 50 分钟；AMD/Intel 显卡无法加速。")
    try:
        proc = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10)
        line = (proc.stdout or "").strip().splitlines()
    except (OSError, subprocess.SubprocessError) as exc:
        return CheckResult("gpu", "计算设备", LEVEL_WARN, f"检测失败：{exc}")
    if proc.returncode != 0 or not line:
        return CheckResult("gpu", "计算设备", LEVEL_WARN, "nvidia-smi 未返回设备信息")
    return CheckResult("gpu", "计算设备", LEVEL_OK, line[0][:100])


def _check_data_dir(app_dir: Path) -> CheckResult:
    try:
        app_dir.mkdir(parents=True, exist_ok=True)
        probe = app_dir / ".selfcheck"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return CheckResult("disk", "数据目录", LEVEL_FAIL,
                           f"无法写入 {app_dir}：{exc}",
                           "把项目放到用户可写目录，或以管理员身份运行。")
    return CheckResult("disk", "数据目录", LEVEL_OK, str(app_dir))


def run_selfcheck(root: Path, models_dir: Path, app_dir: Path,
                  ffmpeg_manual: str | None = None) -> list[CheckResult]:
    """执行全部检查，返回结果列表（顺序即展示顺序）。"""
    return [
        _check_models(Path(root), Path(models_dir)),
        _check_ffmpeg(ffmpeg_manual),
        _check_audio_output(),
        _check_gpu(),
        _check_data_dir(Path(app_dir)),
    ]


def overall_level(results: list[CheckResult]) -> str:
    if any(r.level == LEVEL_FAIL for r in results):
        return LEVEL_FAIL
    if any(r.level == LEVEL_WARN for r in results):
        return LEVEL_WARN
    return LEVEL_OK

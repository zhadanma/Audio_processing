"""把底层异常翻译成"原因 + 建议动作"的用户提示（FR-801）。

原则：用户看到的文案要能指导下一步操作，而不是 traceback 或英文报错。
原始异常仍然完整写进日志，方便排查。
"""
from __future__ import annotations

import errno
import logging
from pathlib import Path

from app.io.ffmpeg import FFmpegMissing
from app.separation.errors import ModelUnavailable, SeparationCancelled

log = logging.getLogger("app.errors")


def _has(text: str, *needles: str) -> bool:
    low = text.lower()
    return any(n in low for n in needles)


def friendly_error(exc: BaseException) -> str:
    """异常 → 用户可读文案。"""
    if isinstance(exc, SeparationCancelled):
        return "操作已取消。"
    if isinstance(exc, FFmpegMissing):
        return ("找不到 ffmpeg，无法解码这个格式。\n\n"
                f"原始信息：{exc}\n\n"
                "处理办法：把 ffmpeg.exe 放到 vendor/ffmpeg/，或在"
                "「设置 → ffmpeg」里指定路径；也可以先转成 wav/flac 再导入。")
    if isinstance(exc, ModelUnavailable):
        return str(exc)

    message = str(exc)
    if _has(message, "cuda out of memory", "out of memory", "not enough memory"):
        return ("显存/内存不足。\n\n"
                f"原始信息：{message[:300]}\n\n"
                "处理办法：关掉占用显卡的其他程序（浏览器硬件加速、游戏），"
                "或到「设置 → 分离设备」切换为 CPU 再试（会慢很多）。")
    if _has(message, "no space left", "磁盘空间不足", "errno 28"):
        return ("磁盘空间不足。\n\n"
                f"原始信息：{message[:300]}\n\n"
                "处理办法：用「项目 → 磁盘占用」删掉某一级分离结果或旧导出，"
                "或把项目挪到剩余空间更大的盘。")
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "磁盘空间不足，请先清理后再试。"
    if isinstance(exc, FileNotFoundError):
        return f"文件不存在或已被移动：\n{message}\n\n请重新选择文件，或检查项目目录是否完整。"
    if isinstance(exc, PermissionError):
        return ("没有权限访问文件。\n\n"
                f"原始信息：{message}\n\n"
                "处理办法：确认文件没有被其他程序占用，或把项目放到用户目录下。")
    if _has(message, "invalid data", "decode", "解码"):
        return ("音频解码失败，文件可能损坏或编码不受支持。\n\n"
                f"原始信息：{message[:300]}\n\n"
                "处理办法：先用播放器确认文件能正常播放；必要时先转成 wav 再导入。")
    if _has(message, "project.json", "校验", "损坏") and isinstance(exc, ValueError):
        return (f"项目文件损坏：{message}\n\n"
                "处理办法：程序会自动尝试 project.json.bak；仍失败时用「打开项目」"
                "选择该项目文件夹，或从备份恢复。")
    return message


def friendly_failure(message: str) -> str:
    """分离/导出子进程返回的文本 → 用户可读文案。"""
    if not message:
        return "操作失败，详情见日志。"
    if _has(message, "cuda out of memory", "out of memory"):
        return ("显存不足，分离/导出被中断。\n\n"
                f"原始信息：{message[:300]}\n\n"
                "处理办法：关掉占用显卡的程序，或把「分离设备」切成 CPU。")
    if _has(message, "no space left"):
        return "磁盘空间不足，操作被中断。请清理空间后重试。"
    if _has(message, "missing", "not found", "找不到") and _has(message, "轨道", "文件", "file"):
        return f"找不到所需文件：{message[:300]}"
    return message


def log_path_hint(app_dir: Path) -> str:
    return str(Path(app_dir) / "logs" / "app.log")

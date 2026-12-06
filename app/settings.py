"""应用级设置：读写 `%LOCALAPPDATA%/AudioProcessing/settings.json`。

设计要点（对应架构 AD-7 / FR-701~703）：
- 全局设置与项目分离，项目自包含，设置只存"这台机器"的偏好；
- 写入使用临时文件 + 原子替换，避免异常退出把设置写坏；
- 读取失败一律回退到默认值，不让配置损坏阻塞启动。

注：应用已改名 Remee Music，但**数据目录仍叫 AudioProcessing**——里面是用户的
设置与全部项目，改名会让人"项目全没了"。改名时只需改显示名，磁盘布局不动。
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_DIR_NAME = "AudioProcessing"


def default_app_dir() -> Path:
    """应用数据目录：优先 %LOCALAPPDATA%，退化为用户主目录。"""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    return root / APP_DIR_NAME


def fallback_app_dir() -> Path:
    """默认目录不可写时的兜底（临时目录，至少让应用能起来）。"""
    return Path(tempfile.gettempdir()) / APP_DIR_NAME


def resolve_app_dir(preferred: Path | None = None) -> tuple[Path, bool]:
    """返回 (可写的数据目录, 是否用了兜底)。

    首次启动时 %LOCALAPPDATA% 可能因为权限/策略不可写；这里先实际写一个探针
    文件，失败就退到临时目录，避免应用启动即崩（FR-801）。
    """
    base = Path(preferred) if preferred else default_app_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return base, False
    except OSError:
        fallback = fallback_app_dir()
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback, True


@dataclass
class Settings:
    """可持久化的用户设置。字段增减需兼容旧文件（缺字段用默认值）。"""

    device: str = "auto"                 # auto | cuda | cpu   (FR-702)
    output_device: str | None = None     # 音频输出设备名         (FR-701)
    models_dir: str | None = None        # 模型缓存目录，None = 应用目录下 models/
    ffmpeg_path: str | None = None       # 手动指定的 ffmpeg.exe   (FR-703)
    recent_projects: list[str] = field(default_factory=list)  # 最近打开（FR-601）
    master_volume_db: float = 0.0        # 主音量                  (FR-305)
    peak_normalize: bool = True           # 导出默认峰值归一化      (FR-501)
    follow_playhead: bool = True          # 波形跟随播放头          (FR-402)
    animations: bool = True              # 启动窗/入场/空态动效（应用内开关优先于系统）
    selfcheck_done: bool = False          # 是否已完成首次运行自检  (FR-801)

    def models_path(self, app_dir: Path) -> Path:
        return Path(self.models_dir) if self.models_dir else app_dir / "models"


class SettingsStore:
    """设置的加载与原子保存。"""

    def __init__(self, app_dir: Path | None = None) -> None:
        self.app_dir = Path(app_dir) if app_dir else default_app_dir()
        self.path = self.app_dir / "settings.json"

    def load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Settings()
        known = {f for f in Settings.__dataclass_fields__}
        return Settings(**{k: v for k, v in raw.items() if k in known})

    def save(self, settings: Settings) -> None:
        self.app_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2),
                       encoding="utf-8")
        os.replace(tmp, self.path)   # 原子替换

    def log_dir(self) -> Path:
        return self.app_dir / "logs"

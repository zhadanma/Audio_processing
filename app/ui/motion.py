"""系统动效偏好 + 应用内开关。

优先级：**应用内设置**（`Settings.animations`）> 系统「显示动画」。

- 应用内开关默认开启：Windows 关掉「动画效果」时，本应用仍然播启动窗与入场，
  不会让人以为功能坏了；不想看动效在「设置」里取消勾选即可。
- 没设置过（或非 Windows、读不到系统值）时按允许动画处理。

调用方只需要 `animations_enabled()`；启动时用 `set_enabled()` 灌入设置。
"""
from __future__ import annotations

import ctypes
import logging
from functools import lru_cache

log = logging.getLogger("app.motion")

SPI_GETCLIENTAREAANIMATION = 0x1042

_override: bool | None = None


def set_enabled(value: bool | None) -> None:
    """应用内开关。`None` = 跟随系统（默认路径）。"""
    global _override
    _override = None if value is None else bool(value)


def override() -> bool | None:
    return _override


@lru_cache(maxsize=1)
def system_allows() -> bool:
    """Windows「辅助功能 → 视觉效果 → 动画效果」是否开启。"""
    try:
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(      # type: ignore[attr-defined]
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0)
        if ok:
            return bool(enabled.value)
        return True
    except Exception:                     # 非 Windows 或 API 不可用
        return True


def animations_enabled() -> bool:
    """最终是否允许动画：应用内开关优先，其次看系统。"""
    if _override is not None:
        return _override
    return system_allows()


__all__ = ["animations_enabled", "set_enabled", "override", "system_allows"]

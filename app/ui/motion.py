"""系统动效偏好：Windows 关闭「显示动画」时，跳过启动窗与入场动画。

对应 Web 的 `prefers-reduced-motion`：尊重系统设置，而不是只写一句注释。
读不到设置（非 Windows / 调用失败）时默认允许动画。
"""
from __future__ import annotations

import ctypes
import logging
from functools import lru_cache

log = logging.getLogger("app.motion")

SPI_GETCLIENTAREAANIMATION = 0x1042


@lru_cache(maxsize=1)
def animations_enabled() -> bool:
    """系统是否允许界面动画（Windows「辅助功能 → 显示动画」）。"""
    try:
        enabled = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(      # type: ignore[attr-defined]
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0)
        if ok:
            return bool(enabled.value)
        return True
    except Exception:                     # 非 Windows 或 API 不可用
        return True


__all__ = ["animations_enabled"]

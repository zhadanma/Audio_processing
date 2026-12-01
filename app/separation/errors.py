"""分离相关的异常与回调类型。

异常层级遵循架构 §10：`AppError → UserActionRequired / RetryableError / FatalError`，
UI 只负责把异常映射成对话框文案。
"""
from __future__ import annotations

from typing import Protocol


class AppError(Exception):
    """应用内所有可预期错误的基类。"""


class UserActionRequired(AppError):
    """需要用户干预（选路径、下载模型、切换设备）。"""


class RetryableError(AppError):
    """可重试（临时失败、显存不足后降级）。"""


class FatalError(AppError):
    """不可恢复（权重损坏、环境不完整）。"""


class ModelUnavailable(UserActionRequired):
    """权重或推理引擎缺失。"""


class SeparationCancelled(AppError):
    """用户取消，不是错误，但需要沿调用栈展开清理。"""


class ProgressFn(Protocol):
    def __call__(self, fraction: float, message: str) -> None:
        """fraction ∈ [0, 1]，message 为面向用户的简短描述。"""


class CancelToken(Protocol):
    def is_set(self) -> bool: ...


class SimpleCancelToken:
    """线程安全的取消标志（主线程置位，工作线程轮询）。"""

    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_set(self) -> bool:
        return self._cancelled

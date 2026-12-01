"""分离适配器协议（对应架构 §5.1）。

所有模型（Demucs / BS-RoFormer / DrumSep …）都通过这个协议接入，UI 与流水线
不感知模型差异（NFR-6）。与架构文档的一处偏离：`separate()` 接收**已解码的音频
文件路径**而不是内存数组——当前推理走 MSST CLI 子进程，传文件比传 GB 级数组
更省内存，也让崩溃隔离天然成立（开放问题 O-1 的事实答案）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from app.separation.errors import CancelToken, ProgressFn  # noqa: F401  (re-export)


@runtime_checkable
class SeparationAdapter(Protocol):
    model_id: str
    output_stems: tuple[str, ...]

    def ensure_ready(self, progress: ProgressFn, cancel: CancelToken) -> None:
        """确认权重与推理引擎就位；缺失时抛 ModelUnavailable。"""

    def separate(
        self,
        input_wav: Path,
        out_dir: Path,
        progress: ProgressFn,
        cancel: CancelToken,
    ) -> dict[str, Path]:
        """把 input_wav 分离到 out_dir，返回 {stem_key: 落盘路径}。

        约定：严格按 `output_stems` 的顺序与键名返回；取消时清理半成品并抛
        SeparationCancelled；任何失败都要保证 out_dir 里没有可被误用的残件。
        """

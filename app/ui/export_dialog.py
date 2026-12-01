"""导出对话框：格式、防削波、输出位置（FR-501/502/505）。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.core.mixdown import FORMATS


class ExportDialog(QDialog):
    """收集导出参数；真正的导出由控制器启动后台任务。"""

    def __init__(self, default_path: Path, has_ffmpeg: bool,
                 normalize_default: bool = True,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("导出混音")
        self.setMinimumWidth(520)

        self.format_combo = QComboBox()
        for key, (_ext, _subtype, label) in FORMATS.items():
            if key == "mp3" and not has_ffmpeg:
                continue
            self.format_combo.addItem(label, key)

        self.normalize = QCheckBox("防止削波（峰值归一化）")
        self.normalize.setChecked(normalize_default)
        self.normalize.setToolTip(
            "开启时：混音峰值超过 0 dBFS 会整体等比例衰减到 -0.1 dBFS。\n"
            "关闭时：峰值超过 0 dBFS 的部分会被直接削掉（失真）。")

        self.path_edit = QLineEdit(str(default_path))
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._on_browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse)

        form = QFormLayout()
        form.addRow("格式", self.format_combo)
        form.addRow("选项", self.normalize)
        form.addRow("输出文件", path_row)

        hint = QLabel("导出使用当前增益/静音/独奏状态，与试听听到的完全一致。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8b949e;")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("开始导出")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

        self.format_combo.currentIndexChanged.connect(self._sync_suffix)
        self._normalize_default_path = Path(default_path)

    # ---------- 交互 ----------
    def _sync_suffix(self) -> None:
        ext = FORMATS[self.fmt][0]
        current = Path(self.path_edit.text().strip())
        if current.suffix.lower() != ext:
            self.path_edit.setText(str(current.with_suffix(ext)))

    def _on_browse(self) -> None:
        ext = FORMATS[self.fmt][0]
        path, _ = QFileDialog.getSaveFileName(
            self, "导出到", self.path_edit.text(), f"音频 (*{ext})")
        if path:
            self.path_edit.setText(path)

    # ---------- 结果 ----------
    @property
    def fmt(self) -> str:
        return self.format_combo.currentData()

    @property
    def normalize_peak(self) -> bool:
        return self.normalize.isChecked()

    @property
    def out_path(self) -> Path:
        return Path(self.path_edit.text().strip())

    def accept(self) -> None:           # noqa: D102
        if not self.path_edit.text().strip():
            self.path_edit.setFocus()
            return
        ext = FORMATS[self.fmt][0]
        if self.out_path.suffix.lower() != ext:
            self.path_edit.setText(str(self.out_path.with_suffix(ext)))
        super().accept()

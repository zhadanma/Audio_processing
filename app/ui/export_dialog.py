"""导出对话框：格式、防削波、输出位置；以及"混音 / 选中轨"两种模式（FR-501/502/503/505）。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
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
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from app.core.mixdown import FORMATS


class ExportDialog(QDialog):
    """收集导出参数；真正的导出由控制器启动后台任务。"""

    def __init__(self, default_path: Path, has_ffmpeg: bool,
                 normalize_default: bool = True,
                 tracks: list[tuple[str, str]] | None = None,
                 preselected: list[str] | None = None,
                 default_format: str = "wav24",
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("导出")
        self.setMinimumWidth(560)
        self._default_path = Path(default_path)
        self._tracks = list(tracks or [])

        self.format_combo = QComboBox()
        for key, (_ext, _subtype, label) in FORMATS.items():
            if key == "mp3" and not has_ffmpeg:
                continue
            self.format_combo.addItem(label, key)
        index = self.format_combo.findData(default_format)
        if index >= 0:
            self.format_combo.setCurrentIndex(index)

        self.normalize = QCheckBox("防止削波（峰值归一化）")
        self.normalize.setChecked(normalize_default)
        self.normalize.setToolTip(
            "开启时：峰值超过 0 dBFS 会整体等比例衰减到 -0.1 dBFS。\n"
            "关闭时：超出 0 dBFS 的部分会被直接削掉（失真）。")

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("混音（全部生效轨）", "mix")
        self.mode_combo.addItem("选中轨（逐条导出）", "stems")
        self.mode_combo.setEnabled(bool(self._tracks))

        self.track_list = QListWidget()
        self.track_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.track_list.setFixedHeight(120)
        wanted = set(preselected or [])
        for key, label in self._tracks:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            # 没有预选时默认全选，导出细分后的整组鼓很方便
            item.setCheckState(
                Qt.CheckState.Checked
                if (not wanted or key in wanted) else Qt.CheckState.Unchecked)
            self.track_list.addItem(item)
        self.track_list.setVisible(bool(self._tracks))

        self.apply_gain_check = QCheckBox("应用当前处理（增益 + EQ）")
        self.apply_gain_check.setChecked(True)
        self.apply_gain_check.setToolTip(
            "关闭时导出文件里的原始内容：既不乘增益，也不做 EQ。")
        self.apply_gain_check.setVisible(bool(self._tracks))

        self.path_edit = QLineEdit(str(default_path))
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._on_browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(browse)

        form = QFormLayout()
        form.addRow("模式", self.mode_combo)
        form.addRow("轨道", self.track_list)
        form.addRow("格式", self.format_combo)
        form.addRow("选项", self.normalize)
        form.addRow("增益", self.apply_gain_check)
        form.addRow("输出", path_row)

        hint = QLabel("混音导出使用当前增益 / EQ / 静音 / 独奏；单轨导出按每轨各自的"
                      "增益与 EQ 计算，文件名自动带项目名、轨名与时间戳。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8A93A6;")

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

        self.format_combo.currentIndexChanged.connect(self._sync_path)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self._on_mode_changed()

    # ---------- 交互 ----------
    @property
    def mode(self) -> str:
        return self.mode_combo.currentData() if self._tracks else "mix"

    def _on_mode_changed(self) -> None:
        is_stems = self.mode == "stems"
        self.track_list.setVisible(bool(self._tracks) and is_stems)
        self.apply_gain_check.setVisible(bool(self._tracks) and is_stems)
        # 单轨模式选目录，混音模式选文件
        if is_stems:
            self.path_edit.setText(str(self._default_path.parent))
        else:
            self.path_edit.setText(
                str(self._default_path.with_suffix(FORMATS[self.fmt][0])))

    def _sync_path(self) -> None:
        if self.mode != "mix":
            return
        ext = FORMATS[self.fmt][0]
        current = Path(self.path_edit.text().strip() or self._default_path)
        if current.suffix.lower() != ext:
            self.path_edit.setText(str(current.with_suffix(ext)))

    def _on_browse(self) -> None:
        if self.mode == "stems":
            path = QFileDialog.getExistingDirectory(
                self, "选择导出目录", self.path_edit.text() or str(self._default_path))
        else:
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

    @property
    def stem_keys(self) -> list[str]:
        keys: list[str] = []
        for row in range(self.track_list.count()):
            item = self.track_list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                keys.append(item.data(Qt.ItemDataRole.UserRole))
        return keys

    @property
    def apply_gain(self) -> bool:
        return self.apply_gain_check.isChecked()

    def accept(self) -> None:           # noqa: D102
        if not self.path_edit.text().strip():
            self.path_edit.setFocus()
            return
        if self.mode == "stems":
            if not self.stem_keys:
                self.path_edit.setFocus()
                return
        else:
            ext = FORMATS[self.fmt][0]
            if self.out_path.suffix.lower() != ext:
                self.path_edit.setText(str(self.out_path.with_suffix(ext)))
        super().accept()

"""设置对话框：分离设备、音频输出、ffmpeg、模型目录、波形行为。

只负责编辑一份 `Settings` 副本，保存与生效由调用方处理（设置要写盘、
换输出设备要重开播放器，这些属于控制器职责）。
"""
from __future__ import annotations

import sounddevice as sd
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

from app.settings import Settings


def output_devices() -> list[tuple[str, str]]:
    """返回 [(设备名, 用于匹配的 hostapi 描述)]，供下拉框使用。"""
    items: list[tuple[str, str]] = []
    try:
        for index, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_output_channels", 0)) <= 0:
                continue
            name = str(dev["name"])
            host = ""
            try:
                host = str(sd.query_hostapis(dev["hostapi"])["name"])
            except Exception:
                host = ""
            items.append((f"{name}  ({host})" if host else name, name))
    except Exception:              # 无声卡/驱动异常时不影响打开对话框
        pass
    return items


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(560)
        self._settings = settings

        self.device_combo = QComboBox()
        self.device_combo.addItem("自动（有 GPU 用 CUDA）", "auto")
        self.device_combo.addItem("CUDA", "cuda")
        self.device_combo.addItem("CPU", "cpu")
        index = self.device_combo.findData(settings.device)
        self.device_combo.setCurrentIndex(max(0, index))

        self.output_combo = QComboBox()
        self.output_combo.addItem("系统默认输出", "")
        for label, name in output_devices():
            self.output_combo.addItem(label, name)
        if settings.output_device:
            found = self.output_combo.findData(settings.output_device)
            if found >= 0:
                self.output_combo.setCurrentIndex(found)
            else:
                # 设备已拔掉：保留设置原值，提示一下
                self.output_combo.addItem(f"{settings.output_device}（当前不可用）",
                                          settings.output_device)
                self.output_combo.setCurrentIndex(self.output_combo.count() - 1)

        self.models_edit = QLineEdit(settings.models_dir or "")
        self.models_edit.setPlaceholderText("留空 = 应用目录下的 models/")
        models_btn = QPushButton("浏览…")
        models_btn.clicked.connect(lambda: self._pick_dir(self.models_edit))
        models_row = QHBoxLayout()
        models_row.addWidget(self.models_edit, 1)
        models_row.addWidget(models_btn)

        self.ffmpeg_edit = QLineEdit(settings.ffmpeg_path or "")
        self.ffmpeg_edit.setPlaceholderText("留空 = 自动查找（内置 → 手动 → PATH）")
        ffmpeg_btn = QPushButton("浏览…")
        ffmpeg_btn.clicked.connect(self._pick_ffmpeg)
        ffmpeg_row = QHBoxLayout()
        ffmpeg_row.addWidget(self.ffmpeg_edit, 1)
        ffmpeg_row.addWidget(ffmpeg_btn)

        self.normalize_check = QCheckBox("导出时默认开启「防止削波」")
        self.normalize_check.setChecked(settings.peak_normalize)

        self.follow_check = QCheckBox("波形跟随播放头滚动")
        self.follow_check.setChecked(settings.follow_playhead)

        self.animations_check = QCheckBox("启动与界面动效（启动窗、入场、空态漂移）")
        self.animations_check.setChecked(settings.animations)
        self.animations_check.setToolTip(
            "默认开启，且不受 Windows「动画效果」开关影响。\n"
            "关掉后直接显示主窗口，空态背景保持静态。")

        form = QFormLayout()
        form.addRow("分离设备", self.device_combo)
        form.addRow("音频输出", self.output_combo)
        form.addRow("模型目录", models_row)
        form.addRow("ffmpeg", ffmpeg_row)

        tip = QLabel("设置保存在本机（%LOCALAPPDATA%\\AudioProcessing\\settings.json），"
                     "不随项目移动。目录名沿用旧版，改名不影响已有项目。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #8A93A6;")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.normalize_check)
        layout.addWidget(self.follow_check)
        layout.addWidget(self.animations_check)
        layout.addWidget(tip)
        layout.addWidget(buttons)

    # ---------- 交互 ----------
    def _pick_dir(self, edit: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择目录", edit.text() or "")
        if path:
            edit.setText(path)

    def _pick_ffmpeg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 ffmpeg.exe", self.ffmpeg_edit.text() or "",
            "可执行文件 (*.exe);;所有文件 (*)")
        if path:
            self.ffmpeg_edit.setText(path)

    # ---------- 结果 ----------
    def updated_settings(self) -> Settings:
        from dataclasses import replace
        return replace(
            self._settings,
            device=self.device_combo.currentData(),
            output_device=self.output_combo.currentData() or None,
            models_dir=self.models_edit.text().strip() or None,
            ffmpeg_path=self.ffmpeg_edit.text().strip() or None,
            peak_normalize=self.normalize_check.isChecked(),
            follow_playhead=self.follow_check.isChecked(),
            animations=self.animations_check.isChecked(),
        )

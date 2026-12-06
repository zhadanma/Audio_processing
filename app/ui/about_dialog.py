"""关于页（FR-704）：版本、开源组件许可、模型许可与质量声明、日志入口。"""
from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__
from app.separation.models import ModelSpec
from app.ui import brand, theme

COMPONENTS = [
    ("PySide6 / Qt", "LGPL-3.0", "界面框架"),
    ("pyqtgraph", "MIT", "波形绘制"),
    ("numpy", "BSD-3-Clause", "数值运算"),
    ("soundfile / libsndfile", "BSD-3-Clause / LGPL-2.1", "FLAC/WAV 读写"),
    ("sounddevice / PortAudio", "MIT", "音频输出"),
    ("PyTorch / torchaudio", "BSD-3-Clause", "模型推理"),
    ("MSST", "MIT", "分离推理引擎（vendor/msst）"),
    ("Demucs（htdemucs 结构）", "MIT", "DrumSep 的模型结构"),
    ("FFmpeg（静态构建）", "LGPL-2.1-or-later", "解码与 MP3 编码"),
    ("Inter（字体）", "OFL-1.1", "界面西文与数字（app/ui/assets/fonts）"),
    ("Noto Serif SC（字体）", "OFL-1.1", "衬线标题（app/ui/assets/fonts）"),
]

QUALITY_NOTE = """\
分离结果是统计模型的估计值，不是精确的声道分离：
- 各轨之间残留其他乐器或人声成分属于固有限制，无法完全消除；
- 鼓组细分由 DrumSep 产出 4 轨（底鼓/军鼓/嗵鼓/镲片），
  踩镲与吊镲合并在「镲片」轨里；
- 吉他/钢琴这类音色接近的乐器，分离上限取决于模型本身，调参数无法突破。

导出与试听使用同一份混音实现，听到什么就导出什么。
"""

PRIVACY_NOTE = """\
全部处理在本机完成：不上传任何音频，不包含遥测与联网请求。
分离模型随程序分发，安装后即可离线使用。
"""


class AboutDialog(QDialog):
    def __init__(self, models: list[ModelSpec], log_dir: Path,
                 data_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setMinimumSize(680, 520)
        self._log_dir = Path(log_dir)
        self._data_dir = Path(data_dir)

        header = QLabel(f"{APP_NAME}")
        header.setObjectName("aboutTitle")
        header.setFont(theme.display_font(26))
        version = QLabel(f"v{__version__}")
        version.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        mark = QLabel()
        mark.setPixmap(brand.mark_pixmap(44))
        mark.setFixedSize(44, 44)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(mark)
        title_row.addWidget(header)
        title_row.addWidget(version, 0, Qt.AlignmentFlag.AlignBottom)
        title_row.addStretch(1)

        subtitle = QLabel("本地离线音乐分轨与混音工具")
        subtitle.setStyleSheet(f"color: {theme.TEXT_MUTED};")

        tabs = QTabWidget()
        tabs.addTab(self._build_components(), "开源组件")
        tabs.addTab(self._build_models(models), "分离模型")
        tabs.addTab(self._build_text(QUALITY_NOTE), "分离质量声明")
        tabs.addTab(self._build_text(PRIVACY_NOTE), "隐私")

        log_btn = QPushButton("打开日志目录")
        log_btn.clicked.connect(lambda: self._open(self._log_dir))
        data_btn = QPushButton("打开数据目录")
        data_btn.clicked.connect(lambda: self._open(self._data_dir))
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)

        actions = QHBoxLayout()
        actions.addWidget(log_btn)
        actions.addWidget(data_btn)
        actions.addStretch(1)
        actions.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(title_row)
        layout.addWidget(subtitle)
        layout.addWidget(tabs, 1)
        layout.addLayout(actions)

    # ---------- 内容 ----------
    @staticmethod
    def _table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setStretchLastSection(True)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        return table

    @staticmethod
    def _add_row(table: QTableWidget, values: list[str]) -> None:
        row = table.rowCount()
        table.insertRow(row)
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(value))

    def _build_components(self) -> QWidget:
        table = self._table(["组件", "许可", "用途"])
        for name, license_name, purpose in COMPONENTS:
            self._add_row(table, [name, license_name, purpose])
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        return table

    def _build_models(self, models: list[ModelSpec]) -> QWidget:
        table = self._table(["模型", "用途", "许可状态"])
        for spec in models:
            self._add_row(table, [spec.name, spec.purpose, spec.license_note or "未标注"])
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)

        note = QLabel("许可状态为 unknown/未标注的模型不可随安装包对外分发，"
                      "发布前必须澄清（见 docs/model-manifest.md）。")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.WARN};")
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(table, 1)
        layout.addWidget(note)
        return wrapper

    @staticmethod
    def _build_text(text: str) -> QWidget:
        browser = QTextBrowser()
        browser.setPlainText(text)
        browser.setStyleSheet("border: none;")
        return browser

    # ---------- 动作 ----------
    def _open(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["explorer", str(path)])
        except OSError:
            pass


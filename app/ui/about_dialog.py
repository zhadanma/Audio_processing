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
    ("PySide6 / Qt", "LGPL-3.0-only", "界面框架（动态链接，未修改）"),
    ("pyqtgraph", "MIT", "波形绘制"),
    ("numpy / scipy", "BSD-3-Clause", "数值运算 / 数字滤波（EQ）"),
    ("soundfile + libsndfile", "BSD-3-Clause / LGPL-2.1", "FLAC/WAV 读写"),
    ("sounddevice + PortAudio", "MIT", "音频输出"),
    ("soxr", "LGPL-2.1-or-later", "重采样"),
    ("PyTorch / torchaudio", "BSD-3-Clause", "模型推理"),
    ("MSST", "MIT", "分离推理引擎（vendor/msst）"),
    ("Demucs（htdemucs 结构）", "MIT", "DrumSep 的模型结构"),
    ("FFmpeg（静态构建，未启用 GPL）", "LGPL-3.0-or-later", "解码与 MP3 编码（独立进程）"),
    ("Inter（字体）", "OFL-1.1", "界面西文与数字（app/ui/assets/fonts）"),
    ("Noto Serif SC（字体）", "OFL-1.1", "衬线标题（app/ui/assets/fonts）"),
]

LEGAL_NOTE = """\
【许可】
- 本程序是个人业余作品，源码公开但不是 OSI 定义的开源软件：
  代码与文档按 PolyForm Noncommercial 1.0.0 授权，非商业用途免费；
  商业使用（含公司内部生产经营）需单独取得书面授权。
- 第三方组件（Qt/PySide6、FFmpeg、PyTorch 等）按各自许可使用，
  完整清单与义务见程序目录的 THIRD-PARTY-NOTICES.md，许可全文在 licenses/。
- 模型权重不在本程序的许可范围内，其来源与许可状态见 docs/model-manifest.md。

【你的内容】
- 你导入的音频及其分离结果，版权归你（或原权利人）所有。
  本程序不主张任何权利，不上传、不收集、不转存任何音频——全部处理都在本机完成。
- 请确保你有权处理这些音频（拥有版权、已获授权或属于合理使用）。
  用本程序处理他人作品产生的侵权责任由你承担，作者不参与也不知悉你的
  使用场景，不承担相关责任。

【风险与免责】
- 按"现状"提供，不提供任何明示或暗示的担保；不保证稳定，不承诺修复时限，
  也不提供商业级支持。
- 分离结果是统计模型的估计，可能有串音与伪影；提升 EQ 或叠加多轨可能削波；
  导出时的"防止削波"只是兜底。
- 请务必备份原始音频：磁盘故障、断电或程序缺陷都可能造成文件损坏或丢失。
- 在法律允许的最大范围内，作者不对因使用或无法使用本程序造成的任何直接、
  间接、附带或后果性损失（含数据丢失、利润损失）承担责任。
- 本说明不构成法律意见；用于商业场景前请咨询律师。
"""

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
        self.setMinimumSize(720, 580)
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
        tabs.addTab(self._build_text(LEGAL_NOTE), "许可与法律")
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


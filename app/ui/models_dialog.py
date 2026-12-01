"""模型管理对话框：看每个模型是否就绪、在哪个目录，并可做 SHA256 完整性校验。

本版本权重随项目分发，不需要联网下载；FR-207 的"下载"部分在本项目里体现为
"随包分发 + 校验"，所以界面只做状态与校验。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHBoxLayout,
    QVBoxLayout,
)

from app.separation.models import ModelStatus, verify_sha256
from app.ui.usage_dialog import fmt_size


class HashChecker(QThread):
    """后台计算模型文件的 SHA256（1.4 GB 量级，不能卡 UI）。"""

    progress = Signal(float, str)
    finishedChecking = Signal(object)      # dict[model_key, bool]

    def __init__(self, statuses: list[ModelStatus], parent=None) -> None:
        super().__init__(parent)
        self.statuses = statuses

    def run(self) -> None:                 # noqa: D102
        results: dict[str, bool] = {}
        todo = [(s, f) for s in self.statuses for f in s.spec.files
                if f.sha256 is not None]
        ok_fraction = 0.0
        for index, (status, item) in enumerate(todo):
            try:
                ok = verify_sha256(Path(item.path), item.sha256 or "")
            except OSError:
                ok = False
            results[status.key] = results.get(status.key, True) and ok
            ok_fraction = (index + 1) / max(1, len(todo))
            self.progress.emit(ok_fraction, f"校验 {status.spec.name} / {item.label}")
        self.finishedChecking.emit(results)


class ModelsDialog(QDialog):
    def __init__(self, statuses: list[ModelStatus], models_dir: Path,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("模型状态")
        self.setMinimumSize(760, 420)
        self._statuses = statuses
        self._models_dir = Path(models_dir)
        self._checker: HashChecker | None = None
        self._verified: dict[str, bool] = {}

        self.table = QTableWidget(len(statuses), 4)
        self.table.setHorizontalHeaderLabels(["模型", "用途", "状态", "体积"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._fill()

        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet("color: #8b949e;")
        self.table.currentCellChanged.connect(self._show_detail)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()

        check_btn = QPushButton("校验完整性（SHA256）")
        check_btn.clicked.connect(self._on_check)
        open_btn = QPushButton("打开模型目录")
        open_btn.clicked.connect(self._open_models_dir)
        self.check_btn = check_btn

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.reject)

        note = QLabel("权重随项目分发，安装后全程离线。校验和与 docs/model-manifest.md 一致；"
                      "缺失时按该文档的「重新获取」补回。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8b949e;")

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.detail)
        layout.addWidget(self.progress)
        layout.addWidget(note)
        actions = QHBoxLayout()
        actions.addWidget(check_btn)
        actions.addWidget(open_btn)
        actions.addStretch(1)
        actions.addWidget(close_btn)
        layout.addLayout(actions)

    # ---------- 表格 ----------
    def _fill(self) -> None:
        for row, status in enumerate(self._statuses):
            name = QTableWidgetItem(status.spec.name)
            purpose = QTableWidgetItem(status.spec.purpose)
            purpose.setToolTip("\n".join(str(f.path) for f in status.spec.files))
            state_text = status.summary()
            if status.key in self._verified:
                state_text += "（校验通过）" if self._verified[status.key] else "（校验不通过）"
            state = QTableWidgetItem(state_text)
            if not status.spec.wired:
                state.setForeground(Qt.GlobalColor.gray)
            elif status.ready:
                state.setForeground(Qt.GlobalColor.darkGreen)
            else:
                state.setForeground(Qt.GlobalColor.red)
            size = QTableWidgetItem(fmt_size(status.size_bytes))
            size.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                  | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, purpose)
            self.table.setItem(row, 2, state)
            self.table.setItem(row, 3, size)
        self.table.resizeRowsToContents()

    def _show_detail(self, row: int, *_args) -> None:
        if 0 <= row < len(self._statuses):
            status = self._statuses[row]
            parts = [f"许可：{status.spec.license_note}"] if status.spec.license_note else []
            parts += list(status.problems)
            parts += [str(f.path) for f in status.spec.files]
            self.detail.setText("\n".join(parts))

    # ---------- 动作 ----------
    def _open_models_dir(self) -> None:
        import subprocess
        try:
            subprocess.Popen(["explorer", str(self._models_dir)])
        except OSError as exc:
            QMessageBox.warning(self, "打不开目录", str(exc))

    def _on_check(self) -> None:
        if self._checker is not None and self._checker.isRunning():
            return
        self.progress.setValue(0)
        self.progress.show()
        self.check_btn.setEnabled(False)
        self._checker = HashChecker(self._statuses, parent=self)
        self._checker.progress.connect(self._on_progress)
        self._checker.finishedChecking.connect(self._on_checked)
        self._checker.start()

    def _on_progress(self, fraction: float, message: str) -> None:
        self.progress.setValue(int(fraction * 100))
        self.detail.setText(message)

    def _on_checked(self, results: dict) -> None:
        self._verified = dict(results)
        self.check_btn.setEnabled(True)
        self.progress.hide()
        self._fill()
        failed = [key for key, ok in results.items() if not ok]
        if failed:
            self.detail.setText("以下模型校验不通过：" + "、".join(failed))
        else:
            self.detail.setText("全部校验通过。")

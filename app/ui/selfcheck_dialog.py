"""自检对话框：首次运行自动弹一次，也可从设置里手动再跑（FR-801 的预防侧）。"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.selfcheck import LEVEL_FAIL, LEVEL_OK, LEVEL_WARN, CheckResult, overall_level

STATUS_TEXT = {LEVEL_OK: "通过", LEVEL_WARN: "注意", LEVEL_FAIL: "失败"}
STATUS_COLOR = {LEVEL_OK: "#3fb950", LEVEL_WARN: "#d9a536", LEVEL_FAIL: "#e5484d"}


class SelfcheckDialog(QDialog):
    def __init__(self, results: list[CheckResult],
                 rerun_fn: Callable[[], list[CheckResult]] | None = None,
                 first_run: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("首次运行自检" if first_run else "运行自检")
        self.setMinimumSize(720, 380)
        self._rerun_fn = rerun_fn

        self.summary = QLabel("")
        self.summary.setStyleSheet("font-weight: bold; font-size: 14px;")

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["检查项", "结果", "详情", "建议"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setWordWrap(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        self.rerun_btn = QPushButton("重新检查")
        self.rerun_btn.setEnabled(rerun_fn is not None)
        self.rerun_btn.clicked.connect(self._on_rerun)
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)

        actions = QHBoxLayout()
        actions.addWidget(self.rerun_btn)
        actions.addStretch(1)
        actions.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addLayout(actions)

        self.set_results(results)

    # ---------- 数据 ----------
    def set_results(self, results: list[CheckResult]) -> None:
        level = overall_level(results)
        self.summary.setText({
            LEVEL_OK: "全部检查通过，可以开始使用。",
            LEVEL_WARN: "有几项需要注意，但基本功能可用。",
            LEVEL_FAIL: "有检查未通过，部分功能会不可用。",
        }[level])
        self.summary.setStyleSheet(f"font-weight: bold; font-size: 14px; "
                                   f"color: {STATUS_COLOR[level]};")

        self.table.setRowCount(0)
        for result in results:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(result.label))
            status = QTableWidgetItem(STATUS_TEXT.get(result.level, result.level))
            status.setForeground(QColor(STATUS_COLOR.get(result.level, "#c9d1d9")))
            self.table.setItem(row, 1, status)
            self.table.setItem(row, 2, QTableWidgetItem(result.detail))
            self.table.setItem(row, 3, QTableWidgetItem(result.action))
        self.table.resizeRowsToContents()

    def _on_rerun(self) -> None:
        if self._rerun_fn is None:
            return
        self.set_results(self._rerun_fn())


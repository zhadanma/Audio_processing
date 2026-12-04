"""磁盘占用对话框（FR-604）：看每个分离结果占多少，可删除某一级释放空间。"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.disk_usage import UsageItem, total_usage
from app.ui import theme


def fmt_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = size / 1024.0
    for unit in ("KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GB"


class UsageDialog(QDialog):
    """只读扫描 + 删除动作；删除后重新扫描刷新列表。"""

    def __init__(self, report_fn: Callable[[], list[UsageItem]],
                 remove_fn: Callable[[str], bool],
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("磁盘占用")
        self.setMinimumSize(600, 380)
        self._report_fn = report_fn
        self._remove_fn = remove_fn

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["项目", "文件数", "占用", "操作"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 92)

        self.total_label = QLabel("")
        self.total_label.setStyleSheet("font-weight: bold;")

        hint = QLabel("删除某个分离结果会同时删除它的分轨文件；删除鼓组细分后，"
                      "一级分离里的原鼓轨会重新参与混音。")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.TEXT_MUTED};")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.total_label)
        layout.addWidget(hint)
        layout.addWidget(buttons)

        self.refresh()

    # ---------- 数据 ----------
    def refresh(self) -> None:
        items = self._report_fn()
        self.table.setRowCount(0)
        for item in items:
            self._append_row(item)
        self.total_label.setText(
            f"项目总计 {fmt_size(total_usage(items))}，"
            f"{sum(i.files for i in items)} 个文件")

    def _append_row(self, item: UsageItem) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        label = QTableWidgetItem(item.label)
        label.setToolTip(str(item.path))
        self.table.setItem(row, 0, label)
        self.table.setItem(row, 1, self._cell(str(item.files)))
        self.table.setItem(row, 2, self._cell(fmt_size(item.size_bytes)))

        if item.removable:
            holder = QHBoxLayout()
            holder.setContentsMargins(2, 1, 2, 1)
            button = QPushButton("删除" if item.kind == "node" else "清空")
            button.setFixedWidth(64)
            button.clicked.connect(lambda _checked=False, i=item: self._on_remove(i))
            holder.addWidget(button)
            wrapper = QWidget()
            wrapper.setLayout(holder)
            self.table.setCellWidget(row, 3, wrapper)
        else:
            self.table.setItem(row, 3, self._cell(""))

    @staticmethod
    def _cell(text: str) -> QTableWidgetItem:
        cell = QTableWidgetItem(text)
        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight
                              | Qt.AlignmentFlag.AlignVCenter)
        return cell

    # ---------- 删除 ----------
    def _on_remove(self, item: UsageItem) -> None:
        kind = {"exports": "清空导出文件",
                "cache": "清空波形缓存"}.get(item.kind, "删除这一级分离结果")
        answer = QMessageBox.question(
            self, kind,
            f"{kind}？\n\n{item.label}\n占用 {fmt_size(item.size_bytes)}\n\n"
            f"文件会被直接删除（不进回收站）。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if item.kind in ("exports", "cache"):
            ok = self._remove_fn(item.kind)
        else:
            ok = self._remove_fn(item.key)
        if ok:
            self.refresh()

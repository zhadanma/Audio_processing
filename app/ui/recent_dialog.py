"""最近项目对话框：查看占用、打开、从列表移除、彻底删除（含全部分离音频）。

与「磁盘占用」对话框的分工：那边管**当前项目内部**的某一级分离结果；
这里管**整台机器上的历史项目**（一个项目 = 一个自包含文件夹，删掉即连同
原始音频、全部分离结果、波形缓存和导出文件一起删除）。
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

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
)

from app.core.disk_usage import dir_size
from app.ui.usage_dialog import fmt_size


class RecentProjectsDialog(QDialog):
    """列表 + 四个动作；删除/移除后原地刷新，不关闭窗口。"""

    def __init__(self,
                 paths_fn: Callable[[], list[Path]],
                 current_dir: Path | None,
                 delete_fn: Callable[[Path], bool],
                 forget_fn: Callable[[Path], bool],
                 open_fn: Callable[[Path], bool],
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("最近项目")
        self.setMinimumSize(720, 420)
        self._paths_fn = paths_fn
        self._current = Path(current_dir) if current_dir else None
        self._delete_fn = delete_fn
        self._forget_fn = forget_fn
        self._open_fn = open_fn

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["项目", "占用", "文件数", "位置"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        # 路径从中间省略，能同时看到盘符与项目名
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.setWordWrap(False)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.doubleClicked.connect(lambda _index: self._on_open())

        self.open_btn = QPushButton("打开")
        self.open_btn.clicked.connect(self._on_open)
        self.delete_btn = QPushButton("删除…")
        self.delete_btn.setToolTip("删除选中的项目文件夹：原始音频、全部分离结果、缓存与导出都会删除")
        self.delete_btn.clicked.connect(self._on_delete)
        self.forget_btn = QPushButton("从列表移除")
        self.forget_btn.setToolTip("只从「最近打开」里移除，不删除磁盘文件")
        self.forget_btn.clicked.connect(self._on_forget)

        hint = QLabel("删除是直接删除文件夹（不进回收站），不可撤销。"
                      "「从列表移除」只清掉菜单里的记录，文件保留。")
        hint.setWordWrap(True)
        hint.setObjectName("emptyHint")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(self.reject)

        actions = QHBoxLayout()
        actions.addWidget(self.open_btn)
        actions.addWidget(self.delete_btn)
        actions.addWidget(self.forget_btn)
        actions.addStretch(1)
        actions.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addWidget(hint)
        layout.addLayout(actions)

        self.refresh()

    # ---------- 列表 ----------
    def refresh(self) -> None:
        paths = list(self._paths_fn())
        self.table.setRowCount(0)
        for path in paths:
            self._append_row(Path(path))
        if self.table.rowCount():
            self.table.selectRow(0)
        self._update_buttons()

    def _append_row(self, path: Path) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        exists = (path / "project.json").exists()
        name = path.name + ("（当前）" if self._is_current(path) else "")
        if not exists:
            name += "（已丢失）"
        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.ItemDataRole.UserRole, str(path))
        name_item.setToolTip(str(path))
        self.table.setItem(row, 0, name_item)

        if exists:
            size, files = dir_size(path)
            self.table.setItem(row, 1, self._cell(fmt_size(size)))
            self.table.setItem(row, 2, self._cell(str(files)))
        else:
            self.table.setItem(row, 1, self._cell("—"))
            self.table.setItem(row, 2, self._cell("—"))
        self.table.setItem(row, 3, QTableWidgetItem(str(path)))

    @staticmethod
    def _cell(text: str) -> QTableWidgetItem:
        cell = QTableWidgetItem(text)
        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return cell

    def _is_current(self, path: Path) -> bool:
        return self._current is not None and str(path).lower() == str(self._current).lower()

    def _selected(self) -> list[tuple[Path, bool]]:
        """返回 [(路径, 目录是否还存在)]，保持表格顺序。"""
        out: list[tuple[Path, bool]] = []
        for index in sorted({item.row() for item in self.table.selectedItems()}):
            item = self.table.item(index, 0)
            if item is None:
                continue
            path = Path(item.data(Qt.ItemDataRole.UserRole))
            out.append((path, item.text().endswith("（已丢失）")))
        return out

    def _update_buttons(self) -> None:
        selection = self._selected()
        self.open_btn.setEnabled(len(selection) == 1 and not selection[0][1])
        self.delete_btn.setEnabled(any(not missing for _p, missing in selection))
        self.forget_btn.setEnabled(bool(selection))

    # ---------- 动作 ----------
    def _on_open(self) -> None:
        selection = self._selected()
        if len(selection) != 1:
            return
        path, missing = selection[0]
        if missing:
            QMessageBox.information(self, "无法打开", f"项目目录不存在：\n{path}")
            return
        if self._open_fn(path):
            self._current = path
            self.accept()

    def _on_delete(self) -> None:
        selection = [(p, m) for p, m in self._selected() if not m]
        if not selection:
            return
        total = sum(dir_size(p)[0] for p, _m in selection)
        names = "\n".join(f"· {p.name}" for p, _m in selection[:8])
        more = f"\n… 共 {len(selection)} 个" if len(selection) > 8 else ""
        answer = QMessageBox.question(
            self, "删除项目",
            f"删除以下 {len(selection)} 个项目？\n\n{names}{more}\n\n"
            f"共占用 {fmt_size(total)}，包含原始音频、全部分离结果、波形缓存与导出文件。\n"
            "文件会被直接删除（不进回收站），不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        failed = [p.name for p, _m in selection if not self._delete_fn(p)]
        if failed:
            QMessageBox.warning(self, "部分项目未删除",
                                "以下项目删除失败：\n" + "\n".join(failed))
        self._current = None if self._current and not self._current.exists() else self._current
        self.refresh()

    def _on_forget(self) -> None:
        selection = self._selected()
        if not selection:
            return
        for path, _missing in selection:
            self._forget_fn(path)
        self.refresh()

"""轨道面板：叶子轨与组行（M/S/增益），FR-302/303/308。

面板只负责"用户想改成什么"，生效与持久化由控制器完成；
数值回填时屏蔽信号，避免拖动滑块时被自己的刷新打断。
组行表示被细分替换掉的那条父轨（如 drums），它的增益是子轨的乘子、
静音/独奏向下作用。
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

STEM_LABELS = {
    "vocals": "人声", "drums": "鼓", "bass": "贝斯",
    "guitar": "吉他", "piano": "钢琴", "other": "其他",
    "kick": "底鼓", "snare": "军鼓", "toms": "嗵鼓", "cymbals": "镲片",
}
GAIN_MIN_DB = -60.0
GAIN_MAX_DB = 12.0

# 轨道显示顺序：鼓组细分出的子轨紧跟在 drums 组后面
STEM_ORDER = {
    "vocals": 0.0, "drums": 1.0,
    "kick": 1.1, "snare": 1.2, "toms": 1.3, "cymbals": 1.4,
    "bass": 2.0, "guitar": 3.0, "piano": 4.0, "other": 5.0,
}


def label_for(key: str) -> str:
    stem = key.split(":", 1)[-1]
    return STEM_LABELS.get(stem, stem)


@dataclass(frozen=True)
class RowSpec:
    """一行轨道控件需要的最小信息。"""

    key: str
    label: str
    gain_db: float = 0.0
    muted: bool = False
    soloed: bool = False
    depth: int = 0
    is_group: bool = False
    ancestors: tuple[str, ...] = ()


class TrackRow(QWidget):
    """一条轨的 M/S/音量控件。"""

    changed = Signal(float, bool, bool)      # (gain_db, muted, soloed)
    selected = Signal(str)
    toggleRequested = Signal(str)            # 组行：展开/收起子轨

    def __init__(self, spec: RowSpec, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = spec.key
        self._gain_db = spec.gain_db
        self._muted = spec.muted
        self._soloed = spec.soloed
        self.is_group = spec.is_group
        self.setObjectName("trackRow")
        self.set_selected(False)

        self._collapsed = False
        self.name = QLabel(self._label_text(spec))
        self.name.setFixedWidth(88)
        if spec.is_group:
            font = self.name.font()
            font.setBold(True)
            self.name.setFont(font)
        self.name.setToolTip(spec.key)

        self.mute_btn = QPushButton("M")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setFixedWidth(26)
        self.mute_btn.setToolTip("静音" + ("（整组）" if spec.is_group else ""))
        self.mute_btn.setChecked(spec.muted)
        self.mute_btn.setStyleSheet(
            "QPushButton { padding: 0; } "
            "QPushButton:checked { background: #e5484d; color: white; border: none; }")
        self.mute_btn.toggled.connect(self._on_mute)

        self.solo_btn = QPushButton("S")
        self.solo_btn.setCheckable(True)
        self.solo_btn.setFixedWidth(26)
        self.solo_btn.setToolTip("独奏" + ("（整组）" if spec.is_group else ""))
        self.solo_btn.setChecked(spec.soloed)
        self.solo_btn.setStyleSheet(
            "QPushButton { padding: 0; } "
            "QPushButton:checked { background: #d9a536; color: black; border: none; }")
        self.solo_btn.toggled.connect(self._on_solo)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(GAIN_MIN_DB * 10), int(GAIN_MAX_DB * 10))
        self.slider.setValue(int(round(spec.gain_db * 10)))
        self.slider.setMinimumWidth(80)
        self.slider.valueChanged.connect(self._on_gain)

        self.value_label = QLabel(self._fmt(spec.gain_db))
        self.value_label.setFixedWidth(44)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight
                                      | Qt.AlignmentFlag.AlignVCenter)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6 + 14 * spec.depth, 1, 6, 1)
        layout.setSpacing(4)
        layout.addWidget(self.name)
        layout.addWidget(self.mute_btn)
        layout.addWidget(self.solo_btn)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.value_label)

    # ---------- 内部 ----------
    @staticmethod
    def _fmt(db: float) -> str:
        return "-∞" if db <= GAIN_MIN_DB else f"{db:+.1f}"

    def _on_gain(self, raw: int) -> None:
        self._gain_db = raw / 10.0
        self.value_label.setText(self._fmt(self._gain_db))
        self.changed.emit(self._gain_db, self._muted, self._soloed)

    def _on_mute(self, checked: bool) -> None:
        self._muted = bool(checked)
        self.changed.emit(self._gain_db, self._muted, self._soloed)

    def _on_solo(self, checked: bool) -> None:
        self._soloed = bool(checked)
        self.changed.emit(self._gain_db, self._muted, self._soloed)

    def set_state(self, gain_db: float, muted: bool, soloed: bool) -> None:
        """从项目数据回填（屏蔽信号，避免触发保存循环）。"""
        for w in (self.slider, self.mute_btn, self.solo_btn):
            w.blockSignals(True)
        self._gain_db, self._muted, self._soloed = gain_db, muted, soloed
        self.slider.setValue(int(round(gain_db * 10)))
        self.mute_btn.setChecked(muted)
        self.solo_btn.setChecked(soloed)
        self.value_label.setText(self._fmt(gain_db))
        for w in (self.slider, self.mute_btn, self.solo_btn):
            w.blockSignals(False)

    def _label_text(self, spec: RowSpec) -> str:
        if not spec.is_group:
            return spec.label
        return ("▸ " if self._collapsed else "▾ ") + spec.label

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        prefix = "▸ " if self._collapsed else "▾ "
        self.name.setText(prefix + self.name.text().lstrip("▸▾ ").strip())

    def set_selected(self, selected: bool) -> None:
        self.setStyleSheet(
            "#trackRow { background: rgba(88,166,255,40); }" if selected else "")

    def mousePressEvent(self, event) -> None:        # noqa: N802
        self.selected.emit(self.key)
        if self.is_group:
            self.toggleRequested.emit(self.key)
        super().mousePressEvent(event)


class TrackPanel(QWidget):
    """整块轨道面板。"""

    trackChanged = Signal(str, float, bool, bool)     # key, gain, muted, soloed
    trackSelected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows: dict[str, TrackRow] = {}
        self.current_key: str | None = None
        self._specs: dict[str, RowSpec] = {}
        self._collapsed: set[str] = set()

        self.header = QWidget()
        header_row = QHBoxLayout(self.header)
        header_row.setContentsMargins(6, 4, 6, 4)
        header_row.setSpacing(4)
        for text, width in (("轨道", 88), ("M", 26), ("S", 26)):
            label = QLabel(text)
            label.setFixedWidth(width)
            label.setStyleSheet("color: #8b949e; font-size: 11px;")
            header_row.addWidget(label)
        gain_label = QLabel("音量")
        gain_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        gain_label.setStyleSheet("color: #8b949e; font-size: 11px;")
        header_row.addWidget(gain_label, 1)
        header_row.addSpacing(44)

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(2)
        self.list_layout.addStretch(1)

        self.empty_label = QLabel(
            "还没有分轨\n\n"
            "点工具栏的「导入…」或按 Ctrl+O 选一首歌\n"
            "再点「分离」或按 Ctrl+R")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet("color: #8b949e;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.list_widget, 1)
        layout.addWidget(self.empty_label, 1)
        self.setMinimumWidth(320)

    # ---------- 数据 ----------
    def set_rows(self, specs: list[RowSpec]) -> None:
        """按解析结果重建/更新行。键集合不变时只回填数值。"""
        self.empty_label.setVisible(not specs)
        self.list_widget.setVisible(bool(specs))
        keys = [s.key for s in specs]
        if keys == list(self.rows.keys()):
            self._specs = {s.key: s for s in specs}
            for spec in specs:
                self.rows[spec.key].set_state(spec.gain_db, spec.muted, spec.soloed)
            self._apply_visibility()
            return

        self._clear()
        self._specs = {s.key: s for s in specs}
        for spec in specs:
            self._add_row(spec)
        self._apply_visibility()

    def _add_row(self, spec: RowSpec) -> None:
        row = TrackRow(spec, self)
        row.changed.connect(
            lambda gain, muted, soloed, k=spec.key:
            self.trackChanged.emit(k, gain, muted, soloed))
        row.selected.connect(self._on_row_selected)
        row.toggleRequested.connect(self._on_toggle)
        self.rows[spec.key] = row
        self.list_layout.insertWidget(self.list_layout.count() - 1, row)
        if self.current_key is None:
            self._on_row_selected(spec.key)

    def _on_toggle(self, key: str) -> None:
        if key in self._collapsed:
            self._collapsed.discard(key)
        else:
            self._collapsed.add(key)
        self._apply_visibility()

    def _apply_visibility(self) -> None:
        """收起的组：隐藏它下面所有子行（只影响显示，不影响混音）。"""
        for key, row in self.rows.items():
            spec = self._specs.get(key)
            if spec is None:
                continue
            hidden = any(ancestor in self._collapsed for ancestor in spec.ancestors)
            row.setVisible(not hidden)
            if spec.is_group:
                row.set_collapsed(key in self._collapsed)

    def _on_row_selected(self, key: str) -> None:
        self.current_key = key
        for row_key, row in self.rows.items():
            row.set_selected(row_key == key)
        self.trackSelected.emit(key)

    def select(self, key: str) -> None:
        if key in self.rows:
            self._on_row_selected(key)

    def state(self, key: str) -> tuple[float, bool, bool] | None:
        row = self.rows.get(key)
        return None if row is None else (row._gain_db, row._muted, row._soloed)

    def _clear(self) -> None:
        for row in self.rows.values():
            self.list_layout.removeWidget(row)
            row.deleteLater()
        self.rows.clear()
        self._specs.clear()
        self.current_key = None

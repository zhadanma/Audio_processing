"""轨道面板：叶子轨与组行（M/S/增益），FR-302/303/308。

面板只负责"用户想改成什么"，生效与持久化由控制器完成；
数值回填时屏蔽信号，避免拖动滑块时被自己的刷新打断。
组行表示被细分替换掉的那条父轨，它的增益是子轨的乘子、静音/独奏向下作用。

外观：行首有该轨色块（与波形行颜色一一对应），M/S 为语义色芯片，
空项目时显示居中的空状态卡片（按钮复用主窗口的导入流程）。
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.ui import icons, theme
from app.ui.waveform import color_for

STEM_LABELS = {
    "vocals": "人声", "drums": "鼓", "bass": "贝斯",
    "guitar": "吉他", "piano": "钢琴", "other": "其他",
    "kick": "底鼓", "snare": "军鼓", "toms": "嗵鼓", "cymbals": "镲片",
    "original": "原始音频",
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
    """一条轨的色块 + 名称 + M/S/音量控件。"""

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
        # 自定义 QWidget 只有设了 WA_StyledBackground 才会画 QSS 的底/边框
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(theme.ROW_HEIGHT)
        self._selected = False
        self._apply_selected_style()

        self._collapsed = False

        # 轨道色块：与波形行颜色一一对应（波形.py 的 color_for 是唯一权威）
        self.chip = QLabel()
        self.chip.setFixedSize(4, 14)
        self.chip.setStyleSheet(
            f"background: {color_for(spec.key)}; border-radius: 2px;")

        self.name = QLabel(self._label_text(spec))
        self.name.setObjectName("trackName")
        self.name.setFixedWidth(88)
        if spec.is_group:
            font = self.name.font()
            font.setBold(True)
            self.name.setFont(font)
        self.name.setToolTip(spec.key)

        self.mute_btn = QPushButton("M")
        self.mute_btn.setObjectName("chipM")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setFixedSize(22, 20)
        self.mute_btn.setToolTip("静音" + ("（整组）" if spec.is_group else ""))
        self.mute_btn.setChecked(spec.muted)
        self.mute_btn.toggled.connect(self._on_mute)

        self.solo_btn = QPushButton("S")
        self.solo_btn.setObjectName("chipS")
        self.solo_btn.setCheckable(True)
        self.solo_btn.setFixedSize(22, 20)
        self.solo_btn.setToolTip("独奏" + ("（整组）" if spec.is_group else ""))
        self.solo_btn.setChecked(spec.soloed)
        self.solo_btn.toggled.connect(self._on_solo)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(GAIN_MIN_DB * 10), int(GAIN_MAX_DB * 10))
        self.slider.setValue(int(round(spec.gain_db * 10)))
        self.slider.setMinimumWidth(80)
        self.slider.valueChanged.connect(self._on_gain)

        self.value_label = QLabel(self._fmt(spec.gain_db))
        self.value_label.setObjectName("gainValue")
        self.value_label.setFixedWidth(44)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight
                                      | Qt.AlignmentFlag.AlignVCenter)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10 + 14 * spec.depth, 0, 10, 0)
        layout.setSpacing(6)
        layout.addWidget(self.chip)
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

    def _apply_selected_style(self) -> None:
        """选中态用动态属性 + 重刷样式（全局 QSS 里定义 #trackRow[selected]）。"""
        self.setProperty("selected", bool(self._selected))
        self.style().unpolish(self)
        self.style().polish(self)

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        self._apply_selected_style()

    def mousePressEvent(self, event) -> None:        # noqa: N802
        self.selected.emit(self.key)
        if self.is_group:
            self.toggleRequested.emit(self.key)
        super().mousePressEvent(event)


class EmptyState(QWidget):
    """空项目状态：点阵底 + 衬线标题 + 说明 + 白色主按钮（复用现有导入流程）。"""

    importRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("emptyState")

        icon_label = QLabel()
        icon_label.setPixmap(icons.icon("note", 34, color=theme.TEXT_MUTED).pixmap(34, 34))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("尚未加载项目")
        title.setObjectName("emptyTitle")
        title.setFont(theme.display_font(24))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hint = QLabel("导入一首歌并分离，即可开始调音、试听与导出")
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)

        self.import_btn = QPushButton("导入音频…")
        self.import_btn.setObjectName("primaryButton")
        self.import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_btn.setFixedWidth(132)
        self.import_btn.clicked.connect(self.importRequested.emit)

        foot = QLabel("Ctrl+O 导入  ·  Ctrl+R 分离")
        foot.setObjectName("emptyFoot")
        foot.setFont(theme.micro_font(theme.SIZE_TINY))
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(10)
        layout.addStretch(1)
        layout.addWidget(icon_label)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addSpacing(6)
        layout.addWidget(self.import_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(2)
        layout.addWidget(foot)
        layout.addStretch(1)

    def paintEvent(self, event) -> None:             # noqa: N802
        """极淡点阵（与波形区空态同一语言），不画边框。"""
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 12))
        step = 16
        x = step // 2
        while x < self.width():
            y = step // 2
            while y < self.height():
                painter.drawRect(x, y, 1, 1)
                y += step
            x += step


class TrackPanel(QWidget):
    """整块轨道面板。"""

    trackChanged = Signal(str, float, bool, bool)     # key, gain, muted, soloed
    trackSelected = Signal(str)
    importRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows: dict[str, TrackRow] = {}
        self.current_key: str | None = None
        self._specs: dict[str, RowSpec] = {}
        self._collapsed: set[str] = set()

        self.header = QWidget()
        self.header.setObjectName("trackHeader")
        header_row = QHBoxLayout(self.header)
        header_row.setContentsMargins(10, 6, 10, 4)
        header_row.setSpacing(6)
        header_row.addSpacing(9)                      # 色块列
        for text, width in (("轨道", 88), ("M", 22), ("S", 22)):
            label = QLabel(text)
            label.setFixedWidth(width)
            label.setObjectName("panelCaption")
            header_row.addWidget(label)
        gain_label = QLabel("音量")
        gain_label.setObjectName("panelCaption")
        gain_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        header_row.addWidget(gain_label, 1)
        header_row.addSpacing(50)                     # 数值列宽

        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.list_layout.addStretch(1)
        self.list_widget.setVisible(False)   # 初始为空：显示空状态卡片

        self.empty_state = EmptyState()
        # 空状态里的「导入音频…」按钮 → 面板的 importRequested（主窗口接到 _on_import）
        self.empty_state.importRequested.connect(self.importRequested.emit)

        # 未分离时的提示：告诉用户"已导入、还没分离、可以直接听"
        self.preview_hint = QLabel("已导入原始音频 · 未分离 —— 可直接试听，点「分离」拆成 6 轨")
        self.preview_hint.setObjectName("panelHint")
        self.preview_hint.setWordWrap(True)
        self.preview_hint.setContentsMargins(10, 6, 10, 2)
        self.preview_hint.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(self.preview_hint)
        layout.addWidget(self.list_widget, 1)
        layout.addWidget(self.empty_state, 1)
        self.setMinimumWidth(320)

    # ---------- 数据 ----------
    def set_rows(self, specs: list[RowSpec], *, preview: bool = False) -> None:
        """按解析结果重建/更新行。键集合不变时只回填数值。

        `preview=True` 表示当前只有"原始音频"预览轨（还没分离），显示提示行。
        """
        self.empty_state.setVisible(not specs)
        self.list_widget.setVisible(bool(specs))
        self.preview_hint.setVisible(bool(specs) and preview)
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

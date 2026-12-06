"""轨道 EQ 行内编辑区：段选择 + 数值读数 + 曲线 + 旁通/重置（docs/09 §5.1）。

展开在轨道行的正下方（手风琴：同时只展开一条）。这里只负责"用户想改成什么"，
落库与推给混音器由控制器完成；`paramsChanged` 每改一点就发一次（自动保存 2 s
节流由控制器统一处理）。
"""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDoubleSpinBox,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.eq import (
    BAND_LABELS,
    BAND_RANGES,
    GAIN_MAX_DB,
    GAIN_MIN_DB,
    Q_MAX,
    Q_MIN,
    SLOPE_MAX,
    SLOPE_MIN,
    EqParams,
    flat_bands,
    sanitize,
    with_band,
)
from app.ui.eq_curve import EqCurve


def _spin(width: int, decimals: int, step: float, suffix: str) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setObjectName("eqSpin")
    box.setDecimals(decimals)
    box.setSingleStep(step)
    box.setSuffix(suffix)
    box.setFixedWidth(width)
    box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    # 边输入边生效会把"12"读成"1"再读成"12"，等回车/失焦再提交
    box.setKeyboardTracking(False)
    box.setAccelerated(True)
    return box


class EqEditor(QWidget):
    """一条轨的 5 段参量 EQ 编辑区。"""

    paramsChanged = Signal(object)      # EqParams
    collapseRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("eqEditor")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._key = ""
        self._params = EqParams()
        self._selected = 0
        self._syncing = False

        self.band_buttons: list[QPushButton] = []
        self.band_group = QButtonGroup(self)
        self.band_group.setExclusive(True)
        for index, label in enumerate(BAND_LABELS):
            button = QPushButton(str(index + 1))
            button.setObjectName("bandChip")
            button.setCheckable(True)
            button.setFixedSize(18, 18)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"第 {index + 1} 段：{label}")
            button.clicked.connect(lambda _checked=False, i=index: self.select_band(i))
            self.band_group.addButton(button, index)
            self.band_buttons.append(button)

        self.freq_spin = _spin(64, 0, 1.0, " Hz")
        self.freq_spin.setToolTip("中心频率 / 转折频率")
        self.gain_spin = _spin(60, 1, 0.1, " dB")
        self.gain_spin.setRange(GAIN_MIN_DB, GAIN_MAX_DB)
        self.gain_spin.setToolTip("增益（±15 dB）")
        self.q_spin = _spin(54, 2, 0.05, "")
        self.q_spin.setToolTip("Q 值（架式段为斜率 S）")

        self.bypass_btn = QPushButton("旁通")
        self.bypass_btn.setObjectName("eqAction")
        self.bypass_btn.setCheckable(True)
        self.bypass_btn.setToolTip("旁通这条轨的 EQ（参数保留）")
        self.bypass_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self.reset_btn = QPushButton("重置")
        self.reset_btn.setObjectName("eqAction")
        self.reset_btn.setToolTip("把 5 段增益全部归零")
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(3)
        for button in self.band_buttons:
            header.addWidget(button)
        header.addSpacing(3)
        header.addWidget(self.freq_spin)
        header.addWidget(self.gain_spin)
        header.addWidget(self.q_spin)
        header.addStretch(1)
        header.addWidget(self.bypass_btn)
        header.addWidget(self.reset_btn)

        self.curve = EqCurve()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 8)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addWidget(self.curve, 1)
        self.setMinimumHeight(150)
        self._layout = layout

        self.freq_spin.valueChanged.connect(self._on_freq)
        self.gain_spin.valueChanged.connect(self._on_gain)
        self.q_spin.valueChanged.connect(self._on_q)
        self.bypass_btn.toggled.connect(self._on_bypass)
        self.reset_btn.clicked.connect(self._on_reset)
        self.curve.bandEdited.connect(self._on_curve_edited)
        self.curve.bandSelected.connect(self._on_curve_selected)
        self._sync()

    # ---------- 外部接口 ----------
    @property
    def key(self) -> str:
        return self._key

    @property
    def params(self) -> EqParams:
        return self._params

    def set_track(self, key: str, color: str, params: EqParams,
                  sample_rate: int = 44100, depth: int = 0) -> None:
        """换到另一条轨：重置选中段、按层级缩进并回填参数。"""
        self._key = key
        self._layout.setContentsMargins(10 + 14 * int(depth), 4, 10, 8)
        self.curve.set_color(color)
        self.curve.set_sample_rate(sample_rate)
        self.set_params(params)
        self.select_band(0)

    def set_params(self, params: EqParams) -> None:
        """外部状态回填（打开项目 / 撤销之类），不触发 `paramsChanged`。"""
        self._params = sanitize(params)
        self.curve.set_bands(self._params.bands)
        self.curve.set_enabled(self._params.enabled)
        self._sync()

    def select_band(self, index: int) -> None:
        index = max(0, min(int(index), len(self.band_buttons) - 1))
        self._selected = index
        self.curve.set_selected(index)
        self._sync()

    # ---------- 内部 ----------
    def _sync(self) -> None:
        """把 `_params` + 选中段回填到控件（屏蔽信号，避免自触发）。"""
        band = self._params.bands[self._selected]
        self._syncing = True
        try:
            low, high = BAND_RANGES[self._selected]
            self.freq_spin.setRange(low, high)
            self.freq_spin.setValue(band.freq_hz)
            if band.kind == "peak":
                self.q_spin.setRange(Q_MIN, Q_MAX)
                self.q_spin.setPrefix("Q ")
                self.q_spin.setToolTip("Q 值（峰值段：越窄越大）")
            else:
                self.q_spin.setRange(SLOPE_MIN, SLOPE_MAX)
                self.q_spin.setPrefix("S ")
                self.q_spin.setToolTip("斜率 S（架式段：0.5 缓 → 1.5 陡）")
            self.q_spin.setValue(band.q)
            self.gain_spin.setValue(band.gain_db)

            for index, button in enumerate(self.band_buttons):
                button.setChecked(index == self._selected)
                active = abs(self._params.bands[index].gain_db) >= 0.01
                button.setProperty("active", "true" if active else "false")
                button.style().unpolish(button)
                button.style().polish(button)

            self.bypass_btn.blockSignals(True)
            self.bypass_btn.setChecked(not self._params.enabled)
            self.bypass_btn.blockSignals(False)
            self.reset_btn.setEnabled(not self._params.is_flat)
        finally:
            self._syncing = False

    def _emit(self) -> None:
        if self._syncing:
            return
        self.curve.set_bands(self._params.bands)
        self.curve.set_enabled(self._params.enabled)
        self._sync()
        self.paramsChanged.emit(self._params)

    def _on_freq(self, value: float) -> None:
        if self._syncing:
            return
        self._params = with_band(self._params, self._selected, freq_hz=float(value))
        self._emit()

    def _on_gain(self, value: float) -> None:
        if self._syncing:
            return
        self._params = with_band(self._params, self._selected, gain_db=float(value))
        self._emit()

    def _on_q(self, value: float) -> None:
        if self._syncing:
            return
        self._params = with_band(self._params, self._selected, q=float(value))
        self._emit()

    def _on_bypass(self, checked: bool) -> None:
        if self._syncing:
            return
        self._params = replace(self._params, enabled=not checked)
        self._emit()

    def _on_reset(self) -> None:
        self._params = EqParams(enabled=True, bands=flat_bands())
        self.curve.set_bands(self._params.bands)
        self.curve.set_enabled(True)
        self._sync()
        self.paramsChanged.emit(self._params)

    def _on_curve_edited(self, index: int, freq: float, gain: float, q: float) -> None:
        self._params = with_band(self._params, index, freq_hz=freq,
                                 gain_db=gain, q=q)
        if index == self._selected:
            self._syncing = True
            try:
                self.freq_spin.setValue(freq)
                self.gain_spin.setValue(gain)
                self.q_spin.setValue(q)
            finally:
                self._syncing = False
            self._sync_band_chips()
        self.paramsChanged.emit(self._params)

    def _on_curve_selected(self, index: int) -> None:
        if index < 0:
            return
        self._selected = index
        self._sync()

    def _sync_band_chips(self) -> None:
        for index, button in enumerate(self.band_buttons):
            active = abs(self._params.bands[index].gain_db) >= 0.01
            button.setProperty("active", "true" if active else "false")
            button.style().unpolish(button)
            button.style().polish(button)
        self.reset_btn.setEnabled(not self._params.is_flat)

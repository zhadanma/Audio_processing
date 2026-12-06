"""主窗口：菜单 / 状态栏 / 轨道面板 / 波形视图 / 传输条。

M1 的闭环：导入 → 分离 → 调音（M/S/增益）→ 试听 → 导出。
界面只负责把用户动作转给 `AppController`，再按信号回填状态；
播放、混音与导出的数学都在 `app/core` 里，与 UI 无关。
"""
from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QKeySequence,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.controller import AppController
from app.core.mix_params import SOURCE_KEY, ResolvedMix
from app.core.mixdown import default_export_path
from app.settings import Settings
from app.ui import brand, icons, motion, theme
from app.ui.about_dialog import AboutDialog
from app.ui.export_dialog import ExportDialog
from app.ui.selfcheck_dialog import SelfcheckDialog
from app.ui.settings_dialog import SettingsDialog
from app.ui.track_panel import STEM_ORDER, RowSpec, TrackPanel, label_for
from app.ui.models_dialog import ModelsDialog
from app.ui.recent_dialog import RecentProjectsDialog
from app.ui.usage_dialog import UsageDialog
from app.ui.waveform import PeakLoader, WaveformView


class WorkspaceBackground(QWidget):
    """中央画布：中性近黑底 + 极淡点阵网格（静态，贴图平铺，零逐帧成本）。"""

    _TILE = 16

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        tile = QPixmap(self._TILE, self._TILE)
        tile.fill(Qt.GlobalColor.transparent)
        painter = QPainter(tile)
        painter.fillRect(self._TILE // 2, self._TILE // 2, 1, 1,
                         QColor(255, 255, 255, 8))
        painter.end()
        self._dots = QBrush(tile)

    def paintEvent(self, event) -> None:            # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101010"))
        painter.fillRect(self.rect(), self._dots)


class TransportBar(QWidget):
    """传输条：播放控制 + 时间显示 + 进度拖动 + A/B 循环 + 主音量。"""

    playToggled = Signal(bool)
    stopRequested = Signal()
    seekRequested = Signal(float)          # 0..1 归一化位置
    masterVolumeChanged = Signal(float)    # dB
    loopARequested = Signal()
    loopBRequested = Signal()
    loopToggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._playing = False
        self._duration = 0.0
        self._dragging = False
        self._loop_a: float | None = None
        self._loop_b: float | None = None

        self.play_btn = QPushButton()
        self.play_btn.setObjectName("playButton")
        self.play_btn.setFixedSize(40, 40)
        self.play_btn.setIconSize(QSize(18, 18))
        self.play_btn.setIcon(icons.icon("play", 18, color=theme.TEXT_ON_LIGHT,
                                         disabled=theme.TEXT_FAINT))
        self.play_btn.setToolTip("播放 / 暂停 (Space)")
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._on_play_clicked)

        self.stop_btn = QPushButton()
        self.stop_btn.setObjectName("stopButton")
        self.stop_btn.setFixedSize(32, 32)
        self.stop_btn.setIconSize(QSize(13, 13))
        self.stop_btn.setIcon(icons.icon("stop", 13, color="#B0B0B0"))
        self.stop_btn.setToolTip("停止并回到开头")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stopRequested.emit)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("timeLabel")
        self.time_label.setMinimumWidth(120)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setObjectName("positionSlider")
        self.position.setRange(0, 1000)
        self.position.setToolTip("点击或拖动定位")
        self.position.setCursor(Qt.CursorShape.PointingHandCursor)
        self.position.sliderPressed.connect(self._on_slider_pressed)
        self.position.sliderReleased.connect(self._on_slider_released)
        self.position.sliderMoved.connect(self._on_slider_moved)

        self.loop_a_btn = QPushButton("A")
        self.loop_a_btn.setObjectName("loopChip")
        self.loop_a_btn.setFixedWidth(28)
        self.loop_a_btn.setToolTip("把 A 点设在当前播放位置")
        self.loop_a_btn.clicked.connect(self.loopARequested.emit)

        self.loop_b_btn = QPushButton("B")
        self.loop_b_btn.setObjectName("loopChip")
        self.loop_b_btn.setFixedWidth(28)
        self.loop_b_btn.setToolTip("把 B 点设在当前播放位置")
        self.loop_b_btn.clicked.connect(self.loopBRequested.emit)

        self.loop_btn = QPushButton("循环")
        self.loop_btn.setObjectName("loopToggle")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setEnabled(False)
        self.loop_btn.setToolTip("在 A/B 之间循环播放")
        self.loop_btn.toggled.connect(self.loopToggled.emit)

        self.loop_label = QLabel("")
        self.loop_label.setObjectName("loopRange")
        self.loop_label.setMinimumWidth(120)

        self.volume_label = QLabel("主音量")
        self.volume_label.setObjectName("transportCaption")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setObjectName("volumeSlider")
        self.volume.setRange(-600, 120)          # -60.0 dB ~ +12.0 dB（FR-305）
        self.volume.setValue(0)
        self.volume.setFixedWidth(140)
        self.volume.setToolTip("主增益（dB）")
        self.volume.valueChanged.connect(self._on_volume_changed)
        self.volume_value = QLabel("+0.0 dB")
        self.volume_value.setObjectName("volumeValue")
        self.volume_value.setMinimumWidth(52)
        self.volume_value.setAlignment(Qt.AlignmentFlag.AlignRight
                                       | Qt.AlignmentFlag.AlignVCenter)

        self.setObjectName("transportBar")
        # 自定义 QWidget 需要这个属性才会绘制 QSS 背景与边框
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(60)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)
        layout.addWidget(self.play_btn)
        layout.addSpacing(2)
        layout.addWidget(self.stop_btn)
        layout.addSpacing(6)
        layout.addWidget(self.time_label)
        layout.addWidget(self.position, 1)
        layout.addSpacing(6)
        layout.addWidget(self.loop_a_btn)
        layout.addWidget(self.loop_b_btn)
        layout.addWidget(self.loop_btn)
        layout.addWidget(self.loop_label)
        layout.addSpacing(6)
        layout.addWidget(self.volume_label)
        layout.addWidget(self.volume)
        layout.addWidget(self.volume_value)

    # ---------- 交互 ----------
    def _on_play_clicked(self) -> None:
        self.playToggled.emit(not self._playing)

    def _on_volume_changed(self, value: int) -> None:
        self.volume_value.setText(f"{value / 10.0:+.1f} dB")
        self.masterVolumeChanged.emit(value / 10.0)

    def _on_slider_pressed(self) -> None:
        self._dragging = True

    def _on_slider_released(self) -> None:
        self._dragging = False
        self.seekRequested.emit(self.position.value() / 1000.0)

    def _on_slider_moved(self, value: int) -> None:
        if self._duration > 0:
            self._render_time(value / 1000.0 * self._duration)
        self.seekRequested.emit(value / 1000.0)

    # ---------- 状态回填 ----------
    def set_playing(self, playing: bool) -> None:
        self._playing = playing
        self.play_btn.setIcon(
            icons.icon("pause" if playing else "play", 18,
                       color=theme.TEXT_ON_LIGHT, disabled=theme.TEXT_FAINT))

    def set_duration(self, seconds: float) -> None:
        self._duration = max(0.0, float(seconds))
        self._render_time(0.0)

    def set_position(self, seconds: float) -> None:
        if self._dragging:
            return
        if self._duration > 0:
            value = int(round(max(0.0, min(seconds, self._duration))
                              / self._duration * 1000))
            self.position.blockSignals(True)
            self.position.setValue(value)
            self.position.blockSignals(False)
        self._render_time(seconds)

    def set_master_db(self, db: float) -> None:
        self.volume.blockSignals(True)
        self.volume.setValue(int(round(db * 10)))
        self.volume.blockSignals(False)
        self.volume_value.setText(f"{db:+.1f} dB")

    # ---------- 循环 ----------
    def set_loop_points(self, a: float | None, b: float | None) -> None:
        self._loop_a, self._loop_b = a, b
        ready = a is not None and b is not None and b - a > 0.05
        self.loop_btn.setEnabled(ready)
        if ready:
            self.loop_label.setText(f"A {self._fmt_time(a)} – B {self._fmt_time(b)}")
        else:
            self.loop_label.setText("A – B")
            self.loop_btn.blockSignals(True)
            self.loop_btn.setChecked(False)
            self.loop_btn.blockSignals(False)

    @property
    def loop_enabled(self) -> bool:
        return self.loop_btn.isChecked()

    def set_loop_enabled(self, enabled: bool) -> None:
        self.loop_btn.blockSignals(True)
        self.loop_btn.setChecked(bool(enabled))
        self.loop_btn.blockSignals(False)

    @staticmethod
    def _fmt_time(seconds: float) -> str:
        return f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"

    def _render_time(self, current_s: float) -> None:
        self.time_label.setText(
            f"{self._fmt_time(max(0.0, current_s))} / {self._fmt_time(self._duration)}")


class MainWindow(QMainWindow):
    """主窗口。"""

    def __init__(self, settings: Settings,
                 controller: AppController | None = None) -> None:
        super().__init__()
        self.settings = settings
        self.controller = controller
        self._peaks_key: tuple[str, ...] | None = None
        self._peaks_loader: PeakLoader | None = None
        self._loop_a: float | None = None
        self._loop_b: float | None = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(brand.app_icon())
        self.resize(1360, 840)

        self._build_actions()
        self._build_toolbar()
        self._build_status_widgets()
        self._build_central()
        self._build_menu()
        self._build_shortcuts()
        if self.controller is not None:
            self._connect_controller()
            # 首次运行自检推迟到启动窗淡出之后，否则会弹在启动窗后面
            QTimer.singleShot(1600, self._maybe_first_run)
        self.statusBar().showMessage("就绪 —— 导入一首歌开始，或打开最近项目")
        self.transport.set_master_db(self.settings.master_volume_db)
        # 控制器可能已经打开了项目（窗口晚于项目创建）：主动同步一次初始状态
        if self.controller is not None and self.controller.project is not None:
            self._on_project_changed(self.controller.project)
            self._on_mix_changed(self.controller.resolved_mix())

    # ---------- 入场动效 ----------
    def play_entrance(self) -> None:
        """主窗口分层入场：整窗淡入 + 工具栏/面板/传输条错峰浮现。

        只动 opacity，不碰布局；每块动画结束后立刻摘掉 QGraphicsOpacityEffect，
        避免离屏合成影响 pyqtgraph 的绘制性能。系统关闭动画时直接显示。
        """
        if not motion.animations_enabled():
            self.setWindowOpacity(1.0)
            self.waveform.setFocus()
            return
        self.setWindowOpacity(0.0)
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(theme.MOTION_BASE)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

        blocks = [w for w in (getattr(self, "toolbar", None), self._left_card,
                              self._right_card, self.transport) if w is not None]
        for index, widget in enumerate(blocks):
            QTimer.singleShot(theme.MOTION_DELAY + index * theme.MOTION_STAGGER,
                              lambda w=widget: self._fade_in(w))
        # 焦点别停在菜单栏（否则启动时"文件"上会有一个高亮框）
        QTimer.singleShot(theme.MOTION_FOCUS, self._focus_workspace)
        # 兜底：万一平台不支持窗口透明度动画，别把窗口留在全透明状态
        QTimer.singleShot(900, self._ensure_opaque)

    def _ensure_opaque(self) -> None:
        try:
            self.setWindowOpacity(1.0)
        except RuntimeError:                 # 窗口已销毁
            pass

    def _focus_workspace(self) -> None:
        try:
            self.waveform.setFocus()
        except RuntimeError:                 # 窗口在动画期间已销毁
            pass

    @staticmethod
    def _fade_in(widget: QWidget, duration: int = theme.MOTION_BASE) -> None:
        try:
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0)
            widget.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", widget)
            anim.setDuration(duration)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda w=widget: MainWindow._clear_effect(w))
            anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        except RuntimeError:                 # 窗口在动画期间已销毁
            pass

    @staticmethod
    def _clear_effect(widget: QWidget) -> None:
        try:
            widget.setGraphicsEffect(None)
        except RuntimeError:
            pass

    # ---------- 菜单与动作 ----------
    def _build_actions(self) -> None:
        # 这 7 个动作只出现在工具栏（按钮），菜单里不再重复；因此文字是按钮文案，
        # 不带 &助记符，快捷键写进 tooltip 与 statusTip。
        self.act_import = QAction("导入…", self)
        self.act_import.setShortcut(QKeySequence.StandardKey.Open)
        self.act_import.setToolTip("导入音频文件（Ctrl+O）")
        self.act_import.triggered.connect(self._on_import)

        self.act_open = QAction("打开项目…", self)
        self.act_open.setToolTip("打开已有项目文件夹")
        self.act_open.triggered.connect(self._on_open_project)

        self.act_separate = QAction("分离", self)
        self.act_separate.setShortcut("Ctrl+R")
        self.act_separate.setToolTip("用 6 轨 BS-RoFormer 分离当前项目（Ctrl+R）")
        self.act_separate.triggered.connect(self._on_separate)
        self.act_separate.setEnabled(False)

        self.act_cancel = QAction("取消任务", self)
        self.act_cancel.setToolTip("取消正在进行的分离或导出")
        self.act_cancel.triggered.connect(self._on_cancel)
        self.act_cancel.setEnabled(False)

        self.act_drums = QAction("鼓组细分", self)
        self.act_drums.setShortcut("Ctrl+D")
        self.act_drums.setToolTip("用 DrumSep 把鼓轨拆成 底鼓/军鼓/嗵鼓/镲片（Ctrl+D）")
        self.act_drums.triggered.connect(self._on_separate_drums)
        self.act_drums.setEnabled(False)

        self.act_export = QAction("导出混音…", self)
        self.act_export.setShortcut("Ctrl+E")
        self.act_export.setToolTip("导出混音或分轨（Ctrl+E）")
        self.act_export.triggered.connect(self._on_export)
        self.act_export.setEnabled(False)

        self.act_save = QAction("保存", self)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save.setToolTip("保存项目（Ctrl+S）")
        self.act_save.triggered.connect(self._on_save)

        self.act_quit = QAction("退出(&Q)", self)
        self.act_quit.setIcon(icons.icon("quit"))
        self.act_quit.setShortcut("Ctrl+Q")
        self.act_quit.triggered.connect(self.close)

        self.act_settings = QAction("设置(&P)…", self)
        self.act_settings.setIcon(icons.icon("settings"))
        self.act_settings.triggered.connect(self._on_settings)

        self.act_selfcheck = QAction("运行自检(&K)…", self)
        self.act_selfcheck.setIcon(icons.icon("shield"))
        self.act_selfcheck.setToolTip("检查模型、ffmpeg、音频输出与计算设备")
        self.act_selfcheck.triggered.connect(self._on_selfcheck)

        self.act_models = QAction("模型状态(&M)…", self)
        self.act_models.setIcon(icons.icon("cpu"))
        self.act_models.setToolTip("查看分离模型是否就绪、所在目录，并校验完整性")
        self.act_models.triggered.connect(self._on_models)

        self.act_usage = QAction("磁盘占用(&U)…", self)
        self.act_usage.setIcon(icons.icon("database"))
        self.act_usage.setToolTip("查看各级分离结果占用的空间，可删除某一级")
        self.act_usage.triggered.connect(self._on_usage)
        self.act_usage.setEnabled(False)

        self.act_about = QAction("关于(&A)", self)
        self.act_about.setIcon(icons.icon("info"))
        self.act_about.triggered.connect(self._on_about)

        self.act_zoom_fit = QAction("波形适应窗口", self)
        self.act_zoom_fit.setIcon(icons.icon("fit"))
        self.act_zoom_fit.triggered.connect(lambda: self.waveform.zoom_to_fit())

        # 工具栏按钮图标（文字保留，见 _build_toolbar）
        self.act_import.setIcon(icons.icon("import"))
        self.act_open.setIcon(icons.icon("folder"))
        self.act_separate.setIcon(icons.icon("layers"))
        self.act_drums.setIcon(icons.icon("grid"))
        self.act_cancel.setIcon(icons.icon("cancel"))
        self.act_save.setIcon(icons.icon("save"))
        self.act_export.setIcon(icons.icon("export"))

        for action in (self.act_import, self.act_open, self.act_separate,
                       self.act_drums, self.act_cancel, self.act_save,
                       self.act_export):
            action.setStatusTip(action.toolTip())

    def _build_toolbar(self) -> None:
        """工具栏：应用的全部功能按钮（菜单里不重复出现）。

        分组：导入/打开 ｜ 分离/鼓组细分/取消 ｜ 保存/导出。
        """
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(16, 16))
        self.toolbar = tb
        # 图标 + 文字（文字按需求保留），悬停/禁用三态由 icons.py 的 QIcon 承担
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for action in (self.act_import, self.act_open):
            tb.addAction(action)
        tb.addSeparator()
        for action in (self.act_separate, self.act_drums, self.act_cancel):
            tb.addAction(action)
        tb.addSeparator()
        for action in (self.act_save, self.act_export):
            tb.addAction(action)
        # 分离是主操作：白底黑字（与空状态主按钮一致），图标同步换成深色
        primary = tb.widgetForAction(self.act_separate)
        if primary is not None:
            primary.setObjectName("primaryAction")
            self.act_separate.setIcon(
                icons.icon("layers", color=theme.TEXT_ON_LIGHT,
                           disabled=theme.TEXT_FAINT))

    def _build_status_widgets(self) -> None:
        """状态栏右侧常驻控件：分离设备与任务进度。

        工具栏只放"动作"按钮；设备与进度属于状态信息，放状态栏，
        既不和按钮抢位置，也不会像以前那样在工具栏里再出现一次。
        """
        bar = self.statusBar()

        self.device_label = QLabel("分离设备")
        self.device_combo = QComboBox()
        self.device_combo.addItem("自动", "auto")
        self.device_combo.addItem("CUDA", "cuda")
        self.device_combo.addItem("CPU", "cpu")
        index = self.device_combo.findData(self.settings.device)
        self.device_combo.setCurrentIndex(max(0, index))
        self.device_combo.setToolTip("分离计算设备：自动（有 NVIDIA 显卡时用 CUDA）")
        self.device_combo.currentIndexChanged.connect(self._on_device_changed)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedWidth(180)
        self.progress.setTextVisible(False)   # 百分比由右侧独立标签显示，避免文字被细条裁掉
        self.progress.setToolTip("当前任务进度")
        self.progress.hide()             # 空闲时不占视觉噪音

        self.progress_pct = QLabel("")
        self.progress_pct.setObjectName("progressPercent")
        self.progress_pct.setFixedWidth(38)
        self.progress_pct.setAlignment(Qt.AlignmentFlag.AlignRight
                                       | Qt.AlignmentFlag.AlignVCenter)
        self.progress_pct.hide()

        # 进度条放在设备控件左边：任务结束时它隐藏，右侧控件不会左右跳动
        bar.addPermanentWidget(self.progress)
        bar.addPermanentWidget(self.progress_pct)
        bar.addPermanentWidget(self.device_label)
        bar.addPermanentWidget(self.device_combo)

    def _build_central(self) -> None:
        """工作区：渐变画布上放两张玻璃卡片（轨道面板 / 波形），下方传输条。"""
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        left_card = QFrame()
        left_card.setObjectName("card")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(4, 4, 4, 4)
        self.track_panel = TrackPanel()
        left_layout.addWidget(self.track_panel)
        self._left_card = left_card

        right_card = QFrame()
        right_card.setObjectName("card")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(4, 4, 4, 4)
        self.waveform = WaveformView()
        self.waveform.set_follow(self.settings.follow_playhead)
        self.waveform.setMinimumWidth(520)
        right_layout.addWidget(self.waveform)
        self._right_card = right_card

        splitter.addWidget(left_card)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([420, 940])          # 左栏要放得下 EQ 编辑器（380 会挤）

        self.transport = TransportBar()
        self.transport.playToggled.connect(self._on_play_toggled)
        self.transport.stopRequested.connect(self._on_stop)
        self.transport.seekRequested.connect(self._on_seek_fraction)
        self.transport.masterVolumeChanged.connect(self._on_master_volume)
        self.transport.loopARequested.connect(self._on_loop_a)
        self.transport.loopBRequested.connect(self._on_loop_b)
        self.transport.loopToggled.connect(self._on_loop_toggled)

        self.waveform.seekRequested.connect(self._on_seek_seconds)
        self.track_panel.trackChanged.connect(self._on_track_changed)
        self.track_panel.eqChanged.connect(self._on_track_eq)
        # 空状态里的"导入音频…"按钮复用现有导入流程（无新业务逻辑）
        self.track_panel.importRequested.connect(self._on_import)

        container = WorkspaceBackground()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.transport)
        self.setCentralWidget(container)

    def _build_menu(self) -> None:
        """菜单只放"没有按钮"的命令。

        7 个功能按钮已在工具栏上，菜单里不再重复；这样同一个命令全界面只有一份
        入口，不会出现两行做同一件事。
        """
        mb = self.menuBar()
        m_file = mb.addMenu("文件(&F)")
        self.recent_menu = m_file.addMenu("最近打开")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        m_file.addSeparator()
        m_file.addAction(self.act_usage)
        m_file.addSeparator()
        m_file.addAction(self.act_quit)

        m_view = mb.addMenu("视图(&V)")
        m_view.addAction(self.act_zoom_fit)

        m_settings = mb.addMenu("设置(&S)")
        m_settings.addAction(self.act_selfcheck)
        m_settings.addAction(self.act_models)
        m_settings.addAction(self.act_settings)

        m_help = mb.addMenu("帮助(&H)")
        m_help.addAction(self.act_about)

    def _build_shortcuts(self) -> None:
        """FR-307：Space 播放/暂停，←/→ ±5 s，M 静音选中轨。"""
        self._add_shortcut("Space", self._toggle_play)
        self._add_shortcut("Left", lambda: self._nudge(-5.0))
        self._add_shortcut("Right", lambda: self._nudge(5.0))
        self._add_shortcut("M", self._toggle_mute_current)
        self._add_shortcut("L", self._toggle_loop)

    def _add_shortcut(self, key: str, slot) -> None:
        action = QAction(self)
        action.setShortcut(QKeySequence(key))
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        action.triggered.connect(slot)
        self.addAction(action)

    # ---------- 循环区间 ----------
    def _on_loop_a(self) -> None:
        if self.controller is None:
            return
        self._loop_a = self.controller.engine.position_s
        self._apply_loop()

    def _on_loop_b(self) -> None:
        if self.controller is None:
            return
        self._loop_b = self.controller.engine.position_s
        self._apply_loop()

    def _apply_loop(self) -> None:
        if self.controller is None:
            return
        a, b = self._loop_a, self._loop_b
        if a is not None and b is not None and b > a + 0.05:
            self.controller.set_loop(a, b)
            self.controller.set_loop_enabled(self.transport.loop_enabled)
            self.waveform.set_loop(a, b)
        elif a is not None and b is not None:
            self.statusBar().showMessage("B 点必须晚于 A 点，已取消循环")
            self.controller.clear_loop()
            self.waveform.clear_loop()
        self.transport.set_loop_points(a, b)

    def _on_loop_toggled(self, enabled: bool) -> None:
        if self.controller is None:
            return
        self.controller.set_loop_enabled(enabled)
        self.statusBar().showMessage("A/B 循环开" if enabled else "A/B 循环关")

    def _toggle_loop(self) -> None:
        if self.transport.loop_btn.isEnabled():
            self.transport.loop_btn.toggle()

    # ---------- 控制器接线 ----------
    def _connect_controller(self) -> None:
        c = self.controller
        c.projectChanged.connect(self._on_project_changed)
        c.mixChanged.connect(self._on_mix_changed)
        c.progressChanged.connect(self._on_progress)
        c.busyChanged.connect(self._on_busy)
        c.statusChanged.connect(lambda msg: self.statusBar().showMessage(msg))
        c.errorOccurred.connect(self._on_error)
        c.playbackStateChanged.connect(self._on_playback_state)
        c.playbackPositionChanged.connect(self._on_position)
        c.exportProgress.connect(self._on_progress)
        c.exportStarted.connect(self._on_export_started)
        c.exportFinished.connect(self._on_export_finished)
        c.exportFailed.connect(self._on_error)
        c.exportCancelled.connect(
            lambda: self.statusBar().showMessage("已取消导出（未留下半成品）"))
        c.longAudioWarning.connect(self._on_long_audio)
    # ---------- 动作 ----------
    def _on_import(self) -> None:
        if self.controller is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "导入音频", "",
            "音频文件 (*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.aiff)")
        if path:
            self.controller.import_file(Path(path))

    def _on_open_project(self) -> None:
        if self.controller is None:
            return
        start = str(self.controller.projects_dir)
        path = QFileDialog.getExistingDirectory(self, "打开项目（选择项目文件夹）", start)
        if path:
            self.controller.open_project(Path(path))

    def _on_separate(self) -> None:
        if self.controller is not None:
            self.progress.setValue(0)
            self.controller.start_separation()

    def _on_cancel(self) -> None:
        if self.controller is None:
            return
        self.controller.cancel_separation()
        self.controller.cancel_export()

    def _on_separate_drums(self) -> None:
        if self.controller is None:
            return
        self.progress.setValue(0)
        self.controller.start_drum_separation()

    def _on_save(self) -> None:
        if self.controller is not None:
            self.controller.save_project()
            self.statusBar().showMessage("项目已保存")

    def _on_export(self) -> None:
        if self.controller is None or self.controller.project is None \
                or self.controller.project_store is None:
            self.statusBar().showMessage("请先导入并分离歌曲")
            return
        if not self.controller.can_export():
            self._on_error("当前没有可导出的音轨，或已有任务在进行。")
            return
        ffmpeg = self.controller.export_ffmpeg()
        store = self.controller.project_store
        default = default_export_path(store.dir, self.controller.project.name, "wav24")
        resolved = self.controller.resolved_mix()
        tracks = [(t.key, label_for(t.key)) for t in resolved.tracks] if resolved else []
        current = self.track_panel.current_key
        preselected = [current] if current and any(k == current for k, _ in tracks) else []
        dialog = ExportDialog(default, has_ffmpeg=bool(ffmpeg),
                              normalize_default=self.settings.peak_normalize,
                              tracks=tracks, preselected=preselected, parent=self)
        if dialog.exec():
            stem_keys = dialog.stem_keys if dialog.mode == "stems" else None
            self.controller.start_export(dialog.out_path, dialog.fmt,
                                         dialog.normalize_peak,
                                         stem_keys=stem_keys,
                                         apply_gain=dialog.apply_gain)

    def _on_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if not dialog.exec():
            return
        new_settings = dialog.updated_settings()
        self.settings = new_settings
        self.waveform.set_follow(new_settings.follow_playhead)
        # 动效开关是应用内优先级：改完立即作用于空态（启动窗/入场下次启动生效）
        motion.set_enabled(new_settings.animations)
        self.waveform.refresh_motion()
        if self.controller is not None:
            self.controller.apply_settings(new_settings)

    def _on_models(self) -> None:
        if self.controller is None:
            self.statusBar().showMessage("应用尚未就绪")
            return
        dialog = ModelsDialog(self.controller.model_report(),
                              self.controller.adapter.models_dir, self)
        dialog.exec()

    def _on_usage(self) -> None:
        if self.controller is None or self.controller.project_store is None:
            self.statusBar().showMessage("请先导入或打开一个项目")
            return
        dialog = UsageDialog(self.controller.usage_report, self._usage_remove, self)
        dialog.exec()

    def _usage_remove(self, key: str) -> bool:
        if self.controller is None:
            return False
        if key == "exports":
            return self.controller.clear_exports()
        if key == "cache":
            return self.controller.clear_cache()
        return self.controller.remove_separation_node(key)

    def _on_about(self) -> None:
        if self.controller is None:
            return
        models = [status.spec for status in self.controller.model_report()]
        dialog = AboutDialog(models, self.controller.store.log_dir(),
                             self.controller.store.app_dir, self)
        dialog.exec()

    def _on_selfcheck(self) -> None:
        self._run_selfcheck(first_run=False)

    def _maybe_first_run(self) -> None:
        if self.controller is None or self.settings.selfcheck_done:
            return
        self._run_selfcheck(first_run=True)

    def _run_selfcheck(self, first_run: bool) -> None:
        if self.controller is None:
            return
        results = self.controller.selfcheck()
        dialog = SelfcheckDialog(results, rerun_fn=self.controller.selfcheck,
                                first_run=first_run, parent=self)
        dialog.exec()
        if first_run:
            self.controller.mark_selfcheck_done()
            self.settings.selfcheck_done = True

    def _on_device_changed(self) -> None:
        if self.controller is None:
            return
        device = self.device_combo.currentData()
        if device == self.settings.device:
            return
        self.settings = replace(self.settings, device=device)
        self.controller.apply_settings(self.settings)

    # ---------- 控制器的反馈 ----------
    def _on_project_changed(self, project) -> None:
        if project is None:
            self._reset_to_empty()
            return
        self.act_separate.setEnabled(True)
        self.act_export.setEnabled(bool(project.stems))
        self.act_usage.setEnabled(True)
        self._refresh_drum_action()
        self.setWindowTitle(f"{APP_NAME} — {project.name}")
        self.transport.set_duration(project.source.duration_s)
        self.transport.set_position(0.0)
        self._loop_a = self._loop_b = None
        self.transport.set_loop_points(None, None)
        self.waveform.clear_loop()

    def _reset_to_empty(self) -> None:
        """项目被关闭/删除后回到"没有项目"的状态（窗口仍可继续导入）。"""
        self.setWindowTitle(APP_NAME)
        self.transport.set_duration(0.0)
        self.transport.set_position(0.0)
        self.transport.set_playing(False)
        self._loop_a = self._loop_b = None
        self.transport.set_loop_points(None, None)
        self.waveform.clear_loop()
        self.waveform.set_tracks([])
        self.track_panel.set_rows([])
        self._peaks_key = None
        for action in (self.act_separate, self.act_export, self.act_usage,
                       self.act_drums):
            action.setEnabled(False)

    def _on_mix_changed(self, resolved: ResolvedMix | None) -> None:
        if resolved is None:
            self.track_panel.set_rows([])
            self.waveform.set_tracks([])
            self._peaks_key = None
            self.act_export.setEnabled(False)
            return
        preview = len(resolved.tracks) == 1 and resolved.tracks[0].key == SOURCE_KEY
        rows = self._track_rows(resolved, allow_eq=not preview)
        self.track_panel.set_rows(rows, preview=preview,
                                  sample_rate=resolved.sample_rate)
        has_stems = bool(self.controller is not None
                         and self.controller.project is not None
                         and self.controller.project.stems)
        self.act_export.setEnabled(bool(resolved.tracks) and has_stems)
        self._refresh_drum_action()
        # 波形按面板顺序排列（组本身没有音轨），保证左右两侧一一对应
        leaves = {t.key: t for t in resolved.tracks}
        entries = [(r.key, r.label, leaves[r.key].path)
                   for r in rows if not r.is_group and r.key in leaves]
        key = tuple(str(p) for _k, _l, p in entries)
        if not entries:
            self._peaks_key = None
            self.waveform.set_tracks([])
            return
        if key == self._peaks_key:
            return
        self._peaks_key = key
        self._start_peak_loader(entries)

    def _track_rows(self, resolved: ResolvedMix, *,
                    allow_eq: bool = True) -> list[RowSpec]:
        """把解析结果展开成"组行 + 叶子行"，组的增益/静音/独奏向下作用于子轨。"""
        project = self.controller.project if self.controller else None
        mix = project.mix.tracks if project is not None else {}
        rows: list[RowSpec] = []
        seen: set[str] = set()
        for leaf in resolved.tracks:
            for depth, ancestor in enumerate(leaf.spec.ancestors):
                if ancestor in seen:
                    continue
                seen.add(ancestor)
                state = mix.get(ancestor)
                rows.append(RowSpec(
                    key=ancestor, label=label_for(ancestor) + "（细分）",
                    gain_db=state.gain_db if state else 0.0,
                    muted=state.muted if state else False,
                    soloed=state.soloed if state else False,
                    depth=depth, is_group=True,
                    ancestors=leaf.spec.ancestors[:depth]))
            state = mix.get(leaf.key)
            rows.append(RowSpec(
                key=leaf.key, label=label_for(leaf.key),
                gain_db=state.gain_db if state else 0.0,
                muted=state.muted if state else False,
                soloed=state.soloed if state else False,
                depth=len(leaf.spec.ancestors), is_group=False,
                ancestors=leaf.spec.ancestors,
                eq=(leaf.eq if allow_eq else None)))
        rows.sort(key=lambda r: (STEM_ORDER.get(r.key.split(":")[-1], 99.0), r.depth))
        return rows

    def _refresh_drum_action(self) -> None:
        can = (self.controller is not None
               and self.controller.expandable_drum_parent() is not None)
        self.act_drums.setEnabled(bool(can))

    def _start_peak_loader(self, entries) -> None:
        if self._peaks_loader is not None and self._peaks_loader.isRunning():
            self._peaks_loader.requestInterruption()
            self._peaks_loader.wait(2000)
        cache_dir = None
        if self.controller is not None and self.controller.project_store is not None:
            cache_dir = self.controller.project_store.dir / "cache"
        loader = PeakLoader(entries, parent=self, cache_dir=cache_dir)
        loader.loaded.connect(self._on_peaks_loaded)
        loader.failed.connect(lambda msg: self.statusBar().showMessage(f"波形生成失败：{msg}"))
        self._peaks_loader = loader
        self.statusBar().showMessage("正在生成波形…")
        loader.start()

    def _on_peaks_loaded(self, items) -> None:
        self.waveform.set_tracks(list(items))
        if self.controller is not None:
            self.waveform.set_position(self.controller.engine.position_s)
        has_stems = bool(self.controller is not None
                         and self.controller.project is not None
                         and self.controller.project.stems)
        if not has_stems and len(items) == 1:
            # 还没分离：这是原始音频预览轨
            self.statusBar().showMessage(
                "原始音频已就绪 —— 可直接播放试听；点「分离」拆成 6 条轨")
        else:
            self.statusBar().showMessage(f"波形就绪：{len(items)} 轨")

    def _on_progress(self, fraction: float, message: str) -> None:
        percent = int(max(0.0, min(1.0, fraction)) * 100)
        self.progress.setValue(percent)
        self.progress_pct.setText(f"{percent}%")
        self.statusBar().showMessage(message)

    def _on_busy(self, busy: bool) -> None:
        has_project = self.controller is not None and self.controller.project is not None
        self.act_separate.setEnabled(not busy and has_project)
        self.act_cancel.setEnabled(busy)
        self.act_import.setEnabled(not busy)
        self.act_open.setEnabled(not busy)
        can_export = self.controller is not None and self.controller.can_export()
        self.act_export.setEnabled(not busy and can_export)
        if busy:
            self.act_drums.setEnabled(False)
            self.progress.setValue(0)
            self.progress_pct.setText("0%")
            self.progress.show()
            self.progress_pct.show()
        else:
            self._refresh_drum_action()
            self.progress.setValue(100)
            self.progress_pct.setText("100%")
            self.progress.hide()
            self.progress_pct.hide()

    def _on_playback_state(self, playing: bool) -> None:
        self.transport.set_playing(playing)

    def _on_position(self, seconds: float) -> None:
        self.transport.set_position(seconds)
        self.waveform.set_position(seconds, follow=self.settings.follow_playhead)

    def _on_error(self, message: str) -> None:
        QMessageBox.warning(self, "操作未完成", message)

    def _on_long_audio(self, message: str) -> None:
        QMessageBox.information(self, "长音频提示", message)
    def _on_export_started(self) -> None:
        self.progress.setValue(0)
        self.progress_pct.setText("0%")

    def _on_export_finished(self, result) -> None:
        self.progress.setValue(100)
        self.progress_pct.setText("100%")
        if isinstance(result, list):
            names = "\n".join(r.path.name for r in result[:8])
            more = f"\n… 共 {len(result)} 个文件" if len(result) > 8 else ""
            QMessageBox.information(self, "导出完成",
                                    f"已导出 {len(result)} 条轨：\n{names}{more}")
            return
        peak = f"{result.peak_dbfs:.1f} dBFS"
        detail = ""
        if result.applied_scale < 1.0:
            detail = f"\n已按峰值整体衰减 {20 * math.log10(result.applied_scale):.2f} dB"
        QMessageBox.information(
            self, "导出完成",
            f"{result.path.name}\n\n时长 {result.duration_s:.1f} 秒，峰值 {peak}{detail}\n\n"
            f"位置：{result.path.parent}")

    # ---------- 传输控制 ----------
    def _on_play_toggled(self, play: bool) -> None:
        if self.controller is None:
            return
        if play:
            self.controller.play()
        else:
            self.controller.pause()
        if not self.controller.engine.is_playing:
            self.transport.set_playing(False)

    def _on_stop(self) -> None:
        if self.controller is not None:
            self.controller.stop()
        self.transport.set_position(0.0)

    def _toggle_play(self) -> None:
        if self.controller is None:
            return
        self.controller.toggle_play()

    def _nudge(self, delta: float) -> None:
        if self.controller is None:
            return
        self.controller.seek(self.controller.engine.position_s + delta)

    def _on_seek_fraction(self, fraction: float) -> None:
        if self.controller is not None:
            self.controller.seek(max(0.0, min(1.0, fraction)) * self.controller.engine.duration_s)

    def _on_seek_seconds(self, seconds: float) -> None:
        if self.controller is not None:
            self.controller.seek(seconds)

    def _on_master_volume(self, db: float) -> None:
        if self.controller is not None:
            self.controller.set_master_db(db)

    def _on_track_changed(self, key: str, gain_db: float,
                          muted: bool, soloed: bool) -> None:
        if self.controller is None:
            return
        self.controller.set_track_mix(key, gain_db=gain_db, muted=muted, soloed=soloed)

    def _on_track_eq(self, key: str, params) -> None:
        """EQ 参数变化：直接落项目并推给正在播放的混音器（不重建行）。"""
        if self.controller is None:
            return
        self.controller.set_track_eq(key, params)

    def _toggle_mute_current(self) -> None:
        if self.controller is None:
            return
        key = self.track_panel.current_key
        if key is None:
            return
        state = self.track_panel.state(key)
        if state is None:
            return
        _gain, muted, _soloed = state
        self.controller.set_track_mix(key, muted=not muted)

    # ---------- 最近项目 ----------
    def _fill_recent_menu(self) -> None:
        self.recent_menu.clear()
        if self.controller is None:
            return
        recents = self.controller.recent_projects()
        if not recents:
            action = self.recent_menu.addAction("（暂无）")
            action.setEnabled(False)
        for path in recents[:10]:
            action = self.recent_menu.addAction(path.name)
            action.setToolTip(str(path))
            action.triggered.connect(lambda _checked=False, p=path: self._open_recent(p))
        self.recent_menu.addSeparator()
        manage = self.recent_menu.addAction("管理最近项目…")
        manage.setStatusTip("查看占用、从列表移除，或删除项目文件夹（含全部分离音频）")
        manage.triggered.connect(self._on_recent_manager)

    def _on_recent_manager(self) -> None:
        if self.controller is None:
            return
        current = (self.controller.project_store.dir
                   if self.controller.project_store is not None else None)
        dialog = RecentProjectsDialog(
            paths_fn=lambda: [Path(p) for p in self.controller.settings.recent_projects],
            current_dir=current,
            delete_fn=self.controller.delete_project,
            forget_fn=self.controller.forget_recent,
            open_fn=self.controller.open_project,
            parent=self)
        dialog.exec()

    def _open_recent(self, path: Path) -> None:
        if self.controller is not None:
            self.controller.open_project(path)

    # ---------- 生命周期 ----------
    def closeEvent(self, event) -> None:            # noqa: N802
        if self.controller is not None:
            self.controller.shutdown()
        if self._peaks_loader is not None and self._peaks_loader.isRunning():
            self._peaks_loader.requestInterruption()
            self._peaks_loader.wait(2000)
        # 子控件不会自动收到 closeEvent：显式停掉空态动画与波形重建定时器
        self.waveform.shutdown()
        super().closeEvent(event)

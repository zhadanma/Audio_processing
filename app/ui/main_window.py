"""主窗口骨架：菜单栏 / 工具栏 / 轨道树 / 波形区 / 传输条。

M1 阶段先搭骨架与布局（对齐需求 §5.1 的线框图），业务逻辑随后按开发计划
§3 的依赖顺序接入：导入 → 分离 → 播放调音 → 波形 → 导出。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSlider,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.settings import Settings

TRACK_COLUMNS = ("轨道", "M", "S", "音量")
STEM_PREVIEW = ("人声", "鼓", "贝斯", "吉他", "钢琴", "其他")


class TransportBar(QWidget):
    """传输条：播放控制 + 时间显示 + 进度拖动 + 主音量。"""

    playToggled = Signal(bool)
    stopRequested = Signal()
    seekRequested = Signal(float)          # 0..1 归一化位置
    masterVolumeChanged = Signal(float)    # dB

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._playing = False

        self.play_btn = QPushButton("▶")
        self.play_btn.setFixedWidth(40)
        self.play_btn.setToolTip("播放 / 暂停 (Space)")
        self.play_btn.clicked.connect(self._on_play_clicked)

        self.stop_btn = QPushButton("■")
        self.stop_btn.setFixedWidth(40)
        self.stop_btn.setToolTip("停止")
        self.stop_btn.clicked.connect(self.stopRequested.emit)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setMinimumWidth(110)
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setRange(0, 1000)
        self.position.setToolTip("点击或拖动定位")
        self.position.sliderMoved.connect(lambda v: self.seekRequested.emit(v / 1000))

        self.volume_label = QLabel("主音量")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(-600, 120)          # -60.0 dB ~ +12.0 dB（FR-302/305）
        self.volume.setValue(0)
        self.volume.setFixedWidth(140)
        self.volume.valueChanged.connect(lambda v: self.masterVolumeChanged.emit(v / 10))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(self.play_btn)
        layout.addWidget(self.stop_btn)
        layout.addWidget(self.time_label)
        layout.addWidget(self.position, 1)
        layout.addWidget(self.volume_label)
        layout.addWidget(self.volume)

    def _on_play_clicked(self) -> None:
        self._playing = not self._playing
        self.play_btn.setText("⏸" if self._playing else "▶")
        self.playToggled.emit(self._playing)

    def set_time(self, current_s: float, total_s: float) -> None:
        fmt = lambda s: f"{int(s) // 60:02d}:{int(s) % 60:02d}"
        self.time_label.setText(f"{fmt(current_s)} / {fmt(total_s)}")


class MainWindow(QMainWindow):
    """主窗口。M1 骨架：只负责布局与菜单/工具栏接线占位。"""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.setWindowTitle("音频分轨处理")
        self.resize(1280, 800)

        self._build_actions()
        self._build_toolbar()
        self._build_central()
        self._build_menu()
        self.statusBar().showMessage("就绪 —— 拖入音频文件或使用「导入」")

    # ---------- 菜单与动作 ----------
    def _build_actions(self) -> None:
        self.act_import = QAction("导入(&I)…", self)
        self.act_import.setShortcut("Ctrl+O")
        self.act_export = QAction("导出(&E)…", self)
        self.act_export.setShortcut("Ctrl+E")
        self.act_save = QAction("保存项目(&S)", self)
        self.act_save.setShortcut("Ctrl+S")
        self.act_quit = QAction("退出(&Q)", self)
        self.act_quit.setShortcut("Ctrl+Q")
        self.act_quit.triggered.connect(self.close)
        self.act_settings = QAction("设置(&P)…", self)
        self.act_about = QAction("关于(&A)", self)

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        tb.addAction(self.act_import)
        tb.addAction(self.act_save)
        tb.addAction(self.act_export)
        tb.addSeparator()

        tb.addWidget(QLabel(" 设备 "))
        self.device_combo = QComboBox()
        self.device_combo.addItems(["自动", "CUDA", "CPU"])
        self.device_combo.setCurrentIndex(
            {"auto": 0, "cuda": 1, "cpu": 2}.get(self.settings.device, 0))
        tb.addWidget(self.device_combo)
        tb.addSeparator()

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedWidth(220)
        self.progress.setFormat("%p%")
        tb.addWidget(self.progress)

    def _build_central(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.track_tree = QTreeWidget()
        self.track_tree.setHeaderLabels(TRACK_COLUMNS)
        self.track_tree.setColumnWidth(0, 160)
        self.track_tree.setRootIsDecorated(True)
        self.track_tree.setAlternatingRowColors(True)
        self._fill_placeholder_tracks()

        self.waveform_placeholder = QLabel(
            "波形视图区域\n\nM1 将在此绘制多轨波形、播放头与缩放")
        self.waveform_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.waveform_placeholder.setMinimumWidth(600)

        splitter.addWidget(self.track_tree)
        splitter.addWidget(self.waveform_placeholder)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 960])

        self.transport = TransportBar()

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.transport)
        self.setCentralWidget(container)

    def _fill_placeholder_tracks(self) -> None:
        """占位轨道行：仅示意布局，真实数据来自项目加载。"""
        for name in STEM_PREVIEW:
            item = QTreeWidgetItem([name, "", "", ""])
            self.track_tree.addTopLevelItem(item)

    def _build_menu(self) -> None:
        mb = self.menuBar()
        m_file = mb.addMenu("文件(&F)")
        m_file.addAction(self.act_import)
        m_file.addAction(self.act_save)
        m_file.addAction(self.act_export)
        m_file.addSeparator()
        m_file.addAction(self.act_quit)

        m_project = mb.addMenu("项目(&P)")
        m_project.addAction("最近打开（占位）")

        m_settings = mb.addMenu("设置(&S)")
        m_settings.addAction(self.act_settings)

        m_help = mb.addMenu("帮助(&H)")
        m_help.addAction(self.act_about)

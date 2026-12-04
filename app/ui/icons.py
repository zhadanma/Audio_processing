"""内置线性图标：SVG 字符串 → 三态 QIcon（常色 / 悬停 / 禁用）。

设计规范：24 viewBox、1.75px 描边、圆角端点、单色线稿（docs/08 §4.2）。
不依赖 qtawesome / 资源编译；QtSvg 由 PySide6 essentials 自带。
用法：`icons.icon("import")` 返回可直接 setIcon 的 QIcon。
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app.ui import theme

_BASE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{c}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

# 线稿主体；{c} 为描边色。填充型图标（播放/停止）用 fill="{c}" stroke="none"。
_ICONS: dict[str, str] = {
    # 导入（文件夹 + 加号）
    "import": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5'
              'a2 2 0 0 1-2-2z"/><path d="M12 10.5v5M9.5 13h5"/>',
    # 打开项目（文件夹）
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5'
              'a2 2 0 0 1-2-2z"/>',
    # 分离（叠层 → 拆分）
    "layers": '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    # 鼓组细分（2x2 网格）
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.5"/>'
            '<rect x="13" y="4" width="7" height="7" rx="1.5"/>'
            '<rect x="4" y="13" width="7" height="7" rx="1.5"/>'
            '<rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    # 取消任务（圆 + 叉）
    "cancel": '<circle cx="12" cy="12" r="8.5"/><path d="m9.5 9.5 5 5m0-5-5 5"/>',
    # 保存（软盘）
    "save": '<path d="M5 4h11l3 3v12a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/>'
            '<path d="M8 4v5h7V4"/><path d="M8 20v-6h8v6"/>',
    # 导出（托盘 + 上箭头）
    "export": '<path d="M12 15V4m0 0 3.5 3.5M12 4 8.5 7.5"/>'
              '<path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    # 播放 / 暂停 / 停止（传输条）
    "play": '<path d="M8 5.5v13l11-6.5z" fill="{c}" stroke="none"/>',
    "pause": '<path d="M9 5.5v13M15 5.5v13" stroke-width="2.4"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="2" fill="{c}" stroke="none"/>',
    # A/B 循环
    "loop": '<path d="m17 3 3 3-3 3"/><path d="M20 6H8a4 4 0 0 0-4 4v1"/>'
            '<path d="m7 21-3-3 3-3"/><path d="M4 18h12a4 4 0 0 0 4-4v-1"/>',
    # 主音量（喇叭）
    "volume": '<path d="M4 9.5v5h3.5L13 19V5L7.5 9.5z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/>',
    # 设置（调节滑杆）
    "settings": '<path d="M4 7h8M18 7h2M4 17h4M12 17h8"/>'
                '<circle cx="15" cy="7" r="2.2"/><circle cx="8" cy="17" r="2.2"/>',
    # 运行自检（盾 + 勾）
    "shield": '<path d="M12 3l7 3v6c0 4.4-3 7.4-7 9-4-1.6-7-4.6-7-9V6z"/>'
              '<path d="m9 12 2 2 4-4.5"/>',
    # 模型状态（芯片）
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/>'
           '<path d="M9 2.5v3M15 2.5v3M9 18.5v3M15 18.5v3M2.5 9h3M2.5 15h3M18.5 9h3M18.5 15h3"/>'
           '<rect x="9.5" y="9.5" width="5" height="5" rx="1"/>',
    # 磁盘占用（数据库）
    "database": '<ellipse cx="12" cy="5.5" rx="7" ry="2.5"/>'
                '<path d="M5 5.5V18.5c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5V5.5"/>'
                '<path d="M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>',
    # 关于（圆 i）
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/>'
            '<path d="M12 7.6v.2" stroke-width="2.6"/>',
    # 退出（门 + 箭头）
    "quit": '<path d="M9.5 4H6.5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3"/>'
            '<path d="m15.5 8 4 4-4 4M19.5 12H10"/>',
    # 视图适应窗口（四角）
    "fit": '<path d="M4 9V6a2 2 0 0 1 2-2h3M20 9V6a2 2 0 0 0-2-2h-3M4 15v3a2 2 0 0 0 2 2h3M20 15v3a2 2 0 0 1-2 2h-3"/>',
    # 音符（空状态大图标）
    "note": '<path d="M9 17.5V6.2l10-2.2v11"/>'
            '<circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15" r="2.5"/>',
    # 波形（波形区空状态大图标）
    "wave": '<path d="M2.5 12h2.5l2-5.5 3.5 11 3.5-13 3 9.5 1.5-2h3.5"/>',
    # 增益折叠箭头
    "chevron": '<path d="m9 5.5 6.5 6.5L9 18.5"/>',
}


def _render(svg: str, size: int, dpr: float) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QImage(int(size * dpr), int(size * dpr),
                   QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def icon(name: str, size: int = 16, color: str | None = None,
         disabled: str | None = None) -> QIcon:
    """按名字取图标；带 Normal/Active(悬停)/Disabled 三态与 1x/2x 分辨率。

    `color` 可覆盖常色（如白底主按钮上的深色图标）；`disabled` 单独指定
    禁用态颜色（深色图标配深色底会看不见，需要显式给一个中间色）。
    """
    body = _ICONS.get(name)
    if body is None:                       # 未知名字：退化为纯占位，不让界面崩
        body = '<circle cx="12" cy="12" r="8"/>'
    base = color or theme.ICON
    hover = color or theme.ICON_HOVER
    disabled_color = disabled or color or theme.ICON_DISABLED

    def svg(c: str) -> str:
        return _BASE.replace("{body}", body).replace("{c}", c)

    ic = QIcon()
    for dpr in (1.0, 2.0):
        ic.addPixmap(_render(svg(base), size, dpr), QIcon.Mode.Normal)
        ic.addPixmap(_render(svg(hover), size, dpr), QIcon.Mode.Active)
        ic.addPixmap(_render(svg(disabled_color), size, dpr), QIcon.Mode.Disabled)
    return ic

"""生成应用图标资源（app/ui/assets/app.ico / app.png / app_mark.svg）。

SVG 母版来自 `app/ui/brand.py`（启动窗用同一套几何画标记），这里只负责
按尺寸渲染、打包成多尺寸 ICO。16/24 px 会自动换成简化版（去细电平、加粗笔画）。

用法：``.\\runtime\\python\\python.exe scripts\\make_icon.py``
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui import brand  # noqa: E402


def render_image(size: int) -> QImage:
    renderer = QSvgRenderer(QByteArray(brand.svg_for(size).encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def write_ico(path: Path, entries: list[tuple[int, bytes]]) -> None:
    """写多尺寸 ICO：每个尺寸都是独立渲染的 PNG（Windows Vista+ 支持）。"""
    count = len(entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    directory = bytearray()
    payload = bytearray()
    for size, blob in entries:
        dimension = 0 if size >= 256 else size
        directory += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32,
                                 len(blob), offset)
        offset += len(blob)
        payload += blob
    path.write_bytes(header + bytes(directory) + bytes(payload))


def main() -> int:
    app = QApplication(sys.argv)          # QPainter 画 SVG 需要 GUI application
    brand.ASSET_DIR.mkdir(parents=True, exist_ok=True)

    entries = [(size, png_bytes(render_image(size))) for size in brand.ICO_SIZES]
    write_ico(brand.ICON_PATH, entries)
    render_image(512).save(str(brand.PNG_PATH), "PNG")
    brand.MARK_PATH.write_text(brand.svg_master(), encoding="utf-8")

    print("sizes:", ", ".join(f"{size}px/{len(blob)}B" for size, blob in entries))
    for path in (brand.ICON_PATH, brand.PNG_PATH, brand.MARK_PATH):
        print(f"  {path.relative_to(ROOT)}  {path.stat().st_size} bytes")
    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

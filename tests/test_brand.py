"""品牌资源：应用名、图标文件、标记渲染。"""
from __future__ import annotations

from app import APP_NAME
from app.ui import brand


def test_app_name_is_remee():
    assert APP_NAME == "Remee Music"


def test_icon_assets_exist():
    assert brand.ICON_PATH.exists(), "缺少 app.ico（跑 scripts/make_icon.py 生成）"
    assert brand.PNG_PATH.exists()
    assert brand.MARK_PATH.exists()


def test_app_icon_has_multiple_sizes(qapp):
    icon = brand.app_icon()
    assert not icon.isNull()
    sizes = {(size.width(), size.height()) for size in icon.availableSizes()}
    for needed in ((16, 16), (24, 24), (32, 32), (48, 48), (256, 256)):
        assert needed in sizes, f"图标缺少 {needed[0]}px 尺寸"
    assert not icon.pixmap(32, 32).isNull()


def test_mark_pixmap_renders(qapp):
    for size in (16, 32, 128):
        pixmap = brand.mark_pixmap(size)
        assert not pixmap.isNull()
        assert pixmap.size().width() == size


def test_small_sizes_use_simplified_svg():
    """16px 去掉细电平（会糊成一片），32px 保留三条。"""
    assert "#6E6BFF" not in brand.svg_for(16)
    assert brand.svg_for(32).count("#6E6BFF") == 1


def test_bars_stay_inside_the_mark():
    for _x, y, _w, height in brand.BAR_RECTS:
        assert 124 < y < 300 and y + height <= 300

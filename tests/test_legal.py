"""许可与法律声明：仓库里有文件、关于页有页签、关键措辞不丢失。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = (
    "LICENSE",
    "THIRD-PARTY-NOTICES.md",
    "README.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "licenses/README.md",
    "licenses/LGPL-3.0-or-later.txt",
    "licenses/LGPL-2.1-or-later.txt",
    "licenses/MIT.txt",
    "licenses/BSD-3-Clause.txt",
    "licenses/OFL-1.1.txt",
)


def test_license_files_exist():
    missing = [name for name in REQUIRED_FILES if not (ROOT / name).exists()]
    assert not missing, f"缺少许可/文档文件：{missing}"


def test_license_is_noncommercial_and_keeps_notice():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "PolyForm Noncommercial License 1.0.0" in text
    assert "Required Notice:" in text
    # 逐字文本的关键条款不能缺
    for phrase in ("Noncommercial Purposes", "No Liability", "Distribution License"):
        assert phrase in text


def test_license_covers_user_content_and_commercial_use():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "版权归你" in text                  # 用户内容归用户
    assert "商业" in text and "书面授权" in text  # 商用需授权
    assert "不构成法律意见" in text


def test_notices_cover_key_components():
    text = (ROOT / "THIRD-PARTY-NOTICES.md").read_text(encoding="utf-8")
    for name in ("PySide6", "FFmpeg", "libsndfile", "PortAudio", "soxr", "Inter"):
        assert name in text, f"第三方清单缺少 {name}"
    assert "LGPL-3.0-or-later" in text
    assert "unknown" in text                    # 模型许可未澄清要写明


def test_readme_has_usage_and_requirements():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for section in ("快速开始", "使用流程", "配置说明", "常见问题", "系统与硬件要求",
                    "贡献指南", "变更日志", "许可与法律声明"):
        assert section in text, f"README 缺少「{section}」"


def test_about_dialog_has_legal_tab(tmp_path, qapp):
    from PySide6.QtWidgets import QTabWidget

    from app.separation.models import build_registry
    from app.ui.about_dialog import AboutDialog

    dialog = AboutDialog(build_registry(ROOT, ROOT / "models"),
                         tmp_path / "logs", tmp_path / "data")
    tabs = dialog.findChild(QTabWidget)
    titles = [tabs.tabText(i) for i in range(tabs.count())]
    assert "许可与法律" in titles
    page = tabs.widget(titles.index("许可与法律"))
    assert "版权归你" in page.toPlainText()
    assert "Noncommercial" in page.toPlainText()
    dialog.close()

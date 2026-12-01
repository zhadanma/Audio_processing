"""导出对话框：模式切换、路径语义、选中轨列表。"""
from __future__ import annotations

import pytest

from app.ui.export_dialog import ExportDialog

TRACKS = [("bs_roformer_sw6:vocals", "人声"),
          ("bs_roformer_sw6:bass", "贝斯")]



def make_dialog(tmp_path, **kwargs) -> ExportDialog:
    return ExportDialog(tmp_path / "exports" / "Song_mix.wav", has_ffmpeg=False,
                        tracks=TRACKS, **kwargs)


def test_mix_mode_is_default_and_keeps_file_path(tmp_path, qapp):
    dialog = make_dialog(tmp_path)
    assert dialog.mode == "mix"
    assert dialog.fmt == "wav24"                     # 默认 24-bit
    assert dialog.out_path.suffix == ".wav"
    dialog.format_combo.setCurrentIndex(2)          # FLAC
    assert dialog.fmt == "flac"
    assert dialog.out_path.suffix == ".flac"


def test_stems_mode_switches_to_directory_and_preselection(tmp_path, qapp):
    dialog = make_dialog(tmp_path, preselected=["bs_roformer_sw6:bass"])
    dialog.mode_combo.setCurrentIndex(1)
    assert dialog.mode == "stems"
    assert dialog.out_path == tmp_path / "exports"
    assert dialog.stem_keys == ["bs_roformer_sw6:bass"]
    assert dialog.apply_gain is True
    dialog.apply_gain_check.setChecked(False)
    assert dialog.apply_gain is False


def test_stems_mode_selects_all_by_default(tmp_path, qapp):
    dialog = make_dialog(tmp_path)
    dialog.mode_combo.setCurrentIndex(1)
    assert dialog.stem_keys == [key for key, _label in TRACKS]


def test_mp3_hidden_without_ffmpeg(tmp_path, qapp):
    dialog = make_dialog(tmp_path)
    formats = [dialog.format_combo.itemData(i)
               for i in range(dialog.format_combo.count())]
    assert "mp3" not in formats
    dialog2 = ExportDialog(tmp_path / "a.wav", has_ffmpeg=True, tracks=TRACKS)
    formats2 = [dialog2.format_combo.itemData(i)
                for i in range(dialog2.format_combo.count())]
    assert "mp3" in formats2


def test_dialog_without_tracks_has_no_mode_switch(tmp_path, qapp):
    dialog = ExportDialog(tmp_path / "a.wav", has_ffmpeg=False, tracks=None)
    assert dialog.mode == "mix"
    assert not dialog.mode_combo.isEnabled()

"""混音参数：静音/独奏/组规则与 peak_scale 还原。"""
from __future__ import annotations

import pytest

from app.core.mix_params import (
    collect_specs,
    db_to_linear,
    leaf_key,
    resolve_mix,
    update_track_mix,
)
from app.project.schema import MixState, Project, SourceInfo, StemNode, TrackMix

NODE = "bs_roformer_sw6"


def make_project(stems: dict[str, StemNode] | None = None) -> Project:
    return Project(
        name="Song",
        source=SourceInfo(path="original/song.mp3", sha256="0" * 64,
                          duration_s=10.0, sample_rate=44100, channels=2),
        stems=stems if stems is not None else {},
    )


def flat_node(keys=("vocals", "drums", "bass"), peak_scale: float = 1.0) -> StemNode:
    return StemNode(model_id=NODE, files={k: f"stems/{k}.flac" for k in keys},
                    peak_scale=peak_scale)


def test_collect_specs_uses_leaf_keys_and_paths(tmp_path):
    project = make_project({NODE: flat_node()})
    specs = collect_specs(project, tmp_path)
    assert [s.key for s in specs] == [leaf_key(NODE, k) for k in ("vocals", "drums", "bass")]
    assert specs[0].path == tmp_path / "stems" / "vocals.flac"
    assert specs[0].ancestors == ()


def test_default_everything_audible_at_unity(tmp_path):
    mix = resolve_mix(make_project({NODE: flat_node()}), tmp_path)
    assert mix.any_solo is False
    assert all(t.audible for t in mix.tracks)
    assert all(t.linear_gain == pytest.approx(1.0) for t in mix.tracks)


def test_peak_scale_is_compensated(tmp_path):
    """落盘时整组乘过 0.5，播放必须乘回 2.0。"""
    mix = resolve_mix(make_project({NODE: flat_node(peak_scale=0.5)}), tmp_path)
    assert all(t.linear_gain == pytest.approx(2.0) for t in mix.tracks)


def test_mute_silences_only_that_track(tmp_path):
    project = make_project({NODE: flat_node()})
    project.mix.tracks[leaf_key(NODE, "drums")] = TrackMix(muted=True)
    mix = resolve_mix(project, tmp_path)
    assert mix.audible_tracks and [t.spec.stem_key for t in mix.audible_tracks] == ["vocals", "bass"]


def test_solo_silences_everything_else(tmp_path):
    project = make_project({NODE: flat_node()})
    project.mix.tracks[leaf_key(NODE, "bass")] = TrackMix(soloed=True)
    mix = resolve_mix(project, tmp_path)
    assert mix.any_solo is True
    assert [t.spec.stem_key for t in mix.audible_tracks] == ["bass"]


def test_mute_wins_over_solo(tmp_path):
    project = make_project({NODE: flat_node()})
    key = leaf_key(NODE, "bass")
    project.mix.tracks[key] = TrackMix(soloed=True, muted=True)
    mix = resolve_mix(project, tmp_path)
    assert mix.audible_tracks == ()


def test_multiple_solos_are_allowed(tmp_path):
    project = make_project({NODE: flat_node()})
    project.mix.tracks[leaf_key(NODE, "bass")] = TrackMix(soloed=True)
    project.mix.tracks[leaf_key(NODE, "vocals")] = TrackMix(soloed=True)
    mix = resolve_mix(project, tmp_path)
    assert {t.spec.stem_key for t in mix.audible_tracks} == {"bass", "vocals"}


def test_track_gain_is_applied(tmp_path):
    project = make_project({NODE: flat_node()})
    project.mix.tracks[leaf_key(NODE, "drums")] = TrackMix(gain_db=-6.0)
    mix = resolve_mix(project, tmp_path)
    drums = mix.track(leaf_key(NODE, "drums"))
    assert drums is not None and drums.linear_gain == pytest.approx(db_to_linear(-6.0))


def test_group_gain_mute_and_solo_apply_to_children(tmp_path):
    """一级父轨变组后：子轨替换父轨，父轨增益/静音/独奏向下作用（FR-308）。"""
    drums = StemNode(
        model_id="drumsep", parent=NODE,
        files={"kick": "stems/kick.flac", "snare": "stems/snare.flac"},
    )
    parent = StemNode(model_id=NODE, files={"vocals": "stems/vocals.flac"},
                      children={"bs_roformer_sw6__drumsep": drums})
    project = make_project({NODE: parent})
    project.mix.tracks[NODE] = TrackMix(gain_db=-6.0)

    mix = resolve_mix(project, tmp_path)
    # 父节点有子轨 → 自己的 files 不再参与混音
    assert {t.spec.stem_key for t in mix.tracks} == {"kick", "snare"}
    assert all(t.gain_db == pytest.approx(-6.0) for t in mix.tracks)
    assert all(t.linear_gain == pytest.approx(db_to_linear(-6.0)) for t in mix.tracks)

    project.mix.tracks[NODE] = TrackMix(muted=True)
    assert resolve_mix(project, tmp_path).audible_tracks == ()

    project.mix.tracks[NODE] = TrackMix(soloed=True)
    soloed = resolve_mix(project, tmp_path)
    assert len(soloed.audible_tracks) == 2


def test_master_gain_override(tmp_path):
    project = make_project({NODE: flat_node()})
    project.mix.master_gain_db = -3.0
    assert resolve_mix(project, tmp_path).master_gain_db == pytest.approx(-3.0)
    assert resolve_mix(project, tmp_path, master_gain_db=-12.0).master_gain_db == -12.0


def test_update_track_mix_clamps_and_keeps_other_fields(tmp_path):
    mix = MixState(tracks={leaf_key(NODE, "vocals"): TrackMix(gain_db=-1.0, muted=False)})
    update_track_mix(mix, leaf_key(NODE, "vocals"), gain_db=99.0)
    assert mix.tracks[leaf_key(NODE, "vocals")].gain_db == 12.0
    update_track_mix(mix, leaf_key(NODE, "vocals"), gain_db=-999.0)
    assert mix.tracks[leaf_key(NODE, "vocals")].gain_db == -60.0

    key = leaf_key(NODE, "drums")
    update_track_mix(mix, key, muted=True)
    assert mix.tracks[key].muted is True and mix.tracks[key].gain_db == 0.0
    update_track_mix(mix, key, soloed=True)
    assert mix.tracks[key].muted is True and mix.tracks[key].soloed is True


def test_project_without_stems_resolves_empty(tmp_path):
    mix = resolve_mix(make_project(), tmp_path)
    assert mix.tracks == () and mix.any_solo is False

def test_stem_expansion_replaces_only_that_stem(tmp_path):
    """DrumSep 只替换 drums，其余 5 轨原样参与混音（parent_stem 语义）。"""
    child_key = f"{NODE}__drumsep_htdemucs"
    child = StemNode(model_id="drumsep_htdemucs", parent=NODE, parent_stem="drums",
                     files={"kick": "stems/kick.flac", "snare": "stems/snare.flac"})
    parent = StemNode(model_id=NODE, parent_stem=None,
                      files={k: f"stems/{k}.flac" for k in ("vocals", "drums", "bass")},
                      children={child_key: child})
    specs = collect_specs(make_project({NODE: parent}), tmp_path)
    keys = [s.key for s in specs]

    assert leaf_key(NODE, "drums") not in keys
    assert leaf_key(NODE, "vocals") in keys and leaf_key(NODE, "bass") in keys
    kick = next(s for s in specs if s.key.endswith(":kick"))
    assert kick.ancestors == (leaf_key(NODE, "drums"),)


def test_group_rules_apply_only_to_expanded_stem(tmp_path):
    child_key = f"{NODE}__drumsep_htdemucs"
    child = StemNode(model_id="drumsep_htdemucs", parent=NODE, parent_stem="drums",
                     files={"kick": "stems/kick.flac", "snare": "stems/snare.flac"})
    parent = StemNode(model_id=NODE,
                      files={k: f"stems/{k}.flac" for k in ("vocals", "drums", "bass")},
                      children={child_key: child})
    project = make_project({NODE: parent})
    drums_group = leaf_key(NODE, "drums")
    project.mix.tracks[drums_group] = TrackMix(gain_db=-6.0)

    mix = resolve_mix(project, tmp_path)
    kick = next(t for t in mix.tracks if t.key.endswith(":kick"))
    vocals = mix.track(leaf_key(NODE, "vocals"))
    assert kick.gain_db == pytest.approx(-6.0)      # 组增益作用于子轨
    assert vocals.gain_db == pytest.approx(0.0)     # 兄弟轨不受影响

    project.mix.tracks[drums_group] = TrackMix(muted=True)
    mix = resolve_mix(project, tmp_path)
    assert not any(t.key.endswith((":kick", ":snare")) for t in mix.audible_tracks)
    assert mix.track(leaf_key(NODE, "vocals")).audible

    project.mix.tracks[drums_group] = TrackMix(soloed=True)
    mix = resolve_mix(project, tmp_path)
    assert {t.spec.stem_key for t in mix.audible_tracks} == {"kick", "snare"}

def test_linear_gain_db_matches_linear_gain(tmp_path):
    import math
    mix = resolve_mix(make_project({NODE: flat_node(peak_scale=0.5)}), tmp_path)
    for track in mix.tracks:
        assert track.linear_gain_db == pytest.approx(20 * math.log10(track.linear_gain))

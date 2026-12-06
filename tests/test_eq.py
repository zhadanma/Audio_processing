"""5 段 EQ：滤波器设计、参数平滑、分块一致性，以及数据/控制器/导出链路。"""
from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from app.core.eq import (
    BAND_KINDS,
    DEFAULT_BANDS,
    EqChain,
    EqParams,
    BandParams,
    clamp_freq,
    db_at,
    response_db,
    sanitize,
    with_band,
)
from app.core.mixdown import build_mixer, export_mix, export_stem
from app.core.mixer import Mixer, MixTrack
from app.core.mix_params import leaf_key, resolve_mix, update_track_eq
from app.core.stems import ArrayStem
from app.project.schema import EqState, MixState, Project, SourceInfo, StemNode, TrackMix

NODE = "bs_roformer_sw6"


def boosted(index: int, gain_db: float, q: float | None = None) -> EqParams:
    band = DEFAULT_BANDS[index]
    return with_band(EqParams(), index, freq_hz=band.freq_hz, gain_db=gain_db,
                     q=band.q if q is None else q)


def noise(frames: int = 4096) -> np.ndarray:
    rng = np.random.default_rng(7)
    return (rng.standard_normal((frames, 2)) * 0.1).astype(np.float32)


# ---------------------------------------------------------------- 频响 ----

def test_flat_eq_response_is_unity():
    bands = DEFAULT_BANDS
    db = response_db(bands, [20.0, 100.0, 1000.0, 10000.0, 20000.0])
    assert np.all(np.abs(db) < 1e-9)


def test_peak_band_hits_its_gain_at_center():
    params = boosted(2, 6.0)                       # 1 kHz 峰值 +6 dB
    assert db_at(params.bands, 1000.0) == pytest.approx(6.0, abs=0.05)


def test_peak_band_is_narrower_with_higher_q():
    narrow = boosted(2, 6.0, q=6.0)
    wide = boosted(2, 6.0, q=0.5)
    assert db_at(narrow.bands, 700.0) < db_at(wide.bands, 700.0)


def test_low_shelf_boosts_dc_by_full_gain():
    params = boosted(0, 6.0)                       # 80 Hz 低架 +6 dB
    assert db_at(params.bands, 20.0) == pytest.approx(6.0, abs=0.6)
    assert db_at(params.bands, 12000.0) == pytest.approx(0.0, abs=0.2)


def test_high_shelf_boosts_top_end():
    params = boosted(4, 6.0)                       # 12 kHz 高架 +6 dB
    assert db_at(params.bands, 20000.0) > 4.5
    assert db_at(params.bands, 100.0) == pytest.approx(0.0, abs=0.2)


def test_bands_sum_up():
    params = sanitize(EqParams(bands=tuple(
        BandParams(b.kind, b.freq_hz, 6.0, b.q) for b in DEFAULT_BANDS)))
    single = db_at(boosted(2, 6.0).bands, 1000.0)
    combined = db_at(params.bands, 1000.0)
    assert combined > single                  # 相邻段在 1 kHz 处也有贡献
    assert combined < single + 12.0


# ---------------------------------------------------------------- 分块一致性 ----

def test_flat_chain_returns_input_untouched():
    chain = EqChain(EqParams(), 44100)
    data = noise(1024)
    out = chain.process(data)
    assert np.array_equal(out, data)


def test_bypassed_chain_returns_input_untouched():
    chain = EqChain(EqParams(enabled=False, bands=boosted(2, 9.0).bands), 44100)
    out = chain.process(noise())
    assert out.shape[1] == 2 and np.isfinite(out).all()
    data = noise(512)
    assert np.array_equal(chain.process(data), data)


def test_chunked_processing_matches_whole_block():
    params = boosted(1, 5.0)
    data = noise(4096)
    whole = EqChain(params, 44100).process(data)
    chunked_chain = EqChain(params, 44100)
    chunks = np.concatenate([chunked_chain.process(data[i:i + 1024])
                             for i in range(0, 4096, 1024)], axis=0)
    assert np.abs(whole.astype(np.float64) - chunks.astype(np.float64)).max() < 1e-6


def test_reset_makes_state_match_a_fresh_chain():
    params = boosted(3, 4.0)
    data = noise(2048)
    chain = EqChain(params, 44100)
    chain.process(data)
    chain.reset()
    after_reset = chain.process(data[:1024])
    fresh = EqChain(params, 44100).process(data[:1024])
    assert np.abs(after_reset - fresh).max() < 1e-6


def test_param_change_is_smoothed_not_instant():
    """换参数后第一块应只走到一半左右，几块后到位（避免爆音）。"""
    chain = EqChain(EqParams(), 44100)             # 全平直
    data = np.full((1024, 2), 0.1, dtype=np.float32)
    chain.set_params(boosted(0, 12.0))             # 低架 +12 dB ≈ 4 倍
    first = chain.process(data)
    assert float(first[-1, 0]) > 0.1               # 已经开始抬
    assert float(first[-1, 0]) < 0.32              # 但没有一步到位（0.4 才对）
    for _ in range(4):
        last = chain.process(data)
    assert float(last[-1, 0]) == pytest.approx(0.4, rel=0.02)


def test_disabled_chain_keeps_params_aligned_on_reenable():
    params = EqParams(enabled=True, bands=boosted(0, 12.0).bands)
    chain = EqChain(EqParams(enabled=False), 44100)
    data = np.full((1024, 2), 0.1, dtype=np.float32)
    chain.set_params(EqParams(enabled=False, bands=params.bands))
    chain.process(data)                            # 旁通一块：参数对齐到目标
    chain.set_params(params)
    out = chain.process(data)
    fresh = EqChain(params, 44100).process(data)
    assert np.abs(out.astype(np.float64) - fresh).max() < 1e-6


# ---------------------------------------------------------------- 混音器 ----

def dc_mixer(params: EqParams, value: float = 0.1) -> Mixer:
    source = ArrayStem(np.full((44100, 2), value, dtype=np.float32))
    return Mixer([MixTrack(source=source, key="a", eq=params)], 44100, 44100)


def test_mixer_applies_eq_to_a_track():
    mixer = dc_mixer(boosted(0, 6.0))              # 低架 +6 dB，DC 增益正好 2 倍
    for _ in range(4):
        out = mixer.render(1024)
    assert float(out[-1, 0]) == pytest.approx(0.2, rel=0.02)


def test_mixer_without_eq_is_untouched():
    mixer = dc_mixer(EqParams())                   # 平直：应当逐样本等于输入
    out = mixer.render(512)
    assert np.allclose(out, 0.1, atol=1e-6)


def test_mixer_eq_can_be_changed_live():
    mixer = dc_mixer(EqParams())
    mixer.render(1024)
    mixer.set_track_eq(0, boosted(0, 12.0))
    for _ in range(6):
        out = mixer.render(1024)
    assert float(out[-1, 0]) == pytest.approx(0.4, rel=0.02)


def test_mixer_eq_state_is_reset_after_seek():
    """跳到新位置后，输出应等于"一条新链从该位置开始"，不带旧状态。"""
    params = boosted(0, 12.0)
    data = np.full((8000, 2), 0.1, dtype=np.float32)
    mixer = Mixer([MixTrack(ArrayStem(data, 44100), key="a", eq=params)], 8000, 44100)
    mixer.render(1024)
    mixer.seek(4000)
    out = mixer.render(512)
    fresh = Mixer([MixTrack(ArrayStem(data, 44100), key="a", eq=params)], 8000, 44100)
    fresh.seek(4000)
    assert np.abs(out - fresh.render(512)).max() < 1e-6


def test_mixer_eq_is_skipped_for_muted_track():
    params = boosted(0, 12.0)
    source = ArrayStem(np.full((44100, 2), 0.1, dtype=np.float32))
    mixer = Mixer([MixTrack(source=source, key="a", eq=params, audible=False)], 44100, 44100)
    assert np.allclose(mixer.render(1024), 0.0)


def test_six_tracks_with_eq_stay_fast():
    """6 轨 × 5 段 × 1024 帧；预算 5 ms/块（播放块 23 ms，余量足够）。"""
    import time

    frames = 44100 * 10
    tracks = [MixTrack(ArrayStem(np.zeros((frames, 2), dtype=np.float32)),
                       key=str(i), eq=boosted(i % 5, 3.0)) for i in range(6)]
    mixer = Mixer(tracks, frames, 44100)
    for _ in range(5):
        mixer.render(1024)                          # 预热
    start = time.perf_counter()
    for _ in range(20):
        mixer.render(1024)
    ms = (time.perf_counter() - start) / 20 * 1000
    assert ms < 5.0, f"6 轨 EQ 每块耗时 {ms:.2f} ms"


# ---------------------------------------------------------------- 参数处理 ----

def test_sanitize_fills_bands_and_overrides_kinds():
    params = sanitize(EqParams(bands=(BandParams("peak", 100.0, 3.0, 1.0),)))
    assert len(params.bands) == 5
    assert tuple(b.kind for b in params.bands) == BAND_KINDS


def test_sanitize_clamps_ranges():
    params = sanitize(EqParams(bands=tuple(
        BandParams("peak", 99999.0, 99.0, 99.0) for _ in range(5))))
    assert all(b.gain_db == 15.0 for b in params.bands)
    # 全部超出上限 → 每段都夹到自己窗口的右端
    assert [b.freq_hz for b in params.bands] == [500.0, 2000.0, 8000.0, 16000.0, 20000.0]
    assert params.bands[0].q == 1.5                # 架式段夹到斜率范围
    assert params.bands[2].q == 8.0                # 峰值段夹到 Q 范围

    low = sanitize(EqParams(bands=tuple(
        BandParams("peak", 1.0, -99.0, 0.0) for _ in range(5))))
    assert all(b.gain_db == -15.0 for b in low.bands)
    assert [b.freq_hz for b in low.bands] == [20.0, 20.0, 80.0, 300.0, 2000.0]


def test_clamp_freq_respects_each_band_window():
    assert clamp_freq(0, 5000.0) == 500.0          # 低架最多到 500 Hz
    assert clamp_freq(4, 50.0) == 2000.0           # 高架最低 2 kHz


def test_with_band_only_touches_one_band():
    params = with_band(EqParams(), 3, gain_db=-6.0)
    assert params.bands[3].gain_db == -6.0
    assert [b.gain_db for i, b in enumerate(params.bands) if i != 3] == [0.0] * 4


def test_is_flat_and_active_flags():
    assert EqParams().is_flat and not EqParams().active
    assert boosted(2, 3.0).active
    assert not EqParams(enabled=False, bands=boosted(2, 3.0).bands).active


# ---------------------------------------------------------------- 数据 ----

def test_default_track_mix_has_flat_eq():
    assert TrackMix().eq.enabled is True
    assert TrackMix().eq.to_params().is_flat


def test_eq_state_roundtrips_through_json():
    project = Project(name="Song", source=SourceInfo(
        path="original/song.mp3", sha256="0" * 64,
        duration_s=10.0, sample_rate=44100, channels=2))
    project.mix.tracks["x"] = TrackMix(gain_db=-3.0)
    update_track_eq(project.mix, "x", with_band(boosted(2, 6.0), 0, gain_db=-2.5))

    restored = Project.model_validate_json(project.model_dump_json())
    state = restored.mix.tracks["x"]
    params = state.eq.to_params()
    assert state.gain_db == pytest.approx(-3.0)    # 改 EQ 不动增益
    assert params.bands[0].gain_db == pytest.approx(-2.5)
    assert params.bands[2].gain_db == pytest.approx(6.0)
    assert params.bands[0].freq_hz == pytest.approx(DEFAULT_BANDS[0].freq_hz)


def test_old_project_without_eq_loads_flat():
    project = Project(name="Song", source=SourceInfo(
        path="original/song.mp3", sha256="0" * 64,
        duration_s=10.0, sample_rate=44100, channels=2))
    payload = project.model_dump()
    del payload["mix"]["tracks"]
    payload["mix"]["tracks"] = {"vocals": {"gain_db": -1.0, "muted": False,
                                          "soloed": False}}
    restored = Project.model_validate(payload)
    assert restored.mix.tracks["vocals"].eq.to_params().is_flat
    assert restored.version == 2


def test_eq_state_from_params_keeps_five_bands():
    state = EqState.from_params(boosted(4, -9.0))
    assert len(state.bands) == 5
    assert [b.type for b in state.bands] == list(BAND_KINDS)
    assert state.bands[4].gain_db == pytest.approx(-9.0)


def test_resolve_mix_carries_eq(tmp_path):
    project = Project(name="Song", source=SourceInfo(
        path="original/song.mp3", sha256="0" * 64,
        duration_s=10.0, sample_rate=44100, channels=2),
        stems={NODE: StemNode(model_id=NODE, files={"vocals": "stems/vocals.flac"})})
    key = leaf_key(NODE, "vocals")
    update_track_eq(project.mix, key, boosted(2, 6.0))
    mix = resolve_mix(project, tmp_path)
    assert mix.track(key).eq.bands[2].gain_db == pytest.approx(6.0)


def test_update_track_eq_clamps_and_keeps_mute(tmp_path):
    mix = MixState(tracks={"k": TrackMix(muted=True)})
    update_track_eq(mix, "k", sanitize(EqParams(bands=tuple(
        BandParams("peak", 1000.0, 99.0, 1.0) for _ in range(5)))))
    assert mix.tracks["k"].muted is True
    assert mix.tracks["k"].eq.to_params().bands[2].gain_db == 15.0


# ---------------------------------------------------------------- 导出 ----

SR = 8000


def _resolved(tmp_path, params: EqParams | None = None, *,
              with_second: bool = False, data: np.ndarray | None = None):
    from app.core.mix_params import ResolvedMix, ResolvedTrack, TrackSpec

    if data is None:
        rng = np.random.default_rng(3)
        data = (rng.standard_normal((SR, 2)) * 0.1).astype(np.float32)
    specs = []
    for name, values in (("vocals", data), ("drums", data * 0.5)):
        if name == "drums" and not with_second:
            continue
        path = tmp_path / f"{name}.wav"
        sf.write(str(path), values, SR, subtype="FLOAT")
        specs.append(TrackSpec(key=f"a:{name}", node_key="a", stem_key=name,
                               label=name, path=path))
    tracks = tuple(
        ResolvedTrack(spec=spec, gain_db=0.0, muted=False, soloed=False,
                      audible=True, eq=params if params is not None else EqParams())
        for spec in specs)
    return ResolvedMix(tracks=tracks, any_solo=False, master_gain_db=0.0,
                       duration_s=1.0, sample_rate=SR)


def test_export_stem_applies_eq_only_when_requested(tmp_path):
    # 用直流信号：低架 +12 dB 的直流增益正好 4 倍，方便断言
    mix = _resolved(tmp_path, boosted(0, 12.0),
                    data=np.full((SR, 2), 0.05, np.float32))
    with_eq = export_stem(mix, "a:vocals", tmp_path / "with_eq.wav", "wav24",
                          apply_gain=True, normalize_peak=False)
    plain = export_stem(mix, "a:vocals", tmp_path / "plain.wav", "wav24",
                        apply_gain=False, normalize_peak=False)

    raw, _ = sf.read(str(plain.path), dtype="float32", always_2d=True)
    processed, _ = sf.read(str(with_eq.path), dtype="float32", always_2d=True)
    assert float(raw[-1, 0]) == pytest.approx(0.05, abs=1e-4)
    assert float(processed[-1, 0]) == pytest.approx(0.2, rel=0.02)


def test_export_mix_matches_offline_render_with_eq(tmp_path):
    mix = _resolved(tmp_path, boosted(2, 6.0), with_second=True)
    result = export_mix(mix, tmp_path / "mix.wav", "wav24", normalize_peak=False)
    rendered = build_mixer(mix).read_all()
    written, _ = sf.read(str(result.path), dtype="float32", always_2d=True)
    assert written.shape == rendered.shape
    assert np.abs(written - rendered).max() < 1e-4     # 24-bit 量化误差量级

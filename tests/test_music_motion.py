"""Exact authored beat gestures and real native recording paths in the compositor."""

import json
from hashlib import sha256

import pytest
from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording

from framerudiments import Compositor, Project
from framerudiments.motion import Motion
from framerudiments.timeline import BeatClock
import test_sprite_groups as shared


fixture = shared.fixture
DIGEST = "4"*64


def record(root):
    path = root / "music-recording.json"
    # Native recording fixture: onset at pip 64; first band stays at one of
    # two clearly distinct levels from the second band.
    rows = tuple(((-.5 if i < 32 else .5), .75, (1. if 64 <= i < 68 else -1.))
                 for i in range(512))
    meta = [
        dict(name="low", frequency_low_hz=40, frequency_high_hz=90, source_sha256=DIGEST),
        dict(name="mid", frequency_low_hz=90, frequency_high_hz=170, source_sha256=DIGEST),
        dict(name="peak", source_sha256=DIGEST),
    ]
    write_recording(path, Recording("music_test", ("low","mid","peak"), rows,
                    RecordingClock(120, "synthetic clock", "confirmed", 0, "supplied", 0),
                    json.dumps({"axes":meta}, ensure_ascii=True)))
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def test_beat_envelope_swing_accents_and_source_phase(tmp_path):
    grid = BeatClock(beats=[.1,.7,1.,1.8])
    cfg = dict(kind="beat-envelope", subdivision_beats=.5, accents=[1,.4], swing=.25,
               attack=0, hold=.06, release=.12)
    m = Motion(cfg, tmp_path, grid)
    assert m.value_dimensions == ("pulse","phase","accent")
    assert m.values(.1)[0] == 1
    assert m.values(.4)[0] == pytest.approx(-1)  # nominal eighth, before swing
    assert m.values(.475)[0] == pytest.approx(-.2)  # swung eighth
    assert m.values(.7)[0] == pytest.approx(1)  # next anchor follows measured tempo
    continuous = m.values(.1, continuous_beat=.55)
    source = Motion(dict(cfg, repeat_clock="source"), tmp_path, grid)
    assert continuous != source.values(.1, continuous_beat=.55)
    assert m.values(.1, continuous_beat=-.375)[0] == pytest.approx(-.2)


def test_analysis_uses_weighted_band_edges_and_source_pins(tmp_path):
    r = record(tmp_path)
    clock = BeatClock(bpm=77)  # unrelated to the recording's own sample grid
    cfg = dict(kind="analysis", file=r, frequency_hz=[75,105], source_sha256=DIGEST)
    m = Motion(cfg, tmp_path, clock)
    assert m.value_dimensions == ("value","level","rise")
    assert m.evidence["signal"]["axes"] == ["low","mid"]
    assert m.values(0)[0] == pytest.approx(.125)
    assert m.values(.25)[0] == pytest.approx(.625)
    assert m.values(.25, continuous_beat=200) == m.values(.25)
    with pytest.raises(ValueError, match="source_sha256"):
        Motion(dict(cfg, source_sha256="9"*64), tmp_path, clock)
    with pytest.raises(ValueError, match="no covered"):
        Motion(dict(cfg, frequency_hz=[3000,4000]), tmp_path, clock)
    with pytest.raises(ValueError, match="axes or"):
        Motion(dict(cfg, axes=["low"]), tmp_path, clock)
    with pytest.raises(ValueError, match="outside"):
        m.values(6)
    off = Motion(dict(cfg, outside="quiet"), tmp_path, clock)
    assert off.values(6)[0] == -1


def test_analysis_rises_and_holds_without_future_sampling(tmp_path):
    clock = BeatClock(bpm=100)
    cfg = dict(kind="analysis", file=record(tmp_path), axes=["peak"], response="pulse",
               threshold=.05, gain=2, rise_seconds=.04, hold_seconds=.06, release_seconds=.13)
    m = Motion(cfg, tmp_path, clock)
    assert m.values(.4999)[0] == -1
    assert m.values(.5)[0] == 1
    assert m.values(.61)[0] > -1
    assert m.values(.79)[0] == -1
    rise = Motion(dict(cfg,response="rise"), tmp_path, clock)
    assert rise.values(.61)[0] == -1
    assert m.values(.61) == m.values(.61, continuous_beat=-1)
    delayed = Motion(dict(cfg, source_offset_seconds=.125), tmp_path, clock)
    assert delayed.values(.5)[0] == -1
    assert delayed.values(.625)[0] == pytest.approx(m.values(.5)[0])


def test_all_music_drivers_modulate_on_same_scene_and_replay_cold(fixture):
    payload, layer, hunter, root = fixture
    asset = record(root)
    beat = dict(kind="beat-envelope", accents=[1,.3], release=.35)
    bass = dict(kind="analysis", file=asset, frequency_hz=[40,125], reducer="rms", source_sha256=DIGEST)
    onsets = dict(kind="analysis", file=asset, axes=["peak"], response="pulse", threshold=.01,
                  gain=4, outside="quiet", hold_seconds=.1)
    rows = [dict(motion=beat, axis="pulse", target="style.speed", range=[.13,.65]),
            dict(motion=bass, axis="value", target="style.field_strength", range=[.1,3]),
            dict(motion=dict(kind="named",pattern="circle",rate=.5), axis="x",
                 target="style.flow_x", range=[-.5,.5])]
    layer = dict(layer, mode="braided-stream", modulations=rows, predator=dict(
        asset=hunter, spawn_mode="signal", trigger_threshold=.6,
        modulations=[dict(motion=onsets, axis="value", target="predator.trigger_level", range=[0,1])]))
    comps = [Compositor(Project(dict(payload,layers=[layer]),root)) for _ in range(2)]
    try:
        a,b = comps
        for frame in range(26):
            expected = a.frame(frame)[0]
        observed = b.frame(25)[0]
        assert expected.tobytes() == observed.tobytes()
        notes = b.frame_reports()["group"]
        assert set(notes["modulations"]) == {"style.speed","style.field_strength","style.flow_x",
                                            "predator.trigger_level"}
        assert b.frame_reports()["group"]["predators"], "the real recording path must spawn on the rise"
    finally:
        for comp in comps:
            comp.close()


def test_project_checks_source_bound_saved_beat_grid(fixture):
    payload, _, _, root = fixture
    path = root / "pinned-grid.json"
    path.write_text(json.dumps({"beats":[0,.48,1.03], "source_sha256":DIGEST}), encoding="utf8")
    clock = dict(authority="test",status="estimated",beat_grid=dict(
        path=path.name,sha256=sha256(path.read_bytes()).hexdigest()))
    with pytest.raises(ValueError,match="different audio source"):
        Project(dict(payload,clock=clock),root)

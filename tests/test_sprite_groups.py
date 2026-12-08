"""Exercise native planning, rendering, beat timing, and group motion."""
from hashlib import sha256
import math
import wave

from PIL import Image, ImageDraw
import pytest

from framerudiments import Compositor, Project
from framerudiments.sprite_groups import Body, Predator, State, _facing


@pytest.fixture
def fixture(tmp_path):
    def pin(name, colour):
        sprite = Image.new("RGBA", (16, 10))
        ImageDraw.Draw(sprite).polygon([(0, 0), (15, 5), (0, 9), (4, 5)], fill=colour)
        path = tmp_path / name
        sprite.save(path)
        return dict(path=name, sha256=sha256(path.read_bytes()).hexdigest())

    prey = pin("prey.png", "#56f1f0")
    threat = pin("threat.png", "#ff593f")
    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(b"\x00\x00" * 32000)
    payload = dict(schema="framerudiments.project.v1", width=240, height=150, fps=30,
                   purpose="visualiser", fps_reason="Exercise cross-rate sampling", audio=dict(
                       source=dict(path=source.name, sha256=sha256(source.read_bytes()).hexdigest()),
                       sample_rate=8000, start_sample=0, end_sample=32000, fade_seconds=0),
                   clock=dict(bpm=120, authority="synthetic", status="synthetic"),
                   background=dict(colour="#000000"), render_quality=dict(temporal_samples=1))
    cfg = dict(id="group", type="sprite-group", bounds=[10, 10, 230, 140],
               asset=prey, count=14, width=12, seed=17)
    return payload, cfg, threat, tmp_path


def compositor(fixture, layer=None, **options):
    payload, cfg, _, root = fixture
    return Compositor(Project(dict(payload, layers=[dict(cfg, **(layer or {}))], **options), root))


@pytest.mark.parametrize("mode", ["swarm", "flock", "shoal", "school"])
def test_native_layer_render_and_cold_seek(fixture, mode):
    cfg = dict(mode=mode, predator=dict(asset=fixture[2], every_beats=2, lifetime_beats=1.5))
    sequential = compositor(fixture, cfg)
    cold = compositor(fixture, cfg)
    try:
        start = sequential.frame(0)[0]
        for f in range(1, 83):
            expected = sequential.frame(f)[0]
        independently = cold.frame(82)[0]
        cold.frame(6)
        assert independently.tobytes() == expected.tobytes() == cold.frame(82)[0].tobytes()
        assert expected.tobytes() != start.tobytes()
        report = cold.frame_reports()["group"]
        assert report["mode"] == mode
        assert report["predators"] == [{"event": 2, "birth_beat": 4}]
        assert cold.evidence()["sprite_groups"]["group"]["step_hz"] == 60
        assert len(cold.project.inputs) == 3
        box = report["bounds"]
        assert 10 <= box[0] < box[2] <= 230 and 10 <= box[1] < box[3] <= 140
    finally:
        sequential.close()
        cold.close()


def test_heading_and_profile_differences(fixture):
    assert _facing(Body(0, 0, 1, 0), 0, True) == 0
    assert _facing(Body(0, 0, 0, 1), 0, True) == -90
    assert _facing(Body(0, 0, 0, -1), 90, True) == 0
    assert _facing(Body(0, 0, 0, 1), 90, False) == 0
    comps = [compositor(fixture, dict(mode=mode)) for mode in ("swarm", "flock", "shoal", "school")]
    try:
        def alignment(comp):
            vectors = [(b.vx/math.hypot(b.vx, b.vy), b.vy/math.hypot(b.vx, b.vy))
                       for b in comp.layers[0]._state(0).bodies]
            return math.hypot(*(sum(axis) / len(vectors) for axis in zip(*vectors)))

        assert alignment(comps[3]) > .98 > alignment(comps[2])
        assert len({c.frame(48)[0].tobytes() for c in comps}) == 4
        static = compositor(fixture, dict(mode="school", orient_to_motion=False))
        try:
            assert comps[3].frame(18)[0].tobytes() != static.frame(18)[0].tobytes()
        finally:
            static.close()
    finally:
        for c in comps:
            c.close()


def test_variable_beat_grid_and_repeat_boundary(fixture):
    payload, _, _, root = fixture
    grid = root / "grid.json"
    grid.write_text('{"beats": [0.1, 0.5, 1.0, 1.4]}', encoding="utf-8")
    # Supported saved beat-grid interchange, exact time 1.4 is beat 3.
    clock = dict(status="confirmed", authority="test",
                 beat_grid=dict(path=grid.name, sha256=sha256(grid.read_bytes()).hexdigest()))
    audio = dict(payload["audio"], end_sample=11200, repeats=2)
    cfg = dict(predator=dict(every_beats=1, phase_beat=0, lifetime_beats=.5))
    comp = compositor(fixture, cfg, clock=clock, audio=audio)
    try:
        layer = comp.layers[0]
        assert not layer._state(5).predators
        assert layer._state(6).predators[0].birth == 0
        assert layer._state(60).predators[0].birth == 2
        prior_repeat = layer._state(83).beat
        first_repeat_frame = layer._state(84).beat
        assert prior_repeat < first_repeat_frame < 3.1
        assert layer._state(84).predators[0].birth == 3
        assert not layer._state(102).predators
    finally:
        comp.close()


def test_native_modulation_changes_trajectory_and_predator_beat_accents(fixture):
    cfg = dict(count=1, controls=dict(wander=0, speed=.2, predator_speed=.3),
               predator=dict(every_beats=4, pulse=1, movement="patrol"))
    driven = compositor(fixture, dict(cfg, modulations=[
        dict(target="style.flow_x", motion=dict(kind="named", pattern="circle"),
             axis="x", range=[.8, 1.6])
    ]))
    plain = compositor(fixture, cfg)
    try:
        layer = driven.layers[0]
        driven.frame(12)
        row = driven.frame_reports()["group"]["modulations"]["style.flow_x"]
        assert .8 <= row["consumed_value"] <= 1.6
        assert layer._state(24).bodies != plain.layers[0]._state(24).bodies
        fast = layer._state(1).predators[0].body
        slower = layer._state(25).predators[0].body
        assert math.hypot(fast.vx, fast.vy) == pytest.approx(.6)
        assert math.hypot(fast.vx, fast.vy) > math.hypot(slower.vx, slower.vy) > .3
    finally:
        driven.close()
        plain.close()


def test_predator_avoidance_and_count_cap(fixture):
    cfg = dict(count=1, controls=dict(wander=0, avoidance=5),
               predator=dict(every_beats=.5, lifetime_beats=4, max_active=2))
    comp = compositor(fixture, cfg)
    try:
        layer = comp.layers[0]
        prey = (Body(.65, .65, 0., .25),)
        predator = Predator(0, 0, Body(.55, .65, .3, 0.))
        assert layer._step(State(prey, (predator,), 0), 0).bodies[0].vx > 0
        assert [p.event for p in layer._state(61).predators] == [3, 4]
    finally:
        comp.close()


@pytest.mark.parametrize("invalid", [
    dict(mode="bad"), dict(count=161), dict(width=0), dict(orient_to_motion="yes"),
    dict(separation_radius=1), dict(predator=dict(every_beats=0)),
    dict(controls=dict(speed=-1)), dict(modulations=[dict(target="style.no_such_control")]),
])
def test_configuration_validation(fixture, invalid):
    with pytest.raises(ValueError):
        compositor(fixture, invalid)


def test_fixed_tick_state_agrees_across_output_rates(fixture):
    _, cfg, _, _ = fixture
    a = compositor(fixture, dict(cfg, predator={}), fps=24)
    b = compositor(fixture, dict(cfg, predator={}), fps=60)
    try:
        assert a.layers[0]._state(67) == b.layers[0]._state(67)
        assert a.frame(24)[0].tobytes() == b.frame(60)[0].tobytes()
    finally:
        a.close()
        b.close()



def test_native_shutter_has_the_same_cold_seek_result(fixture):
    a = compositor(fixture, dict(mode="school", predator={}), render_quality=dict(temporal_samples=4))
    b = compositor(fixture, dict(mode="school", predator={}), render_quality=dict(temporal_samples=4))
    try:
        for frame in range(7):
            observed = a.frame(frame)[0]
        assert b.frame(6)[0].tobytes() == observed.tobytes()
        assert b.frame_reports()["group"]["predators"][0]["birth_beat"] == 0
    finally:
        a.close()
        b.close()


def binding(target, motion=None, **options):
    return dict(target=target, motion=motion or dict(kind="named", pattern="circle"),
                axis="x", **options)


def test_individual_and_predator_overrides_drive_pixels_and_state(fixture):
    cfg = dict(count=2, mode="school", controls=dict(speed=.4),
               variants=[fixture[2]],
               modulations=[binding("style.opacity", range=[.3, .9])],
               individuals=[dict(index=1, controls=dict(
                   asset_index=1, blue=0, position_weight=1, position_x=.66, position_y=.62),
                   modulations=[binding("style.width", range=[10, 22])])],
               predator=dict(asset=fixture[2], max_active=2, spawn_count=2, spawn_edge="top",
                   modulations=[binding("predator.opacity", range=[.15, .7])],
                   individuals=[dict(index=1, controls=dict(movement="orbit", spin=90),
                       modulations=[binding("predator.threat", range=[0, 4])])]))
    comp = compositor(fixture, cfg)
    try:
        layer = comp.layers[0]
        spawn = layer._state(0).predators
        assert len(spawn) == 2 and {p.slot for p in spawn} == {0, 1}
        state = layer._state(20)
        assert state.bodies[1].x == pytest.approx(layer.extent[0]*.66)
        assert state.bodies[1].y == pytest.approx(layer.extent[1]*.62)
        assert state.predators[1].body.spin == pytest.approx(30)
        observed = comp.frame(10)[0].tobytes()
        report = comp.frame_reports()["group"]
        assert report["controls"]["speed"] == .4
        assert report["individuals"]["style.1"]["controls"]["asset_index"] == 1
        assert "style.width" in report["individuals"]["style.1"]["modulations"]
        assert "predator.threat" in report["individuals"]["predator.1"]["modulations"]
        comp.frame(100)
        assert observed == comp.frame(10)[0].tobytes()
    finally:
        comp.close()


@pytest.mark.parametrize("mode,events", [
    ("signal", [30, 90]),
    ("beat-gated", [30, 90]),
    ("beat-or-signal", [0, 30, 60, 90]),
])
def test_real_saved_peak_drives_creation_modes(fixture, mode, events):
    from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording

    path = fixture[3] / "peaks.json"
    samples = tuple((1. if 64 <= i < 96 or 192 <= i < 225 else -1.,) for i in range(513))
    write_recording(path, Recording("peaks", ("peak",), samples,
                    RecordingClock(120, "synthetic peak test", "confirmed", 0, "supplied", 0)))
    peak = dict(kind="recording", file=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()))
    comp = compositor(fixture, dict(predator=dict(
        spawn_mode=mode, every_beats=1, lifetime_beats=.3, cooldown_beats=.4,
        modulations=[dict(target="predator.trigger_level", motion=peak, axis="peak", range=[0, 1])])))
    try:
        layer = comp.layers[0]
        hits = []
        for tick in range(111):
            p = layer._state(tick).predators
            if p and p[0].birth == pytest.approx(tick/30):
                hits.append(tick)
        assert hits == events
        assert peak["file"]["sha256"] in {f["sha256"] for f in comp.project.inputs}
    finally:
        comp.close()


def test_windowed_saved_matches_keep_phase_and_do_not_abort_cold_seek(fixture):
    import dancerudiments as dr
    import json

    path = fixture[3] / "matches.json"
    path.write_text(json.dumps(dict(schema="stemlab.dancerudiments.candidates.v1",
        sources=[dict(stem="bass", matches=[
            dict(pattern="circle", phase_beats=.25, start_seconds=.5, end_seconds=1),
            dict(pattern="circle", phase_beats=.5, start_seconds=1.25, end_seconds=1.75),
            dict(pattern="circle", phase_beats=0, start_seconds=.75, end_seconds=1.5),
        ])])), encoding="utf8")
    ref = dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    matches = [binding("style.speed", dict(kind="match", file=ref, source_index=0, match_index=i),
                       range=[.1, .9], smoothing_frames=8) for i in range(3)]
    comp = compositor(fixture, dict(modulations=matches[:2]))
    try:
        layer = comp.layers[0]
        assert not layer._style(29)[1]
        first = layer._style(30)[1]["style.speed"]
        assert first["source_value"] == pytest.approx(dr.sample("circle", 16).x)
        assert not layer._style(70)[1]
        second = layer._style(75)[1]["style.speed"]
        assert second["source_value"] == pytest.approx(dr.sample("circle", 32).x)
        comp.frame(115)  # must replay safely through both windows
        assert not layer._style(214)[1]
    finally:
        comp.close()
    with pytest.raises(ValueError, match="overlap"):
        compositor(fixture, dict(modulations=matches[1:]))


def test_categorical_mode_spawn_reaction_and_modulated_cadence(fixture):
    cfg = dict(modulations=[binding("style.mode", choices=["swarm", "school"])],
               predator=dict(every_beats=2, pulse_clock="birth",
                             modulations=[binding("predator.every_beats", range=[.6, 1.4]),
                                          binding("predator.phase_beat", range=[-.2, .2])]))
    a = compositor(fixture, cfg)
    b = compositor(fixture, cfg)
    try:
        layer = a.layers[0]
        modes = set()
        events = {}
        for tick in range(160):
            state = layer._state(tick)
            modes.add(layer._style(tick)[0]["mode"])
            for pred in state.predators:
                if pred.event in events:
                    assert events[pred.event] == pred.birth
                events[pred.event] = pred.birth
        assert modes == {"swarm", "school"} and len(events) >= 3
        assert state == b.layers[0]._state(159)
        layer._state(20)
        assert state == layer._state(159)
    finally:
        a.close()
        b.close()

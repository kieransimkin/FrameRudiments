"""Cue base, real compositor replay, and exact Standard MIDI clock import."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256

import pytest

from framerudiments import Compositor, Project
from framerudiments.midi_control_import import import_midi_controls
import test_osc_controls_m15 as osc_fixture


source = osc_fixture.source


BINDINGS = [{"message": "cc", "channel": 1, "controller": 16, "node": "gain",
             "property": "opacity", "minimum": 0, "maximum": 1}]


def _pin(path):
    return {"path": str(path), "sha256": sha256(path.read_bytes()).hexdigest()}


def _score(source, *, factor=1):
    cues = source.base / "stage.lrc"
    cues.write_text("[00:00.30]Build\n[00:00.50]Drop\n", encoding="utf-8")
    data = deepcopy(source.data)
    data["render_quality"]["temporal_samples"] = factor
    data["cues"] = _pin(cues)
    data["performance_score"] = {
        "default": {"gain": {"opacity": .2}},
        "cues": {
            "Build": {"transition_seconds": .4, "state": {"gain": {"opacity": .8}}},
            "Drop": {"transition_seconds": .2, "state": {"gain": {"opacity": 1}}},
        },
    }
    return Project(data, source.base)


def _opacity(comp, frame):
    ctx = comp.context(frame)
    return comp.effect_graph_controls.values(ctx, comp.effect_graph)["gain", "opacity"]


def test_cues_interrupt_from_actual_value_and_replay_at_source_loop(source):
    score = _score(source)
    with closing(Compositor(score, layer_cache=False)) as comp:
        frames = [0, 3, 9, 15, 21, 27]
        expected = [.2, .2, .29375, .5, .75, 1]
        results = [_opacity(comp, frame) for frame in frames]
        assert results == pytest.approx(expected)
        assert [_opacity(comp, frame + 30) for frame in frames] == pytest.approx(expected)
        sample, _ = comp.frame(21)
        report = comp.evidence()["performance_score"]["last_used"]
        assert report["cue"] == "Drop"
        assert report["transition_fraction"] == pytest.approx(.5)
        assert report["cue_base"][0]["value"] == pytest.approx(.75)
        comp.frame(6)
        assert comp.frame(21)[0].tobytes() == sample.tobytes()
        assert score.summary()["performance_score"] == score.data["performance_score"]


def test_motion_is_applied_on_top_of_cue_base(source):
    score = _score(source)
    data = deepcopy(score.data)
    data["effect_graph_controls"] = [{
        "node": "gain", "property": "opacity",
        "motion": {"kind": "named", "pattern": "circle"},
        "range": [.1, .2], "axis": 0, "combine": "add", "weight": .5,
    }]
    with closing(Compositor(Project(data, score.base), layer_cache=False)) as comp:
        key = "gain", "opacity"
        for frame, base in [(0, .2), (9, .29375), (21, .75)]:
            native = comp.effect_graph_controls.native.values(comp.context(frame), comp.effect_graph)[key]
            authored = comp.effect_graph.base_control_value(*key)
            assert native > authored  # nonzero contribution through the real driver
            assert _opacity(comp, frame) == pytest.approx(base + native - authored)


def _saved_smf(path, *, conflict=False):
    mido = pytest.importorskip("mido")
    tracks = [
        mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000),
                        mido.MetaMessage("set_tempo", tempo=1000000, time=240)]),
        mido.MidiTrack([mido.Message("control_change", control=16, value=9, time=240),
                        mido.Message("control_change", control=16, value=127),
                        mido.Message("control_change", control=16, value=0, time=240)]),
    ]
    if conflict:
        tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=333333, time=240)]))
    mido.MidiFile(type=1, ticks_per_beat=480, tracks=tracks).save(path)


def test_imported_smf_uses_conductor_tempo_and_releases_to_advanced_cues(source, monkeypatch):
    scored = _score(source, factor=4)
    path = scored.base / "gesture.mid"
    _saved_smf(path)
    take = import_midi_controls(scored, _pin(path), bindings=BINDINGS,
                               offset_seconds=.0105, lease_frames=3)
    events = take.document()["events"]
    assert [(e["frame"], e["raw"]) for e in events] == [(16, 127), (46, 0)]
    assert events[0]["source_seconds"] == events[1]["source_seconds"] == scored.source_time(16)
    assert events[0]["beat"] < events[1]["beat"]
    assert take.evidence["capture"]["tempo_changes"] == 2
    assert take.evidence["capture"]["statistics"]["replaced_same_frame_messages"] == 1
    ref = take.write(scored.base / "imported.json")
    data = dict(scored.data, midi_control_take=ref)
    path.unlink()  # Ordinary replay needs the frozen file, not the SMF.

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Ordinary replay may not open a device or reparse an SMF")

    monkeypatch.setattr("framerudiments.smf_timing.read_smf", forbidden)
    monkeypatch.setattr("framerudiments.midi_protocol_m15._module", forbidden)
    with (closing(Compositor(Project(data, scored.base), layer_cache=False)) as performed,
          closing(Compositor(Project(scored.data, scored.base), layer_cache=False)) as clean):
        for frame in (8, 15, 20, 26, 45, 50):
            assert performed.frame(frame)[0].tobytes() == clean.frame(frame)[0].tobytes()
        gesture = performed.frame(16)[0].tobytes()
        assert clean.frame(16)[0].tobytes() != gesture
        assert performed.frame(46)[0].tobytes() != clean.frame(46)[0].tobytes()
        assert performed.frame(16)[0].tobytes() == gesture
        report = performed.evidence()
        assert report["midi_controls"]["last_used"]["active_controls"] == ["/midi/cc/1/16"]
        assert report["performance_score"]["last_used"]["cue"] == "Drop"
        assert report["midi_controls"]["replay_device_activity"] is False


def test_osc_take_still_layers_and_expiry_rejoins_current_cue(source):
    score = _score(source)
    take, _ = osc_fixture.capture_take(score, lease=2)
    ref = take.write(score.base / "osc-take.json")
    replay = Project(dict(score.data, osc_control_take=ref), score.base)
    with closing(Compositor(replay, layer_cache=False)) as comp:
        assert _opacity(comp, 0) == pytest.approx(.25)
        assert _opacity(comp, 3) == pytest.approx(.2)
        assert _opacity(comp, 30) == pytest.approx(.75)
        assert _opacity(comp, 33) == pytest.approx(.2)


def test_smf_failures_are_explicit(source):
    score = _score(source)
    midi = score.base / "conflict.mid"
    _saved_smf(midi, conflict=True)
    with pytest.raises(ValueError, match="Conflicting simultaneous MIDI tempos"):
        import_midi_controls(score, _pin(midi), bindings=BINDINGS, offset_seconds=0, lease_frames=2)
    _saved_smf(midi)
    with pytest.raises(ValueError, match="no bound controls"):
        import_midi_controls(score, _pin(midi), bindings=BINDINGS, offset_seconds=6, lease_frames=2)


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"default": {"missing": {"opacity": .3}}}, "unknown or inapplicable"),
        ({"default": {"gain": {"opacity": 2}}}, "outside"),
        ({"default": {"gain": {"opacity": True}}}, "finite"),
        ({"cues": []}, "cue map"),
        ({"default": {}}, "at least one"),
    ],
)
def test_invalid_score_controls_fail_before_render(source, config, message):
    with pytest.raises(ValueError, match=message):
        Compositor(Project(dict(source.data, performance_score=config), source.base), layer_cache=False)


def test_smf_beat_import_follows_variable_grid_through_a_repeat(source, capsys):
    import json
    from framerudiments.midi_m15_cli import main

    scored = _score(source, factor=4)
    grid = scored.base / "variable.json"
    grid.write_text(json.dumps({"beats": [.25, .45, .75]}), encoding="utf8")
    data = deepcopy(scored.data)
    data["clock"] = {"beat_grid": _pin(grid), "authority": "synthetic", "status": "synthetic"}
    project = Project(data, scored.base)
    midi = scored.base / "beat-gesture.mid"
    _saved_smf(midi)
    seconds = import_midi_controls(project, _pin(midi), bindings=BINDINGS, offset_seconds=0, lease_frames=2)
    assert [e["frame"] for e in seconds.document()["events"]] == [15, 45]
    beat = import_midi_controls(project, _pin(midi), bindings=BINDINGS, offset_beats=1.25, lease_frames=2)
    # SMF events at ticks 240 and 480, plus 1.25 quarter-note beats:
    # first at the 1.75 grid coordinate (0.675s source, frame 26),
    # then at beat 2.25 (second source cycle, 0.30s source, frame 33).
    assert [(e["frame"], e["raw"]) for e in beat.document()["events"]] == [(26, 127), (33, 0)]
    assert beat.evidence["capture"]["output_offset_beats"] == 1.25
    assert "output_offset_seconds" not in beat.evidence["capture"]
    assert beat.evidence["capture"]["tempo_changes"] == 2
    ref = beat.write(scored.base / "beat-take.json")
    with (closing(Compositor(Project(dict(data, midi_control_take=ref), scored.base), layer_cache=False)) as active,
          closing(Compositor(Project(data, scored.base), layer_cache=False)) as plain):
        for frame in (24, 25, 29, 32, 36):
            assert active.frame(frame)[0].tobytes() == plain.frame(frame)[0].tobytes()
        for frame in (26, 33):
            held = active.frame(frame)[0].tobytes()
            assert held != plain.frame(frame)[0].tobytes()
            active.frame(0)
            assert active.frame(frame)[0].tobytes() == held
    cfg, bindings = (scored.base / k for k in ("beat-project.json", "bindings.json"))
    cfg.write_text(json.dumps(data), encoding="utf8")
    bindings.write_text(json.dumps(BINDINGS), encoding="utf8")
    args = ["import-controls", str(cfg), str(midi), "--bindings", str(bindings), "--lease-frames", "2",
            "--output", str(scored.base / "beat-cli-take.json")]
    assert main([*args, "--offset-beats", "-1"]) == 0
    capture = json.loads(capsys.readouterr().out)["take"]["capture"]
    assert capture["statistics"]["outside_programme_messages"] == 2
    assert capture["output_offset_beats"] == -1
    with pytest.raises(SystemExit):
        main([*args, "--offset-beats", "0", "--offset-seconds", "0"])


def test_beat_import_validates_one_clock_and_rejects_outside_gesture(source):
    path = source.base / "gesture.mid"
    _saved_smf(path)
    for kwargs in ({}, {"offset_beats": 0, "offset_seconds": 0}):
        with pytest.raises(ValueError, match="exactly one MIDI offset"):
            import_midi_controls(source, _pin(path), bindings=BINDINGS, lease_frames=1, **kwargs)
    with pytest.raises(ValueError, match="no bound controls"):
        import_midi_controls(source, _pin(path), bindings=BINDINGS, lease_frames=1, offset_beats=999)


def _marked_smf(path, first="FR:Build", second="FR:Drop"):
    import mido

    track = mido.MidiTrack([
        mido.MetaMessage("marker", text="unrelated DAW marker"),
        mido.MetaMessage("set_tempo", tempo=555555),
        mido.MetaMessage("marker", text=first, time=240),
        mido.Message("control_change", control=16, value=127),
        mido.Message("control_change", control=16, value=85, time=120),
        mido.MetaMessage("marker", text=second, time=120),
        mido.Message("control_change", control=16, value=0),
    ])
    mido.MidiFile(type=0, ticks_per_beat=480, tracks=[track]).save(path)


def test_markers_anchor_controls_to_cue_beats_and_pin_authored_cues(source, capsys):
    import json
    from framerudiments.midi_m15_cli import main

    score = _score(source, factor=4)
    # Midpoint in beat space differs from midpoint in seconds on this
    # hand-authored variable grid.
    grid = score.base / "cue-grid.json"
    grid.write_text(json.dumps({"beats": [.26, .36, .64]}), encoding="utf-8")
    data = dict(score.data, clock={"beat_grid": _pin(grid), "authority": "test", "status": "synthetic"})
    project = Project(data, score.base)
    midi = score.base / "marked.mid"
    _marked_smf(midi)
    config, bindings, output = (score.base / n for n in ("project.json", "bindings.json", "marker-take.json"))
    config.write_text(json.dumps(data), encoding="utf-8")
    bindings.write_text(json.dumps(BINDINGS), encoding="utf-8")
    assert main(["import-controls", str(config), str(midi), "--bindings", str(bindings), "--cue-markers",
                 "--output", str(output), "--lease-frames", "1"]) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert outcome["take"]["capture"]["kind"] == "standard_midi_cue_markers"
    assert [r["label"] for r in outcome["take"]["capture"]["cue_anchors"]] == ["Build", "Drop"]
    take = json.loads(output.read_text(encoding="utf-8"))
    # Anchor .30 is beat .4, .50 is beat 1.5, and their beat midpoint
    # is .355s (frame 7), not the seconds midpoint .40s (frame 9).
    assert [x["frame"] for x in take["events"]] == [3, 7, 15]
    replay = dict(data, midi_control_take=_pin(output))
    midi.unlink()
    with closing(Compositor(Project(replay, project.base), layer_cache=False)) as comp:
        assert _opacity(comp, 3) == 1
        assert _opacity(comp, 7) == pytest.approx(85 / 127)
        assert _opacity(comp, 15) == 0
        first = comp.frame(3)[0].tobytes()
        comp.frame(15)
        assert comp.frame(3)[0].tobytes() == first
        assert _opacity(comp, 17) > 0
    other = score.base / "moved.lrc"
    other.write_text("[00:00.31]Build\n[00:00.51]Drop\n", encoding="utf-8")
    with pytest.raises(ValueError, match="original cue pin"):
        Compositor(Project(dict(replay, cues=_pin(other)), score.base), layer_cache=False)


@pytest.mark.parametrize(("first", "second", "message"), [
    ("FR:Drop", "FR:Build", "must both increase"),
    ("FR:Build", "FR:Build", "repeated MIDI cue marker"),
    ("FR:Build", "FR:Missing", "one matching cue"),
    ("FR:Build", "Drop", "at least two FR: markers"),
])
def test_marker_alignment_rejects_ambiguous_or_invalid_maps(source, first, second, message):
    score = _score(source)
    midi = score.base / "bad-marked.mid"
    _marked_smf(midi, first, second)
    with pytest.raises(ValueError, match=message):
        import_midi_controls(score, _pin(midi), bindings=BINDINGS, cue_markers=True, lease_frames=1)


def _beat_score(source, rules, *, beats=(.25, .4, .55, .75), samples=4):
    import json

    score = _score(source, factor=samples)
    grid = score.base / "section-beat-grid.json"
    grid.write_text(json.dumps({"beats": beats}), encoding="utf8")
    data = deepcopy(score.data)
    data["clock"] = {"beat_grid": _pin(grid), "authority": "synthetic", "status": "synthetic"}
    data["performance_score"]["cues"] = rules
    return Project(data, score.base)


def test_beat_transition_changes_rate_with_grid_and_repeats(source):
    project = _beat_score(source, {
        "Build": {"state": {"gain": {"opacity": 1}}, "transition_beats": 2, "quantize_beats": 1}
    })
    with closing(Compositor(project, layer_cache=False)) as comp:
        # .30 cue goes to .40 (frame 9). Beat intervals are .15s and .20s.
        # At .55 (frame 18) half of the two-beat ramp is done, and .65
        # (frame 24) is exactly 3/4 of it. Seconds interpolation differs.
        expected = {8: .2, 9: .2, 18: .6, 24: .875}
        for frame, value in expected.items():
            assert _opacity(comp, frame) == pytest.approx(value)
            assert _opacity(comp, frame + 30) == pytest.approx(value)
        comp.frame(9)
        key = comp.evidence()["performance_score"]["cues"][0]
        assert key["authored_source_seconds"] == .30
        assert key["source_seconds"] == pytest.approx(.40)
        assert key["source_beat"] == 1
        assert key["transition_beats"] == 2
        assert "transition_seconds" not in key
        observed = comp.frame(24)[0].tobytes()
        comp.frame(1)
        assert comp.frame(24)[0].tobytes() == observed
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(24)[0].tobytes() == observed


def test_beat_ramp_interrupts_into_seconds_and_shifted_grid_is_optional(source):
    rules = {
        "Build": {"state": {"gain": {"opacity": .8}}, "transition_beats": 2},
        "Drop": {"state": {"gain": {"opacity": 1}}, "transition_seconds": .2,
                 "quantize_beats": 1, "phase_beats": .25},
    }
    project = _beat_score(source, rules, beats=(.25, .4, .7, 1))
    with closing(Compositor(project, layer_cache=False)) as comp:
        # Drop is authored at .50, already past 1.25, so it waits for
        # beat 2.25 at .775, outside the source excerpt.
        assert [r["name"] for r in comp.evidence()["performance_score"]["cues"]] == ["Build"]
    rules["Drop"].pop("phase_beats")
    rules["Drop"].pop("quantize_beats")
    project = _beat_score(source, rules, beats=(.25, .4, .7, 1))
    with closing(Compositor(project, layer_cache=False)) as comp:
        # From beat 1/3 at .30 to beat 4/3 at .50 takes exactly one beat.
        assert _opacity(comp, 15) == pytest.approx(.5)
        assert _opacity(comp, 21) == pytest.approx(.75)
        assert _opacity(comp, 27) == pytest.approx(1.0)


@pytest.mark.parametrize(("rules", "error"), [
    ({"Build": {"transition_seconds": 1, "transition_beats": 1}}, "not both"),
    ({"Build": {"phase_beats": .5}}, "needs quantize_beats"),
    ({"Build": {"quantize_beats": 0}}, "must be positive"),
    ({"Build": {"quantize_beats": 1, "phase_beats": 1}}, "smaller than"),
    ({"Build": {"quantize_beats": 2}, "Drop": {"quantize_beats": 2}}, "collide"),
])
def test_beat_score_rejects_ambiguous_or_invalid_timing(source, rules, error):
    rules = {name: {"state": {"gain": {"opacity": .7}}, **opts} for name, opts in rules.items()}
    project = _beat_score(source, rules, samples=1)
    with pytest.raises(ValueError, match=error):
        Compositor(project, layer_cache=False)


def test_score_markers_follow_resolved_starts_and_keep_fades_editable(source, capsys):
    import json
    from framerudiments.midi_m15_cli import main

    project = _beat_score(source, {
        "Build": {"state": {"gain": {"opacity": .8}}, "transition_beats": 1, "quantize_beats": 1},
        "Drop": {"state": {"gain": {"opacity": 1}}, "transition_beats": .5, "quantize_beats": 1},
    }, samples=1)
    midi = project.base / "score-marked.mid"
    _marked_smf(midi)
    path, binds, output = (project.base / n for n in ("scored.json", "binding.json", "sync-take.json"))
    path.write_text(json.dumps(project.data), encoding="utf-8")
    binds.write_text(json.dumps(BINDINGS), encoding="utf-8")
    assert main(["import-controls", str(path), str(midi), "--bindings", str(binds), "--score-cue-markers",
                 "--output", str(output), "--lease-frames", "1"]) == 0
    readback = json.loads(capsys.readouterr().out)["take"]["capture"]
    assert readback["kind"] == "standard_midi_score_markers"
    assert [(r["label"], r["first_frame"]) for r in readback["cue_anchors"]] == [("Build", 9), ("Drop", 18)]
    assert [r["authored_source_seconds"] for r in readback["cue_anchors"]] == [.3, .5]
    assert [r["source_seconds"] for r in readback["cue_anchors"]] == pytest.approx([.4, .55])
    stored = json.loads(output.read_text(encoding="utf-8"))
    assert [v["frame"] for v in stored["events"]] == [9, 14, 18]
    ordinary = import_midi_controls(project, _pin(midi), bindings=BINDINGS, cue_markers=True, lease_frames=1)
    assert [v["frame"] for v in ordinary.document()["events"]][::2] == [3, 15]
    midi.unlink()
    data = dict(project.data, midi_control_take=_pin(output))
    with closing(Compositor(Project(data, project.base), layer_cache=False)) as comp:
        for f, cue in ((9, "Build"), (18, "Drop")):
            comp.frame(f - 1)
            assert comp.evidence()["performance_score"]["last_used"]["cue"] != cue
            comp.frame(f)
            evidence = comp.evidence()
            assert evidence["performance_score"]["last_used"]["cue"] == cue
            assert evidence["midi_controls"]["last_used"]["active_controls"] == ["/midi/cc/1/16"]
        pixels = comp.frame(18)[0].tobytes()
        comp.frame(2)
        assert comp.frame(18)[0].tobytes() == pixels
    edit = deepcopy(data)
    edit["performance_score"]["cues"]["Drop"].update(transition_beats=.35, state={"gain": {"opacity": .6}})
    with closing(Compositor(Project(edit, project.base), layer_cache=False)) as comp:
        assert _opacity(comp, 18) == 0
    edit["performance_score"]["cues"]["Drop"]["phase_beats"] = .9  # now snaps to a different frame
    with pytest.raises(ValueError, match="cue start changed"):
        Compositor(Project(edit, project.base), layer_cache=False)


def test_score_markers_need_resolved_visual_cues(source):
    score = _beat_score(source, {
        "Build": {"state": {"gain": {"opacity": .8}}},
        "Drop": {"state": {"gain": {"opacity": 1}}, "quantize_beats": 4},
    }, samples=1)
    midi = score.base / "missing-scored-drop.mid"
    _marked_smf(midi)
    with pytest.raises(ValueError, match="active Performance Score cue"):
        import_midi_controls(score, _pin(midi), bindings=BINDINGS, score_cue_markers=True, lease_frames=1)
    bare = _score(source)
    data = dict(bare.data)
    data.pop("performance_score")
    with pytest.raises(ValueError, match="needs named Performance Score cues"):
        import_midi_controls(Project(data, bare.base), _pin(midi), bindings=BINDINGS,
                             score_cue_markers=True, lease_frames=1)


def _one_controller(path, *, tick=0):
    import mido
    track = mido.MidiTrack([mido.Message("control_change", control=16, value=0, time=tick)])
    mido.MidiFile(type=0, ticks_per_beat=480, tracks=[track]).save(path)


def test_beat_hold_releases_into_the_running_score_over_variable_tempo(source, capsys):
    import json
    from framerudiments.midi_m15_cli import main

    rules = {
        "Build": {"state": {"gain": {"opacity": .8}}, "transition_seconds": .4},
        "Drop": {"state": {"gain": {"opacity": 1}}, "transition_seconds": .2},
    }
    project = _beat_score(source, rules, beats=(.25, .45, .75), samples=1)
    midi = project.base / "held-control.mid"
    _one_controller(midi)
    cfg, bindings, output = (project.base / n for n in ("beat-hold.json", "hold-bindings.json", "held.json"))
    cfg.write_text(json.dumps(project.data), encoding="utf-8")
    bindings.write_text(json.dumps(BINDINGS), encoding="utf-8")
    assert main(["import-controls", str(cfg), str(midi), "--bindings", str(bindings),
                 "--output", str(output), "--offset-beats", "0", "--lease-beats", "1", "--release-beats", "1"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["take"]["lease_beats"] == 1 and "lease_frames" not in result["take"]
    data = dict(project.data, midi_control_take=_pin(output))
    midi.unlink()
    with (
        closing(Compositor(Project(data, project.base), layer_cache=False)) as played,
        closing(Compositor(Project(project.data, project.base), layer_cache=False)) as clean,
    ):
        # First beat takes .20s, second .30s; frame 21 is halfway through
        # the release. The current cue value, NOT the original value, is used.
        assert [_opacity(played, f) for f in (0, 11, 12)] == [0, 0, 0]
        assert _opacity(clean, 21) == pytest.approx(.75)
        assert _opacity(played, 21) == pytest.approx(.375)
        assert _opacity(played, 30) == pytest.approx(_opacity(clean, 30))
        assert _opacity(played, 34) == pytest.approx(_opacity(clean, 34))
        image = played.frame(21)[0].tobytes()
        assert played.evidence()["midi_controls"]["last_used"]["control_weights"]["/midi/cc/1/16"] == pytest.approx(.5)
        played.frame(33)
        assert played.frame(21)[0].tobytes() == image
    with closing(Compositor(Project(data, project.base), layer_cache=False)) as cold:
        assert cold.frame(21)[0].tobytes() == image


def test_beat_hold_and_release_cross_a_repeat_on_the_continuous_clock(source):
    scored = _score(source, factor=4)
    midi = scored.base / "repeat-control.mid"
    _one_controller(midi)
    take = import_midi_controls(scored, _pin(midi), bindings=BINDINGS, offset_beats=.75,
                               lease_beats=.5, release_beats=.25)
    assert take.document()["events"][0]["frame"] == 23
    assert take.report_at(30)["control_weights"]["/midi/cc/1/16"] == 1
    assert 0 < take.report_at(42)["control_weights"]["/midi/cc/1/16"] < 1
    report = take.report_at(46)
    assert report["active_controls"] == [] and report["expired_controls"] == ["/midi/cc/1/16"]
    ref = take.write(scored.base / "repeat-hold.json")
    with closing(Compositor(Project(dict(scored.data, midi_control_take=ref), scored.base), layer_cache=False)) as comp:
        result = comp.frame(42)[0].tobytes()
        comp.frame(46)
        assert comp.frame(42)[0].tobytes() == result
        assert comp.evidence()["midi_controls"]["native_subframes_per_encoded_frame"] == 4


@pytest.mark.parametrize(("lease", "diagnostic"), [
    ({"lease_frames": 2, "lease_beats": .5}, "exactly one MIDI hold"),
    ({"lease_frames": 2, "release_beats": .25}, "requires a beat-length hold"),
    ({"lease_beats": 0}, "must be positive"),
    ({"lease_beats": .5, "release_beats": -.25}, "outside"),
])
def test_midi_hold_rejects_invalid_lease_modes(source, lease, diagnostic):
    midi = source.base / "hold-validation.mid"
    _one_controller(midi)
    with pytest.raises(ValueError, match=diagnostic):
        import_midi_controls(source, _pin(midi), bindings=BINDINGS, offset_beats=0, **lease)

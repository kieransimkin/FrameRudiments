"""Exact source-cue holds, reusable travel integral, and stem-bound drum timing."""

from contextlib import closing
from hashlib import sha256
import wave

import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_shutters import PARAMETERS
from framerudiments.sonic_stage_track import StageTrack
import test_sonic_visualisers as shared

fixture = shared.fixture


def make(fixture, repeats=1, *, stem=False):
    project = shared.build(fixture, "infinity-shutters", repeats=repeats)
    root = fixture[3]
    layer = project.data["layers"][0]
    cues = root / "shutters.lrc"
    cues.write_text("[00:00.500]Build\n[00:01.035]Hold\n[00:02.000]Drop\n", encoding="utf-8")
    ref = dict(path=cues.name, sha256=sha256(cues.read_bytes()).hexdigest())
    if stem:
        folder = root / "drums"
        folder.mkdir()
        donor = folder / "drums.wav"
        with wave.open(str(donor), "wb") as audio:
            audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x01\x00" * 32000)
        digest = sha256(donor.read_bytes()).hexdigest()
        recording = shared.pin_record(folder, digest)
        recording["path"] = "drums/" + recording["path"]
        layer["peaks"] = [dict(name="Drums", axis="hit", file=recording, source_sha256=digest)]
    layer.update(
        shutters=dict(sides=7, layers=12, twist_lanes=["Drums" if stem else "Kick"]),
        stage_track=dict(
            default=dict(travel=1.0, response=1.0),
            cues=dict(
                Build=dict(transition_seconds=0.5, state=dict(travel=3.0)),
                Hold=dict(state=dict(travel=0, response=0)),
                Drop=dict(transition_seconds=0.3, state=dict(travel=1.5)),
            ),
        ),
    )
    return Project(dict(project.data, cues=ref), root)


def test_cue_track_integral_is_exact_through_ramp_and_interruptions(fixture):
    p = make(fixture)
    config = p.data["layers"][0]["stage_track"]
    clock = StageTrack(p, config, PARAMETERS)
    assert clock.integral("travel", 0, 0.5) == 0.5
    assert clock.integral("travel", 0, 1) == pytest.approx(1.5)
    assert clock.integral("travel", 0, 1.035) == pytest.approx(1.605)
    assert clock.integral("travel", 1.2, 1.8) == 0
    assert clock.integral("travel", 2, 2.3) == pytest.approx(0.225)
    a = clock.integral("travel", 0.26, 1.0) + clock.integral("travel", 1.0, 2.2)
    assert a == pytest.approx(clock.integral("travel", 0.26, 2.2))


def test_true_hold_without_input_history_then_resume_and_repeat(fixture):
    p = make(fixture, repeats=2)
    with closing(Compositor(p, layer_cache=False)) as c:

        def frame(i):
            image, _ = c.frame(i)
            return image.tobytes(), c.frame_reports()["sonic"]["shutters"]

        before = frame(31)
        first = frame(32)
        mid = frame(52)
        assert before[1]["stage"]["name"] == "Build" and first[1]["stage"]["name"] == "Hold"
        assert first == mid
        assert first[1]["travel"] == pytest.approx(1.605)
        assert first[1]["low_mid_high"] == (0.0, 0.0, 0.0) and first[1]["drum"] == 0
        back = frame(69)
        assert back[1]["stage"]["name"] == "Drop" and back[1]["travel"] > first[1]["travel"]
        assert back[0] != first[0]
        assert first == frame(152) == frame(32)


def test_drum_donor_axis_keeps_its_digest_and_twists_without_swapping_master(fixture):
    p = make(fixture, stem=True)
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(15)
        report = c.frame_reports()["sonic"]["shutters"]
        assert report["drum"] > 0.9 and report["torsion"] > 0.9
        evidence = c.evidence()["sonic_visualisers"]["sonic"]
        assert evidence["peaks"][0]["source_sha256"] != p.audio_ref["sha256"]
        assert evidence["source_sha256"] == p.audio_ref["sha256"]

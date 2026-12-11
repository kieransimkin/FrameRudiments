"""Actual peaks keep source time while the beat reference changes."""

from contextlib import closing
from hashlib import sha256
import json

import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_peak_phase import PeakPhaseCompass
import test_sonic_visualisers as shared

fixture = shared.fixture


def make(fixture, swing=0, repeats=1, subdivision=2):
    base = shared.build(
        fixture,
        "peak-phase-compass",
        repeats=repeats,
        changes=lambda cfg: cfg.update(phase_compass=dict(swing=swing, subdivision=subdivision)),
    )
    root = fixture[3]
    path = root / "compass-beats.json"
    path.write_text(
        json.dumps(
            dict(beats=[0, 0.54, 1.14, 1.52, 2.04, 2.5, 3, 3.55, 4.2], source_sha256=base.audio_ref["sha256"])
        )
    )
    clock = dict(
        authority="authored",
        status="estimated",
        beat_grid=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()),
    )
    return Project(dict(base.data, clock=clock), root)


def test_native_exact_source_offsets_and_repeated_pixels(fixture):
    with closing(Compositor(make(fixture, repeats=2), layer_cache=False)) as c:
        c.frame(14)
        assert not c.frame_reports()["sonic"]["phase_compass"]["hits"]
        frame = c.frame(18)[0].tobytes()
        hits = c.frame_reports()["sonic"]["phase_compass"]["hits"]
        assert [x["source_seconds"] for x in hits] == [0.5, 0.53125, 0.546875]
        assert [x["offset_ms"] for x in hits] == pytest.approx([-40, -8.75, 6.875])
        assert [x["status"] for x in hits] == ["early", "early", "on_grid"]
        assert all(x["target_source_seconds"] == pytest.approx(0.54) for x in hits)
        assert c.frame(138)[0].tobytes() == frame == c.frame(18)[0].tobytes()


def test_swung_reference_moves_not_peak_or_angular_phase(fixture):
    take = [(0.36, 0, 0.9)]
    a = PeakPhaseCompass(make(fixture), {"subdivision": 2}, take, ["Hat"])
    b = PeakPhaseCompass(make(fixture), {"subdivision": 2, "swing": 1 / 3}, take, ["Hat"])
    straight, swung = a.rows[0], b.rows[0]
    assert straight.seconds == swung.seconds == 0.36
    assert straight.beat == swung.beat
    assert straight.offset_ms == pytest.approx(90)
    assert swung.offset_ms == pytest.approx(0, abs=1e-8)
    assert swung.target_seconds == pytest.approx(0.36)


def test_matches_by_elapsed_time_across_variable_interval_and_rejects_far_hits(fixture):
    project = make(fixture)
    read = PeakPhaseCompass(
        project, {"subdivision": 1, "match_window_ms": 400}, [(1.32, 0, 0.8)], ["Snare"]
    ).rows[0]
    assert read.target_seconds == pytest.approx(1.14)
    assert read.offset_ms == pytest.approx(180)
    read = PeakPhaseCompass(
        project, {"subdivision": 1, "match_window_ms": 20}, [(1.32, 0, 0.8)], ["Snare"]
    ).rows[0]
    assert read.status == "unmatched" and read.target_beat is None


def test_invalid_swing_rejected_and_trails_cap_dense_activity(fixture):
    project = make(fixture)
    with pytest.raises(ValueError, match="even subdivision"):
        PeakPhaseCompass(project, {"subdivision": 3, "swing": 0.15}, [], ["Snare"])
    trail = PeakPhaseCompass(project, {"history_beats": 8}, [(i / 200, 0, 0.8) for i in range(300)], ["Hat"])
    report, _ = trail.at(1.5)
    assert len(report["hits"]) == 128 and report["omitted_hits"] == 172

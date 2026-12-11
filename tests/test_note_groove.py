"""Groove reporting preserves the recorded attack and the source beat authority."""

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from framerudiments import Compositor, Project
from framerudiments.note_groove import GrooveReference
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def test_repeat_seam_reset_and_tie_uses_earlier_grid_hit(named):
    ref = GrooveReference(named)
    assert ref.nearest(0.125).seconds == pytest.approx(0)
    assert ref.nearest(0.99).seconds == pytest.approx(1)
    assert ref.nearest(1.000000001).seconds == pytest.approx(1)
    assert ref.nearest(1.25).beat == pytest.approx(1.5)
    assert ref.nearest(1.25).seconds == pytest.approx(1.25)


def test_variable_saved_grid_preserves_signed_offsets_and_taps(named):
    path = named.base / "beat-grid.json"
    beats = [0, 0.32, 0.68, 1.08, 1.5, 1.92]
    path.write_text(json.dumps(dict(beats=beats, source_sha256=named.data["audio"]["source"]["sha256"])))
    data = deepcopy(named.data)
    data["clock"] = dict(
        authority="saved grid test",
        status="confirmed",
        beat_grid=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()),
    )
    p = Project(data, named.base)
    pin = write_notes(p, [interval(key=36, start=0.165, end=0.165), interval(key=38, start=0.603, end=0.603)])
    cfg = project_with(p, pin, "groove-microscope", groove={"time_mode": "overview", "offset_limit_ms": 12})
    with closing(Compositor(cfg, layer_cache=False)) as c:
        before = c.frame(0)[0].tobytes()
        hits = c.frame_reports()["notes"]["hits"]
        assert [h["onset_seconds"] for h in hits] == [0.165, 0.603]
        assert [h["offset_ms"] for h in hits] == [-15, 23]
        assert [h["status"] for h in hits] == ["early", "late"]
        assert [h["display_clamped"] for h in hits] == [True, True]
        c.frame(39)
        assert c.frame(0)[0].tobytes() == before


def test_swing_changes_only_reference_not_onset(named):
    onset = 1 / 3
    pin = write_notes(named, [interval(key=42, start=onset, end=onset)])
    for swing, expected in ((0, 83.333333), (1 / 3, 0)):
        p = project_with(named, pin, "groove-microscope", groove={"time_mode": "overview", "swing": swing})
        with closing(Compositor(p, layer_cache=False)) as c:
            c.frame(20)
            r = c.frame_reports()["notes"]["hits"][0]
            assert r["onset_seconds"] == onset
            assert r["offset_ms"] == pytest.approx(expected)


def test_out_of_tolerance_is_not_forced_to_a_match(named):
    pin = write_notes(named, [interval(key=36, start=0.14, end=0.14)])
    p = project_with(named, pin, "groove-microscope", groove={"match_window_ms": 18})
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(9)
        r = c.frame_reports()["notes"]["hits"][0]
        assert r["status"] == "unmatched" and r["offset_ms"] is None and r["reference_seconds"] is None


def test_swing_rejects_odd_subdivision(named):
    pin = write_notes(named)
    with pytest.raises(ValueError, match="even subdivision"):
        Compositor(project_with(named, pin, "groove-microscope", groove={"subdivision": 3, "swing": 0.3}))

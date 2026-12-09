"""Harmony is exact pitch-class membership, not chord or voice inference."""

from contextlib import closing
import pytest

from framerudiments import Compositor
from framerudiments.note_harmony import lattice
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


@pytest.mark.parametrize("anchor", range(12))
def test_lattice_keeps_every_pitch_and_interval(anchor):
    sites, edges = lattice(anchor)
    assert {s.pitch for s in sites} == set(range(12))
    assert {interval for _, _, interval in edges} == {3, 4, 7}
    assert all((b.pitch - a.pitch) % 12 == interval for a, b, interval in edges)


def test_common_notes_ignore_octave_and_release_trail_expires(named):
    pin = write_notes(
        named,
        [
            interval(key=60, start=0.25, end=0.75),
            interval(key=64, start=0.25, end=0.75),
            interval(key=67, start=0.25, end=0.75),
            interval(key=72, start=0.75, end=1.5),
            interval(key=64, start=0.75, end=1.5),
            interval(key=69, start=0.75, end=1.5),
            interval(key=61, start=0.75, end=0.75),
        ],
    )
    p = project_with(named, pin, "harmonic-lattice", harmony={"camera": "orbit", "trail_seconds": 0.25})
    with closing(Compositor(p, layer_cache=False)) as c:
        first = c.frame(15)[0].tobytes()
        r = c.frame_reports()["notes"]
        assert r["sounding_pitch_classes"] == [0, 4, 7]
        assert r["common_pitch_classes"] == [] and r["last_change_seconds"] == 0.25
        current = c.frame(45)[0].tobytes()
        assert current != first
        r = c.frame_reports()["notes"]
        assert r["sounding_pitch_classes"] == [0, 4, 9]
        assert r["common_pitch_classes"] == [0, 4]
        assert r["arriving_pitch_classes"] == [9]
        assert r["fading_pitch_classes"] == [7]
        assert r["pitch_class_voicings"]["0"] == [72]
        assert sorted(r["active_edges"]) == [(0, 4), (0, 9), (4, 9)]
        c.frame(60)
        assert c.frame_reports()["notes"]["fading_pitch_classes"] == []
        assert c.frame(45)[0].tobytes() == current


@pytest.mark.parametrize(("gate", "expect"), [("sounding", [0]), ("pressed", [])])
def test_gate_preserves_pedal_and_filters(named, gate, expect):
    pin = write_notes(
        named,
        [
            interval(key=60, start=0.25, end=1, release_seconds=0.5, track=1),
            interval(key=61, start=0.25, end=1, track=2),
        ],
    )
    p = project_with(named, pin, "harmonic-lattice", tracks=[1], harmony={"gate": gate})
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(45)
        assert c.frame_reports()["notes"]["sounding_pitch_classes"] == expect


def test_no_change_when_octave_voice_is_added_or_released(named):
    pin = write_notes(named, [interval(key=60, start=0.25, end=1), interval(key=72, start=0.5, end=0.75)])
    with closing(Compositor(project_with(named, pin, "harmonic-lattice"), layer_cache=False)) as c:
        c.frame(35)
        r = c.frame_reports()["notes"]
        assert r["last_change_seconds"] == 0.25
        assert r["pitch_class_voicings"] == {"0": [60, 72]}

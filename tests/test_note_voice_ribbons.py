"""Voice ribbons preserve pitched lines, personal voice assignments and rests."""

from contextlib import closing
import pytest

from framerudiments import Compositor
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def test_held_inner_notes_and_moving_top_voice_seek(named):
    pin = write_notes(
        named,
        [
            interval(key=60, start=0.25, end=1.5, track=2),
            interval(key=64, start=0.25, end=1.5, track=3),
            interval(key=67, start=0.25, end=0.75, track=4),
            interval(key=69, start=0.75, end=1.5, track=4),
        ],
    )
    voices = [
        {"name": "Inner C", "tracks": [2]},
        {"name": "Inner E", "tracks": [3]},
        {"name": "Melody", "tracks": [4]},
    ]
    p = project_with(named, pin, "voice-ribbons", ribbons={"voices": voices, "time_mode": "overview"})
    with closing(Compositor(p, layer_cache=False)) as c:
        before = c.frame(44)[0].tobytes()
        assert [v["active_keys"] for v in c.frame_reports()["notes"]["voices"]] == [[60], [64], [67]]
        changed = c.frame(45)[0].tobytes()
        state = c.frame_reports()["notes"]["voices"]
        assert [v["active_keys"] for v in state] == [[60], [64], [69]]
        assert state[2]["movements"] == [
            dict(from_key=67, to_key=69, semitones=2, seconds=0.75, gap_seconds=0)
        ]
        assert state[0]["movements"] == state[1]["movements"] == []
        assert changed != before
        c.frame(93)
        assert c.frame(44)[0].tobytes() == before


def test_polyphony_requires_id_pinned_exact_assignments(named):
    pin = write_notes(named, [interval(key=60), interval(key=64)])
    with pytest.raises(ValueError, match="overlaps"):
        Compositor(project_with(named, pin, "voice-ribbons"))
    voices = [{"name": "C", "note_indices": [0]}, {"name": "E", "note_indices": [1]}]
    with pytest.raises(ValueError, match="exact timeline"):
        Compositor(project_with(named, pin, "voice-ribbons", ribbons={"voices": voices}))
    p = project_with(named, pin, "voice-ribbons", ribbons={"voices": voices, "notes_sha256": pin["sha256"]})
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(25)
        assert [v["active_keys"] for v in c.frame_reports()["notes"]["voices"]] == [[60], [64]]


def test_pedal_gate_and_gap_remain_visible_as_actual_silence(named):
    pin = write_notes(
        named,
        [interval(key=60, start=0.2, end=0.75, release_seconds=0.45), interval(key=62, start=0.8, end=1.25)],
    )
    for gate, expected in (("pressed", []), ("sounding", [60])):
        project = project_with(named, pin, "voice-ribbons", ribbons={"gate": gate, "join_gap_seconds": 0.5})
        with closing(Compositor(project, layer_cache=False)) as c:
            c.frame(33)
            assert c.frame_reports()["notes"]["voices"][0]["active_keys"] == expected
            c.frame(46)
            assert c.frame_reports()["notes"]["voices"][0]["active_keys"] == []

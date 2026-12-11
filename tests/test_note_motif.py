"""Whole-song motif discovery is deterministic and doesn't quantize playback."""

from contextlib import closing
from types import SimpleNamespace

import pytest

from framerudiments import Compositor
from framerudiments.note_motif import find_motifs
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def melody(*phrases):
    return [SimpleNamespace(start_seconds=t, key=k) for times, keys in phrases for t, k in zip(times, keys)]


def test_exact_contour_supports_downward_transposition_and_uniform_stretch():
    notes = melody(
        ((0, 0.2, 0.5, 0.6), (67, 71, 69, 74)),
        ((1.3, 1.5, 1.6, 1.9), (67, 71, 69, 74)),  # Same pitches, wrong rhythm.
        ((2.6, 3, 3.6, 3.8), (62, 66, 64, 69)),  # Twice as slow, five semitones down.
    )
    assert find_motifs(notes, 4, 0, 0.65, 6) == [[0, 8]]
    notes[-1].key += 1
    assert find_motifs(notes, 4, 0.025, 0.65, 6) == []


def test_overlapping_sliding_windows_are_not_repetitions():
    notes = melody(((0, 0.2, 0.4, 0.6, 0.8, 1), (60, 60, 60, 60, 60, 60)))
    assert find_motifs(notes, 4, 0.01, 1.5, 6) == []


def test_gap_filters_fragments_and_tolerance_can_admit_small_human_variance():
    notes = melody(((0, 0.2, 0.5, 0.6), (60, 64, 62, 67)), ((1.5, 1.71, 2, 2.1), (62, 66, 64, 69)))
    assert find_motifs(notes, 4, 0.01, 0.35, 6) == []
    assert find_motifs(notes, 4, 0.02, 0.35, 6) == [[0, 4]]
    assert find_motifs(notes, 4, 0.02, 0.25, 6) == []


def test_reprise_highlights_at_real_onset_and_seek_reproduces_pixels(named):
    phrase = (0.125, 0.25, 0.4375, 0.5)
    pin = write_notes(
        named,
        [
            interval(start=t + offset, end=t + offset + 0.0625, key=k + semitones)
            for offset, semitones in [(0, 0), (1.375, 2)]
            for t, k in zip(phrase, (60, 64, 62, 67))
        ],
    )
    p = project_with(named, pin, "motif-map", motif={"max_gap_seconds": 0.4})
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(89)
        assert c.frame_reports()["notes"]["motif"] is None
        at = c.frame(90)[0].tobytes()
        row = c.frame_reports()["notes"]["motif"]
        assert row["semitones"] == 2 and row["reference_seconds"] == 0.125
        assert row["first_key"] == 62 and row["start_seconds"] == 1.5
        c.frame(117)
        assert c.frame_reports()["notes"]["motif"] is None
        assert c.frame(90)[0].tobytes() == at


@pytest.mark.parametrize(
    ("rows", "settings", "message"),
    [
        ([interval(key=60), interval(key=62)], {}, "monophonic"),
        ([interval(track=0), interval(track=1)], {}, "one MIDI track"),
        ([interval()], {"length": 2}, "Motif length"),
        ([interval()], {"rhythm_tolerance": 0.2}, "Motif rhythm tolerance"),
    ],
)
def test_reject_invalid_sources_and_controls(named, rows, settings, message):
    pin = write_notes(named, rows)
    with pytest.raises(ValueError, match=message):
        Compositor(project_with(named, pin, "motif-map", motif=settings))


def test_long_repeat_train_has_hard_link_bound():
    notes = [SimpleNamespace(start_seconds=i / 8, key=60) for i in range(500)]
    families = find_motifs(notes, 3, 0, 1, 6)
    assert len(families) == 1 and len(families[0]) == 161
    assert families[0][:4] == [0, 3, 6, 9]


def test_no_match_still_renders_and_reports_empty(named):
    pin = write_notes(named, [interval(key=60)])
    p = project_with(named, pin, "motif-map")
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(15)
        report = c.frame_reports()["notes"]
        assert report["active_keys"] == [60]
        assert report["motif"] is None and report["families"] == 0

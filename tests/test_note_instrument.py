"""3D instruments follow source note timing and authored guitar positions."""

from contextlib import closing
import pytest
from framerudiments import Compositor
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def test_piano_chord_black_key_pedal_and_seek(named):
    pin = write_notes(named, [interval(key=60, end=0.75, release_seconds=0.5), interval(key=61, end=0.5)])
    project = project_with(
        named, pin, "keyboard-3d", note_range=[55, 67], instrument={"camera": "orbit", "orbit_seconds": 4}
    )
    with closing(Compositor(project, layer_cache=False)) as c:
        initial = c.frame(0)[0].tobytes()
        before = c.frame(15)[0].tobytes()
        report = c.frame_reports()["notes"]
        assert before != initial
        assert report["pressed_keys"] == [60, 61] and report["pedal_only_keys"] == []
        assert report["depth_pixel_writes"] > 0
        c.frame(30)
        report = c.frame_reports()["notes"]
        assert report["pressed_keys"] == [] and report["pedal_only_keys"] == [60]
        c.frame(45)
        assert not c.frame_reports()["notes"]["pedal_only_keys"]
        assert c.frame(15)[0].tobytes() == before


@pytest.mark.parametrize("manual", [False, True])
def test_guitar_uses_exact_tab_rules(named, manual):
    pin = write_notes(named, [interval(key=64), interval(key=59)])
    settings = dict(tuning=[64, 59], fret_count=12)
    if manual:
        settings.update(
            notes_sha256=pin["sha256"],
            positions=[dict(note_index=0, string=2, fret=0), dict(note_index=1, string=1, fret=0, finger=1)],
        )
    project = project_with(named, pin, "guitar-3d", instrument={"fingering": settings})
    with closing(Compositor(project, layer_cache=False)) as c:
        c.frame(14)
        assert c.frame_reports()["notes"]["sounding_positions"] == []
        c.frame(15)
        report = c.frame_reports()["notes"]
        assert report["fingering_inferred"] is not manual
        assert [(p["key"], p["string"], p["fret"]) for p in report["sounding_positions"]] == [
            (59, 2, 0),
            (64, 1, 0),
        ]
        if manual:
            assert report["sounding_positions"][1]["finger"] == 1
        c.frame(45)
        assert c.frame_reports()["notes"]["sounding_positions"] == []


def test_capo_and_manual_override(named):
    pin = write_notes(named, [interval(key=66)])
    settings = dict(
        notes_sha256=pin["sha256"], tuning=[64, 59], capo=2, positions=[dict(note_index=0, string=2, fret=5)]
    )
    with closing(Compositor(project_with(named, pin, "guitar-3d", instrument={"fingering": settings}))) as c:
        c.frame(18)
        report = c.frame_reports()["notes"]
        assert report["sounding_positions"][0]["string"] == 2
        assert report["sounding_positions"][0]["fret"] == 5


def test_invalid_positions_fail_instead_of_displaying_invented_notes(named):
    pin = write_notes(named, [interval(key=12)])
    with pytest.raises(ValueError, match="no string/fret"):
        Compositor(project_with(named, pin, "guitar-3d"))

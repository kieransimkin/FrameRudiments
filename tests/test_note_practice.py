"""Native teaching/rhythm views: byte-stable seeking, authored data and boundary semantics."""

from contextlib import closing
from copy import deepcopy

import pytest

from framerudiments import Compositor, Project
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


@pytest.mark.parametrize("labels", [True, False])
def test_vocal_target_and_causal_separate_take(named, labels):
    pin = write_notes(
        named,
        [
            interval(start=0.25, end=0.75, release_seconds=0.4),
            interval(start=1, end=1.4),
        ],
    )
    take = write_notes(named, [interval(key=61, start=0.5, end=0.65)], "take.json")
    vocal = dict(
        notes_sha256=pin["sha256"],
        performance=take,
        syllables=[dict(note_index=0, text="Lead", accent=True), dict(note_index=1, text="On")],
    )
    project = project_with(named, pin, "vocal-guide", labels=labels, vocal=vocal)
    with closing(Compositor(project, layer_cache=False)) as owner:
        early = owner.frame(29)[0].tobytes()
        report = owner.frame_reports()["notes"]
        assert report["current_syllables"] == ["Lead"]
        assert report["active_keys"] == [] and report["target_sounding_keys"] == [60]
        assert report["performance_keys"] == []
        owner.frame(30)
        assert owner.frame_reports()["notes"]["performance_keys"] == [61]
        owner.frame(39)
        assert owner.frame_reports()["notes"]["performance_keys"] == []
        owner.frame(45)
        assert owner.frame_reports()["notes"]["current_syllables"] == []
        owner.frame(60)
        assert owner.frame_reports()["notes"]["current_syllables"] == ["On"]
        assert owner.frame(29)[0].tobytes() == early
    # A future comparison trace does not draw pixels before its note-on.
    # Use the same target range and avoid the optional text legend for this comparison.
    without = project_with(
        named,
        pin,
        "vocal-guide",
        labels=False,
        vocal={
            **vocal,
            "performance": write_notes(named, [interval(key=61, start=1.5, end=1.75)], "later.json"),
        },
    )
    with (
        closing(Compositor(without, layer_cache=False)) as other,
        closing(
            Compositor(project_with(named, pin, "vocal-guide", labels=False, vocal=vocal), layer_cache=False)
        ) as owner,
    ):
        assert other.frame(29)[0].tobytes() == owner.frame(29)[0].tobytes()
        assert other.frame(33)[0].tobytes() != owner.frame(33)[0].tobytes()


def test_vocal_take_must_share_programme_and_byte_pin(named):
    pin = write_notes(named)
    other = deepcopy(named.data)
    other["audio"]["repeats"] = 1
    take = write_notes(Project(other, named.base), name="take.json")
    for reference, error in [
        (take, "programme source identity"),
        ({**take, "sha256": "0" * 64}, "hash mismatch"),
    ]:
        project = project_with(named, pin, "vocal-guide", vocal={"performance": reference})
        with pytest.raises(ValueError, match=error):
            Compositor(project)


@pytest.mark.parametrize("scroll", ["up", "down"])
def test_rhythm_receptors_taps_chords_and_release_not_pedal(source, scroll):
    pin = write_notes(
        source,
        [
            interval(key=60, start=0.25, end=0.25),  # tap without an interval
            interval(key=62, start=0.25, end=0.9, release_seconds=0.5),
        ],
    )
    rhythm = dict(
        scroll=scroll,
        flash_seconds=0.1,
        lanes=[dict(direction="left", keys=[60]), dict(direction="up", keys=[62])],
    )
    project = project_with(source, pin, "rhythm-receptors", labels=False, rhythm=rhythm)
    with closing(Compositor(project, layer_cache=False)) as owner:
        preview = owner.frame(14)[0].tobytes()
        assert owner.frame_reports()["notes"]["flash_lanes"] == []
        hit = owner.frame(15)[0].tobytes()
        report = owner.frame_reports()["notes"]
        assert hit != preview and report["flash_lanes"] == [0, 1] and report["active_lanes"] == [1]
        owner.frame(24)
        assert owner.frame_reports()["notes"]["flash_lanes"] == []
        owner.frame(30)
        report = owner.frame_reports()["notes"]
        assert report["sounding_keys"] == [62] and report["active_lanes"] == []
        assert owner.frame(14)[0].tobytes() == preview


def test_keyboard_assigned_hands_and_fingering_follow_occurrences(named):
    pin = write_notes(
        named,
        [
            interval(key=48, start=0.25, end=0.75, track=1),
            interval(key=60, start=0.25, end=0.75, track=2),
            interval(key=60, start=1, end=1.5, track=2),
        ],
    )
    settings = dict(
        notes_sha256=pin["sha256"],
        parts=[dict(hand="left", tracks=[1]), dict(hand="right", tracks=[2])],
        fingers=[dict(note_index=1, finger=1), dict(note_index=2, finger=3)],
    )
    project = project_with(named, pin, "keyboard-practice", note_range=[45, 65], practice=settings)
    with closing(Compositor(project, layer_cache=False)) as owner:
        first = owner.frame(15)[0].tobytes()
        report = owner.frame_reports()["notes"]
        assert report["hands"] == {"left": [48], "right": [60]}
        assert report["active_fingers"] == [dict(key=60, hand="right", finger=1)]
        owner.frame(60)
        assert owner.frame_reports()["notes"]["active_fingers"] == [dict(key=60, hand="right", finger=3)]
        assert owner.frame(15)[0].tobytes() == first


@pytest.mark.parametrize(
    ("view", "settings", "error"),
    [
        (
            "vocal-guide",
            {"vocal": {"notes_sha256": 4, "syllables": [{"note_index": 0, "text": "x"}]}},
            "notes_sha256",
        ),
        (
            "vocal-guide",
            {
                "vocal": {
                    "notes_sha256": "PIN",
                    "syllables": [{"note_index": 0, "text": "x"}, {"note_index": 0, "text": "y"}],
                }
            },
            "bounded occurrence",
        ),
        (
            "rhythm-receptors",
            {"rhythm": {"lanes": [{"keys": [60], "direction": "left"}, {"keys": [60], "direction": "up"}]}},
            "multiple lanes",
        ),
        (
            "rhythm-receptors",
            {"rhythm": {"lanes": [{"keys": [61], "direction": "left"}, {"keys": [62], "direction": "up"}]}},
            "explicit lane",
        ),
        ("keyboard-practice", {"practice": {"parts": [{"hand": "left", "tracks": [1]}]}}, "needs a hand"),
        (
            "keyboard-practice",
            {
                "practice": {
                    "parts": [{"hand": "right", "tracks": [0]}],
                    "notes_sha256": "PIN",
                    "fingers": [{"note_index": 0, "finger": 6}],
                }
            },
            "Keyboard finger",
        ),
    ],
)
def test_new_note_view_rejects_invalid_authorship(source, view, settings, error):
    pin = write_notes(source)
    settings = deepcopy(settings)
    cfg = next(iter(settings.values()))
    if cfg.get("notes_sha256") == "PIN":
        cfg["notes_sha256"] = pin["sha256"]
    with pytest.raises(ValueError, match=error):
        Compositor(project_with(source, pin, view, labels=False, **settings))


@pytest.mark.parametrize(
    ("view", "settings"),
    [
        ("vocal-guide", {}),
        (
            "rhythm-receptors",
            {"rhythm": {"lanes": [{"keys": [60], "direction": "left"}, {"keys": [61], "direction": "up"}]}},
        ),
        ("keyboard-practice", {"practice": {"parts": [{"hand": "left", "tracks": [0]}]}}),
    ],
)
def test_tiny_native_practice_views(named, view, settings):
    pin = write_notes(named)
    project = project_with(named, pin, view, **settings)
    project.data["layers"][0]["bounds"] = [0, 0, 1, 1]
    with closing(Compositor(Project(project.data, project.base))) as owner:
        owner.frame(15)
        assert owner.frame_reports()["notes"]["view"] == view

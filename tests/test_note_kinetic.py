"""Kinetic sculpture must be analytical, pinned to attacks and seekable."""

from contextlib import closing
import pytest

from framerudiments import Compositor
from framerudiments.note_kinetic import Target, marble_path
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


@pytest.mark.parametrize("travel,radius", [(0.08, 0.14), (0.48, 0.17), (2, 0.10)])
def test_world_path_touches_exact_target(travel, radius):
    t = Target("bells", 64, 2.1, -0.9, 0.32, 0.2)
    assert marble_path(t, 0, travel, 0.32, 1.13, radius, 1) == (t.x, t.top + radius, t.z)
    for phase in [-0.99, -0.5, -0.1]:
        assert marble_path(t, travel * phase, travel, 0.32, 1.13, radius, -1)[1] > t.top + radius
    assert marble_path(t, -travel - 0.01, travel, 0.32, 1.13, radius, 1) is None
    assert marble_path(t, 0.32, travel, 0.32, 1.13, radius, 1) is None


@pytest.mark.parametrize("camera", ["fixed", "orbit"])
def test_polyphonic_zero_duration_and_seek(named, camera):
    pin = write_notes(
        named,
        [
            interval(key=62, start=0.25, end=0.25, track=1),
            interval(key=64, start=0.25, end=0.5, track=2),
            interval(key=36, start=0.25, end=0.3, track=3, channel=10),
            interval(key=62, start=0.375, end=0.374 + 0.01, track=1),
        ],
    )
    cfg = project_with(
        named, pin, "kinetic-instrument", kinetic={"camera": camera, "track_instruments": {"2": "strings"}}
    )
    with closing(Compositor(cfg, layer_cache=False)) as c:
        c.frame(14)
        pre = c.frame_reports()["notes"]
        assert pre["incoming_marbles"] == 4 and pre["ringing_strikes"] == []
        at = c.frame(15)[0].tobytes()
        report = c.frame_reports()["notes"]
        assert report["bouncing_marbles"] == 3
        assert {r["bank"] for r in report["ringing_strikes"]} == {"bells", "strings", "drums"}
        assert {r["impact_seconds"] for r in report["ringing_strikes"]} == {0.25}
        assert report["marble_pixel_writes"] > 0
        c.frame(23)  # .375 is between encoded frames 22 and 23.
        hits = c.frame_reports()["notes"]["ringing_strikes"]
        assert any(r["impact_seconds"] == 0.375 for r in hits)
        assert c.frame(15)[0].tobytes() == at


@pytest.mark.parametrize(
    "settings,match",
    [
        ({"track_instruments": {"02": "bells"}}, "canonical"),
        ({"camera": "fixed", "orbit_seconds": 3}, "orbit timing"),
        ({"travel_seconds": False}, "finite"),
    ],
)
def test_explicit_settings_validation(named, settings, match):
    pin = write_notes(named)
    with pytest.raises(ValueError, match=match):
        Compositor(project_with(named, pin, "kinetic-instrument", kinetic=settings))

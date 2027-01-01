"""Approved analytic timing regression without media, models, or native assets."""

import pytest

from framerudiments.eased_fast_zoom import EasedFastDepthCurve, EASED_TWO_BEAT, LEGACY_FAST
from framerudiments.smooth_fast_pan import PROFILE
from framerudiments.raster_overscan_zoom import (
    fast_zoom_clock,
    plan_overscan_branch,
    fast_zoom_pose,
    prepare_camera_exposure,
)
from framerudiments.musical_timing import MusicalTiming
from framerudiments.timeline import BeatClock
from framerudiments.raster_pan_atlas import Rect


@pytest.mark.parametrize(
    "bpm,fps,expected", [(142, 60, (0, 51, 51, 101)), (150, 60, (0, 48, 48, 96)), (120, 30, (0, 30, 30, 60))]
)
def test_default_clock_and_sharp_endpoints(bpm, fps, expected):
    timing = MusicalTiming(BeatClock(bpm=bpm), fps)
    clock = fast_zoom_clock(fps=fps, timing=timing)
    assert clock["recipe_profile"] == PROFILE
    assert tuple(clock[k] for k in ("first_frame", "apex_frame", "hold_end_frame", "last_frame")) == expected
    p = plan_overscan_branch(1, Rect(0, 0, 1, 1), (32, 32), 3)

    def pose(t):
        return fast_zoom_pose(p, clock, t, aspect=1)

    proof = prepare_camera_exposure(p, pose, **clock)
    assert len(proof.frames) == expected[-1] + 1
    assert all(len(proof.frames[i].samples) == 1 for i in (0, expected[1], expected[-1]))
    assert pose(0) == pose(expected[-1])
    assert pose(expected[1]).zoom == 8


def test_analytic_approved_curve_and_continuity():
    c = EasedFastDepthCurve(17, 51, 60, (12, 14))
    assert c.ramp == 7
    assert c.depth(1) == pytest.approx(0.0076145729221683695, abs=1e-13)
    assert 17 - c.depth(50) == pytest.approx(0.007614572922165053, abs=1e-13)
    rows = [c.depth(k if k <= 51 else 51 * (101 - k) / 50) for k in range(102)]
    assert max(abs(y - x) for x, y in zip(rows, rows[1:])) == pytest.approx(0.46741014799154534, abs=1e-13)
    assert rows[0] == rows[-1] == 0 and rows[51] == 17 and rows[50] < 17 and rows[52] < 17
    eps = 0.001
    assert c.depth(eps) / eps < 1e-6
    assert (17 - c.depth(51 - eps)) / eps < 1e-6
    for t in (7.0, 44.0):
        left = (c.depth(t) - c.depth(t - eps)) / eps
        right = (c.depth(t + eps) - c.depth(t)) / eps
        assert left == pytest.approx(right, abs=1e-6)
    # Added time mass slows actual panning relative to equivalent cruise depth.
    assert c.depth_mass(13) - c.depth_mass(12) > c.depth_mass(11) - c.depth_mass(10)
    assert abs(c.depth(1.5) - 0.5 * (c.depth(1) + c.depth(2))) > 0.001
    with pytest.raises(ValueError, match="Pan allocation"):
        EasedFastDepthCurve(3, 6, 60, (0, 1))


def test_explicit_old_profile_and_unknown_tempo_not_reinterpreted():
    clock = fast_zoom_clock()
    assert "recipe_profile" not in clock
    assert clock["last_frame"] == 252
    timing = MusicalTiming(BeatClock(bpm=142), 60)
    legacy = fast_zoom_clock(timing=timing, recipe_profile=LEGACY_FAST)
    assert "recipe_profile" not in legacy
    assert legacy["hold_end_frame"] > legacy["apex_frame"]
    authored = fast_zoom_clock(timing=timing, push_duration={"beats": 4})
    assert authored == legacy
    with pytest.raises(ValueError, match="known tempo"):
        fast_zoom_clock(recipe_profile=EASED_TWO_BEAT)

"""Synthetic content target selection and exact full-field camera constraints."""

import math
import numpy as np
from PIL import Image
import pytest
from framerudiments.raster_pan_atlas import Rect
from framerudiments.raster_overscan_zoom import fast_zoom_clock, CameraPose
from framerudiments.detail_following_zoom import (
    choose_detail_target,
    extract_reviewed_target,
    plan_detail_following,
    detail_following_pose,
    prepare_detail_following_camera,
    open_detail_following_compositor,
)


def field(size, *, side=True):
    w, h = size
    yy, xx = np.indices((2 * h, 2 * w))
    a = np.full((2 * h, 2 * w, 3), 12, np.uint8)
    mask = (xx >= int(1.55 * w)) if side else np.ones_like(xx, dtype=bool)
    for k in range(3):
        a[..., k][mask] = (50 + 120 * ((xx // (3 + k) + yy // (2 + k)) % 2))[mask]
    return Image.fromarray(a)


@pytest.mark.parametrize("size", [(160, 96), (96, 160)])
def test_low_detail_center_proposes_supported_target_and_lock(size):
    w, h = size
    with field(size) as im:
        a = choose_detail_target(im, size)
        assert a == choose_detail_target(im, size)
        assert a.reason == "low_detail_target_shift_proposed"
        assert a.selected_crop[0] > a.original_crop[0]
        assert a.selected_metrics["score"] > a.original_metrics["score"]
        with extract_reviewed_target(im, a) as crop:
            assert crop.size == size
        locked = choose_detail_target(im, size, target_locked=True)
        assert locked.selected_crop == locked.original_crop
        authored = choose_detail_target(im, size, authored_crop=(0, 0, w, h))
        assert authored.selected_crop == (0, 0, w, h)
        with Image.new("RGB", im.size) as different, pytest.raises(ValueError, match="changed"):
            extract_reviewed_target(different, a)
    with field(size, side=False) as detailed:
        a = choose_detail_target(detailed, size)
        assert a.selected_crop == a.original_crop
    with Image.new("RGB", (2 * w, 2 * h)) as blank:
        a = choose_detail_target(blank, size)
        assert a.reason == "no_supported_improvement"


def test_exact_registered_panned_child_and_beat_clock_push_pull():
    size = (160, 96)
    w, h = size
    root_bounds = Rect(0, 0, 1, h / w)
    with field(size) as a, field(size, side=False) as b:
        first = choose_detail_target(a, size, authored_crop=(w - 6, h // 4, 2 * w - 6, h // 4 + h))
        second = choose_detail_target(b, size, target_locked=True)
        plan = plan_detail_following(1, root_bounds, size, (first, second))
        assert plan.depths[2].full_bounds == plan.depths[1].nominal_bounds
        assert first.anchor[0] == (w - 6) / w
        clock = fast_zoom_clock(fps=60)
        start = detail_following_pose(plan, clock, clock["first_frame"], aspect=w / h)
        end = detail_following_pose(plan, clock, clock["last_frame"], aspect=w / h)
        assert start == end
        peak = detail_following_pose(plan, clock, clock["apex_frame"], aspect=w / h)
        assert math.isclose(peak.view.x0, plan.depths[-1].nominal_bounds.x0)
        assert detail_following_pose(plan, clock, clock["hold_end_frame"], aspect=w / h) == peak
        # Same normalized time on equal default legs traverses exact reverse route.
        for i in range(0, 121, 10):
            p = detail_following_pose(plan, clock, i, aspect=w / h)
            q = detail_following_pose(plan, clock, clock["last_frame"] - i, aspect=w / h)
            assert p == q
        proof = prepare_detail_following_camera(plan, (w // 2, h // 2), fps=60, handoff_zoom=1.0)
        assert len(proof.frames) == 253
        from framerudiments.musical_timing import MusicalTiming
        from framerudiments.timeline import BeatClock

        timing = MusicalTiming(BeatClock(bpm=150), 60)
        musical = prepare_detail_following_camera(
            plan, (w // 2, h // 2), fps=60, timing=timing, handoff_zoom=1.0, recipe_profile="raised-cosine-2beat-v1"
        )
        assert len(musical.frames) == 97

        # Unknown-tempo fallback above; authored clock/pose is explicitly preserved.
        fixed = CameraPose(root_bounds, 1)
        assert detail_following_pose(plan, clock, 99, aspect=w / h, authored_pose=lambda _: fixed) == fixed
        with pytest.raises(ValueError, match="coverage|viewport"):
            prepare_detail_following_camera(
                plan, (w // 2, h // 2), fps=60, authored_pose=lambda _: CameraPose(Rect(10, 10, 11, 11), 1)
            )
        with Image.new("RGB", size, (12, 12, 12)) as root:
            compositor = open_detail_following_compositor(plan, [root, a, b], handoff_zoom=1.0)
            native_proof = compositor.prepare_fast_camera((w // 2, h // 2), fps=60)
            assert native_proof.manifest() == proof.manifest()
            drawn = compositor.draw(peak.view, (w, h), peak.zoom)
            assert drawn.shape == (h, w, 3)
            with Image.new("RGB", b.size) as changed, pytest.raises(ValueError, match="changed"):
                open_detail_following_compositor(plan, [root, a, changed])

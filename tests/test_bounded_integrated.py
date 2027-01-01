"""Model-free bounded Coral comparison and exact immutable raw resume."""

import numpy as np
import pytest
from PIL import Image
from framerudiments.raster_pan_atlas import Rect
from framerudiments.raster_overscan_zoom import plan_overscan_branch
from framerudiments.detail_following_zoom import choose_detail_target, plan_detail_following
from framerudiments.integrated_full_field import integrate_full_fields, IntegratedFullFieldCompositor
from framerudiments.bounded_integrated import (
    prepare_bounded_integrated_display,
    forward,
    backward,
    resize_strip,
    bounded_display_budget,
    sha,
)
from framerudiments.musical_timing import MusicalTiming
from framerudiments.timeline import BeatClock


@pytest.mark.parametrize("size,panned", [((128, 72), False), ((130, 74), True), ((131, 77), True)])
def test_stripe_oracle(size, panned):
    w, h = size
    rng = np.random.default_rng(19)
    images = [Image.fromarray(rng.integers(0, 256, (h, w, 3), np.uint8))] + [
        Image.fromarray(rng.integers(0, 256, (2 * h, 2 * w, 3), np.uint8)) for _ in range(3)
    ]
    bounds = Rect(0, 0, 1, h / w)
    if panned:
        crops = [
            (w // 2 + 7, h // 2 - 5, w // 2 + 7 + w, h // 2 - 5 + h),
            (w // 2 - 8, h // 2 + 4, w // 2 - 8 + w, h // 2 + 4 + h),
            (w // 2, h // 2, 3 * w // 2, 3 * h // 2),
        ]
        if w % 2 or h % 2:
            from framerudiments.raster_overscan_zoom import OverscanDepth
            from framerudiments.detail_following_zoom import PannedOverscanPlan

            ds = [OverscanDepth(0, 1, bounds, bounds, size, (0, 0, w, h))]
            for i, crop in enumerate(crops, 1):
                box = ds[-1].nominal_bounds
                x, y, X, Y = crop
                nom = Rect(
                    box.x0 + box.width * x / (2 * w),
                    box.y0 + box.height * y / (2 * h),
                    box.x0 + box.width * X / (2 * w),
                    box.y0 + box.height * Y / (2 * h),
                )
                ds.append(OverscanDepth(i, 2**i, nom, box, (2 * w, 2 * h), crop))
            plan = PannedOverscanPlan(tuple(ds), ())
        else:
            decisions = [
                choose_detail_target(im, size, authored_crop=crop)
                for im, crop in zip(images[1:], crops, strict=True)
            ]
            plan = plan_detail_following(1, bounds, size, decisions)
    else:
        plan = plan_overscan_branch(1, bounds, size, 3)
    expected = integrate_full_fields(plan, images)
    before = [im.tobytes() for im in images]
    for stripe in (7, 16, 32):
        f = [np.asarray(images[0]).copy()]
        for i, d in enumerate(plan.depths[1:], 1):
            dest = np.empty_like(np.asarray(images[i]))
            forward(f[-1], images[i], plan.depths[i - 1].nominal_crop, d.nominal_crop, dest, stripe)
            exact = np.asarray(
                Image.fromarray(f[-1]).resize(
                    d.output_size, Image.Resampling.LANCZOS, box=plan.depths[i - 1].nominal_crop
                )
            )
            strips = np.concatenate(
                [
                    resize_strip(
                        f[-1], plan.depths[i - 1].nominal_crop, d.output_size, y, min(2 * h, y + stripe)
                    )
                    for y in range(0, 2 * h, stripe)
                ]
            )
            np.testing.assert_array_equal(exact, strips)
            f.append(dest)
        for i in range(len(f) - 2, 0, -1):
            dest = np.empty_like(f[i])
            backward(f[i], f[i + 1], plan.depths[i].nominal_crop, dest, stripe)
            f[i] = dest
        for a, b in zip(f, expected, strict=True):
            assert np.max(np.abs(a.astype(np.int16) - np.asarray(b).astype(np.int16))) <= 1
    assert [im.tobytes() for im in images] == before
    for im in images + expected:
        im.close()


def test_disk_resume_streaming_actual_camera_and_legacy(tmp_path):
    w, h = 128, 72
    rng = np.random.default_rng(4)
    images = [Image.fromarray(rng.integers(0, 256, (h, w, 3), np.uint8))] + [
        Image.fromarray(rng.integers(0, 256, (2 * h, 2 * w, 3), np.uint8)) for _ in range(3)
    ]
    bounds = Rect(0, 0.21875, 1, 0.78125)
    crops = [
        (w // 2 + 8, h // 2 - 4, 3 * w // 2 + 8, 3 * h // 2 - 4),
        (w // 2 - 5, h // 2 + 3, 3 * w // 2 - 5, 3 * h // 2 + 3),
        (w // 2, h // 2, 3 * w // 2, 3 * h // 2),
    ]
    plan = plan_detail_following(
        1,
        bounds,
        (w, h),
        [
            choose_detail_target(im, (w, h), authored_crop=crop)
            for im, crop in zip(images[1:], crops, strict=True)
        ],
    )
    paths = []
    for i, im in enumerate(images):
        p = tmp_path / f"source{i}.png"
        im.save(p)
        paths.append(p)
    pins = [sha(p) for p in paths]
    ws = tmp_path / "raw"
    budget = bounded_display_budget(plan, stripe=7)
    options = dict(
        guard=lambda: None,
        max_display_bytes=budget["required_disk_bytes"] + 1024,
        max_working_bytes=budget["required_working_bytes"] + 1024,
        stripe=7,
        handoff_zoom=1.0,
    )
    c = prepare_bounded_integrated_display(plan, paths, pins, ws, **options)
    stamps = {p: p.stat().st_mtime_ns for p in ws.iterdir()}
    prepare_bounded_integrated_display(plan, paths, pins, ws, **options)
    assert stamps == {p: p.stat().st_mtime_ns for p in ws.iterdir()}
    timing = MusicalTiming(BeatClock(bpm=142), 60)
    a = c.prepare_fast_camera((w // 2, h // 2), timing=timing, recipe_profile="raised-cosine-2beat-v1")
    assert len(a.frames) == 102 and sum(len(f.samples) for f in a.frames) == 920
    assert a.recipe_profile == "raised-cosine-2beat-v1"
    m = IntegratedFullFieldCompositor(plan, images, handoff_zoom=1.0)
    q = m.prepare_fast_camera((w // 2, h // 2), timing=timing, recipe_profile="raised-cosine-2beat-v1")
    assert a.manifest() == q.manifest()
    for k in (0, 1, 8, 17, 31, 50, 51, 52, 66, 79, 100, 101):
        with c.frame(a, k, (w, h)) as actual:
            # Independently reproduce approved linear weighted RGB, not merely
            # comparing two implementations sharing an exposure-mode mistake.
            manual = np.zeros((h, w, 3), np.float32)
            for sample in q.frames[k].samples:
                manual += sample.weight * m.draw(sample.pose.view, (w, h), sample.pose.zoom)
            ref = np.uint8(np.rint(np.clip(manual, 0, 255)))
            np.testing.assert_array_equal(
                ref, np.uint8(np.rint(np.clip(m._render_frame(q, k, (w, h)), 0, 255)))
            )
            assert np.max(np.abs(np.asarray(actual).astype(np.int16) - ref.astype(np.int16))) <= 2
    with c.frame(a, 0, (w, h)) as first, c.frame(a, 101, (w, h)) as last:
        assert first.tobytes() == last.tobytes()
    legacy = m.prepare_fast_camera((w // 2, h // 2))
    assert legacy.recipe_profile is None and len(legacy.frames) == 253
    # Failed source rebind and unmatched stage never overwrite.
    with pytest.raises(ValueError, match="source identity"):
        prepare_bounded_integrated_display(plan, paths, ["a" * 64] + pins[1:], ws, **options)
    with pytest.raises(ValueError, match="budget"):
        prepare_bounded_integrated_display(
            plan, paths, pins, tmp_path / "tiny", **{**options, "max_display_bytes": 1}
        )
    (ws / "forward-01.partial.rgb").write_bytes(b"partial")
    with pytest.raises(ValueError, match="pending"):
        prepare_bounded_integrated_display(plan, paths, pins, ws, **options)
    assert [sha(p) for p in paths] == pins
    for im in images:
        im.close()

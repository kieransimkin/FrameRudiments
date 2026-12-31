"""Model-free temporal QA controls; not a production calibration."""

import hashlib
import unittest
from unittest import skipUnless
import importlib.util
import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import Rect
from framerudiments.raster_overscan_zoom import (
    CameraPose,
    OverscanCompositor,
    camera_viewport,
    plan_overscan_branch,
)
from framerudiments.temporal_transition import (
    TemporalPolicy,
    compensated_difference,
    frame_difference,
    evaluate_clean_camera,
    clean_compositor_draw,
)


def policy(size=(384, 216)):
    return TemporalPolicy(
        size,
        (16, 12),
        (12, 12),
        (3, 8, 14),
        (1, 4, 8),
        (0.5, 1, 2),
        hashlib.sha256(b"synthetic fixture only").hexdigest(),
    )


def fixture():
    a = np.zeros((216, 384, 3), np.float32)
    a[:] = [36, 82, 115]
    a[35:181, 95:290] = [10, 25, 35]
    a[65:145, 145:235] = [100, 145, 210]
    return a


@skipUnless(importlib.util.find_spec("cv2"), "existing optional motion_flow runtime required")
class TemporalTests(unittest.TestCase):
    def test_abrupt_patch_translation_switch_and_actual_camera_translation(self):
        import cv2

        a = fixture()
        p = policy()
        pose = CameraPose(Rect(0, 0, 1, 216 / 384), 1.0)
        patch = a.copy()
        patch[70:118, 110:170] = 255
        shift = np.roll(a, 30, axis=1)
        switch = np.full_like(a, 240)
        self.assertEqual(frame_difference(a, a, p), (0.0, 0.0, 0.0))
        for b in (patch, shift, switch):
            self.assertTrue(
                any(v > limit for v, limit in zip(frame_difference(a, b, p), p.same_view_absolute, strict=True))
            )
        # A physically known horizontal pan is compensated; the same content
        # jump without the corresponding camera movement must fail.
        tx = 5
        warped = cv2.warpAffine(
            a,
            np.array([[1, 0, tx], [0, 1, 0]], np.float32),
            (384, 216),
            flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
        )
        pan = CameraPose(Rect(tx / 384, 0, 1 + tx / 384, 216 / 384), 1.0)
        self.assertEqual(compensated_difference(a, warped, pose, pan, p), (0.0, 0.0, 0.0))
        self.assertGreater(compensated_difference(a, shift, pose, pose, p)[2], p.motion_absolute[2])
        with self.assertRaisesRegex(ValueError, "actual prior camera sample support"):
            compensated_difference(a, warped, pose, CameraPose(Rect(0.2, 0, 1.2, 216 / 384), 1.0), p)

    def test_partial_and_boundary_same_view_change(self):
        p = policy()
        base = fixture()
        poses = [(i, CameraPose(Rect(0, 0, 1, 216 / 384), 2 ** (0.92 + 0.04 * i))) for i in range(5)]

        def stable(pose, contribution):
            return base

        r = evaluate_clean_camera(poses, stable, p, complete_camera=True)
        self.assertTrue(r["complete_camera_temporal_pass"])
        self.assertEqual(len(r["boundary_excess"]), 1)
        partial = evaluate_clean_camera(poses[:3], stable, p, complete_camera=False)
        self.assertTrue(partial["partial_prefix_only"])
        self.assertFalse(partial["complete_camera_temporal_pass"])
        self.assertTrue(partial["unassessed_boundary_frames"])

        def changed(pose, contribution):
            return base if contribution < 2 else np.full_like(base, 220)

        r = evaluate_clean_camera(poses, changed, p, complete_camera=True)
        self.assertFalse(r["measured_pass"])
        self.assertFalse(r["complete_camera_temporal_pass"])

    def test_actual_strict_compositor_two_arbitrary_aspects(self):
        for size in ((96, 64), (64, 96)):
            w, h = size
            bw, bh = w / max(size), h / max(size)
            bounds = Rect(0.0, 0.0, bw, bh)
            p = TemporalPolicy((w, h), (8, 8), (8, 8), (4, 12, 20), (2, 8, 12), (0.8, 2, 4), "a" * 64)
            plan = plan_overscan_branch(1, bounds, size, 2)
            a = Image.new("RGB", size, (26, 90, 100))
            b = Image.new("RGB", (2 * w, 2 * h), (26, 90, 100))
            c = b.copy()
            comp = OverscanCompositor(plan, [a, b, c])
            draw = clean_compositor_draw(comp, p, supersample=2)
            cx, cy = bw / 2, bh / 2
            poses = [
                (i, CameraPose(camera_viewport((cx, cy), z / min(1, bw, bh), aspect=w / h), z))
                for i, z in enumerate((1.9, 1.95, 2.0, 2.04, 2.08))
            ]
            # Native geometry must be wholly inside actual normalized source.
            r = evaluate_clean_camera(poses, draw, p, complete_camera=True)
            self.assertTrue(r["complete_camera_temporal_pass"])
            a.close()
            b.close()
            c.close()


if __name__ == "__main__":
    unittest.main()

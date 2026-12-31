"""Model-free arbitrary ratio/target coverage and actual native density controls."""

import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
from framerudiments.adaptive_zoom import plan_adaptive_branch, AdaptiveCompositor, adaptive_view
from framerudiments.raster_pan_atlas import Rect


class Adaptive(unittest.TestCase):
    def test_two_aspects_targets_and_full_fractional_exposure(self):
        for size, anchor in [((96, 64), (0.27, 0.63)), ((64, 96), (0.74, 0.24))]:
            w, h = size
            root = Rect(0, 0, w / max(size), h / max(size))
            plan = plan_adaptive_branch(1.0, root, size, [0.5, 0.75, 1.0, 1.5, 2.0], anchor=anchor)
            images = []
            for i in range(len(plan.depths)):
                a = np.zeros((2 * h, 2 * w, 3), np.uint8)
                a[:, :, 0] = np.arange(2 * w)[None, :] + i
                a[:, :, 1] = np.arange(2 * h)[:, None]
                images.append(Image.fromarray(a))
            comp = AdaptiveCompositor(plan, images)
            with (
                patch("framerudiments.raster_overscan_zoom.start"),
                patch("framerudiments.raster_overscan_zoom.generated_frame_array"),
                patch("framerudiments.raster_overscan_zoom.ProgressCue"),
            ):
                proof = comp.prepare_fast_camera((w // 2, h // 2))
                self.assertEqual(len(proof.frames), 253)
                for frame in proof.frames:
                    for s in frame.samples:
                        weights = plan.density(s.pose.view, s.pose.zoom, size)
                        self.assertAlmostEqual(sum(x[1] for x in weights), 1.0)
                        self.assertTrue(all(x[2] >= 1 - 1e-8 for x in weights))
                for i in (0, 60, 120, 132, 252):
                    self.assertEqual(
                        comp.render_fast_prepared(proof, i, (w // 2, h // 2)).shape, (h // 2, w // 2, 3)
                    )
            with self.assertRaisesRegex(ValueError, "complete viewport"):
                plan.weights(Rect(0.8, 0.8, 0.95, 0.95), 2**0.75)
            for image in images:
                image.close()

    def test_density_and_no_fake_oversampling(self):
        plan = plan_adaptive_branch(1, Rect(0, 0, 1, 1), (64, 64), [1.0, 2.0])
        pose = adaptive_view(plan, 3.95, 1.0)
        with self.assertRaisesRegex(ValueError, "native pixel density"):
            plan.density(pose.view, pose.zoom, (64, 64))
        with self.assertRaisesRegex(ValueError, "increasing"):
            plan_adaptive_branch(1, Rect(0, 0, 1, 1), (64, 64), [0.5, 0.5])


if __name__ == "__main__":
    unittest.main()

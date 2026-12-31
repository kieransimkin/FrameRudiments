"""Historical integrated full-field math oracle, native strict/default choices."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image
from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, _smootherstep
from framerudiments.raster_integrated_zoom import _radius
from framerudiments.raster_overscan_zoom import plan_overscan_branch
from framerudiments.integrated_full_field import integrate_full_fields, IntegratedFullFieldCompositor


def synthetic(plan):
    result = []
    for i, d in enumerate(plan.depths):
        w, h = d.output_size
        y, x = np.mgrid[:h, :w].astype(np.float32)
        a = (
            np.stack([40 + x * 0.7, 30 + y * 0.9, 75 + x * 0.4 + y * 0.5], -1)
            + 3 * i * np.sin(x * 0.4 + y * 0.7)[..., None]
        )
        result.append(Image.fromarray(np.uint8(np.rint(np.clip(a, 0, 255)))))
    return result


def oracle(plan, images, *, registered_targets=False):
    import cv2

    out = [im.copy() for im in images]
    for i, d in enumerate(plan.depths[1:], 1):
        parent, child = out[i - 1], out[i]
        size = child.size
        with parent.resize(size, Image.Resampling.LANCZOS, box=plan.depths[i - 1].nominal_crop) as ref:
            a = np.asarray(ref)
            delta = cv2.subtract(np.asarray(child), a, dtype=cv2.CV_32F)
            x0, y0, x1, y1 = d.nominal_crop
            anchor = (
                ((x0 + x1) / (2 * size[0]), (y0 + y1) / (2 * size[1])) if registered_targets else (0.5, 0.5)
            )
            radius = _radius(size, anchor)
            fine = 1 - _smootherstep((radius - 0.48) / (0.995 - 0.48))
            broad = 1 - _smootherstep((radius - 0.22) / (0.93 - 0.22))
            small = tuple(min(n, max(32, n // 28)) for n in size)
            low = cv2.resize(
                cv2.resize(delta, small, interpolation=cv2.INTER_AREA), size, interpolation=cv2.INTER_CUBIC
            )
            combined = delta * fine[..., None] + low * (broad - fine)[..., None]
            out[i] = Image.fromarray(np.uint8(np.rint(np.clip(a + combined, 0, 255))))
            child.close()
    for i in range(len(out) - 2, 0, -1):
        parent, child = out[i], out[i + 1]
        x, y, X, Y = plan.depths[i].nominal_crop
        with parent.resize(child.size, Image.Resampling.LANCZOS, box=(x, y, X, Y)) as ref:
            delta = cv2.subtract(np.asarray(child), np.asarray(ref), dtype=cv2.CV_32F)
        delta = cv2.GaussianBlur(delta, (7, 7), 0.78)
        down = cv2.warpAffine(
            delta,
            np.array([[2.0, 0.0, 0.5], [0.0, 2.0, 0.5]], np.float64),
            (X - x, Y - y),
            flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
            borderMode=cv2.BORDER_CONSTANT,
        )
        p = np.array(parent)
        p[y:Y, x:X] = np.uint8(np.rint(np.clip(p[y:Y, x:X] + down, 0, 255)))
        out[i] = Image.fromarray(p)
        parent.close()
    return out


@unittest.skipUnless(importlib.util.find_spec("cv2"), "existing optional OpenCV runtime required")
class IntegratedFullField(unittest.TestCase):
    def test_historical_static_math_oracle_arbitrary_aspects_and_default(self):
        for w, h in ((96, 64), (64, 96)):
            root = Rect(0, 0, w / max(w, h), h / max(w, h))
            plan = plan_overscan_branch(1, root, (w, h), 3)
            images = synthetic(plan)
            before = [im.tobytes() for im in images]
            actual = integrate_full_fields(plan, images)
            expected = oracle(plan, images)
            for a, b in zip(actual, expected, strict=True):
                np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            self.assertEqual([im.tobytes() for im in images], before)
            self.assertEqual(actual[0].tobytes(), before[0])
            self.assertNotEqual(actual[1].tobytes(), before[1])
            comp = AtlasCompositor.fast_zoom(plan, images, declared_final_zoom=32)
            self.assertIsInstance(comp, IntegratedFullFieldCompositor)
            strict = AtlasCompositor.fast_zoom(plan, images, compositor="strict")
            self.assertEqual(strict.plan, plan)
            for z in (1, 1.25, 1.5, 2, 3, 4, 6, 8):
                center = (root.width / 2, root.height / 2)
                width = root.width / z
                height = root.height / z
                view = Rect(
                    center[0] - width / 2,
                    center[1] - height / 2,
                    center[0] + width / 2,
                    center[1] + height / 2,
                )
                forward = comp.draw(view, (w, h), z)
                self.assertEqual(forward.shape, (h, w, 3))
                np.testing.assert_array_equal(forward, comp.draw(view, (w, h), z))
            for im in actual + expected + images:
                im.close()

    def test_panned_taper_tracks_own_registered_target_and_disk_matches(self):
        from framerudiments.detail_following_zoom import choose_detail_target, plan_detail_following
        from framerudiments.integrated_full_field import (
            prepare_integrated_display_workspace,
            IntegratedFieldPlan,
            _field_target_anchor,
        )
        import json

        size = (96, 64)
        root = Rect(0, 0, 1, 2 / 3)
        fixed = plan_overscan_branch(1, root, size, 2)
        images = synthetic(fixed)
        with tempfile.TemporaryDirectory() as d:
            ws = Path(d)
            decisions = [
                choose_detail_target(images[1], size, authored_crop=(88, 12, 184, 76)),
                choose_detail_target(images[2], size, authored_crop=(16, 54, 112, 118)),
            ]
            plan = plan_detail_following(1, root, size, decisions)
            self.assertEqual(_field_target_anchor(plan.depths[1]), (136 / 192, 44 / 128))
            self.assertEqual(_field_target_anchor(plan.depths[2]), (64 / 192, 86 / 128))
            before = [im.tobytes() for im in images]
            actual = integrate_full_fields(plan, images)
            expected = oracle(plan, images, registered_targets=True)
            old_center = oracle(plan, images)
            self.assertTrue(
                any(a.tobytes() != b.tobytes() for a, b in zip(actual[1:], old_center[1:], strict=True))
            )
            for a, b in zip(actual, expected, strict=True):
                np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            self.assertEqual(before, [im.tobytes() for im in images])
            self.assertEqual(actual[0].tobytes(), before[0])
            # All-centered panned plan must be pixel-identical to the historical fixed recipe.
            centered = plan_detail_following(
                1, root, size, [choose_detail_target(im, size, target_locked=True) for im in images[1:]]
            )
            centered_out = integrate_full_fields(centered, images)
            fixed_out = integrate_full_fields(fixed, images)
            self.assertEqual([a.tobytes() for a in centered_out], [a.tobytes() for a in fixed_out])
            paths = []
            for i, im in enumerate(images):
                f = ws / f"raw-{i}.png"
                im.save(f)
                paths.append(f)
            raw = [p.read_bytes() for p in paths]
            cache = ws / "display"
            with prepare_integrated_display_workspace(
                plan, paths, cache, max_display_bytes=16 * 1024**2
            ) as c:
                self.assertEqual(
                    c.plan.manifest()["display_profile"], "historic-parent-matched-registered-target-taper-v2"
                )
                proof = c.prepare_fast_camera((48, 32))
                self.assertEqual(len(proof.frames), 253)
                for i, a in enumerate(actual[1:], 1):
                    with Image.open(cache / f"display-{i:03d}.png") as b:
                        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
            # A legacy panned derivative cache cannot be silently reused under changed math.
            manifest = cache / "display.json"
            data = json.loads(manifest.read_text())
            data["intent"]["plan_sha256"] = IntegratedFieldPlan(plan, display_anchor=(0.5, 0.5)).sha256
            manifest.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "source/plan changed"):
                prepare_integrated_display_workspace(plan, paths, cache, max_display_bytes=16 * 1024**2)
            self.assertEqual(raw, [p.read_bytes() for p in paths])
            for im in images + actual + expected + old_center + centered_out + fixed_out:
                im.close()

    def test_bounded_disk_derivatives_and_immutable_root(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            plan = plan_overscan_branch(1, Rect(0, 0, 1, 0.75), (64, 48), 2)
            images = synthetic(plan)
            paths = []
            for i, im in enumerate(images):
                p = root / f"raw-{i}.png"
                im.save(p)
                paths.append(p)
            before = [p.read_bytes() for p in paths]
            ws = root / "display"
            with AtlasCompositor.fast_zoom(
                plan, paths, display_workspace=ws, max_display_bytes=16 * 1024**2
            ) as c:
                proof = c.prepare_fast_camera((32, 24))
                self.assertEqual(len(proof.frames), 253)
                with (
                    patch("framerudiments.raster_overscan_zoom.start"),
                    patch("framerudiments.raster_overscan_zoom.generated_frame_array"),
                    patch("framerudiments.raster_overscan_zoom.ProgressCue"),
                ):
                    for i in (0, 60, 120, 132, 252):
                        self.assertEqual(c.render_fast_prepared(proof, i, (32, 24)).shape, (24, 32, 3))
                        self.assertLessEqual(len(c.tiles.cache), 2)
            self.assertEqual(before, [p.read_bytes() for p in paths])
            self.assertFalse((ws / "display-000.png").exists())
            with AtlasCompositor.fast_zoom(
                plan, paths, display_workspace=ws, max_display_bytes=16 * 1024**2
            ) as c:
                self.assertTrue(c.plan.sha256)
            with self.assertRaisesRegex(ValueError, "disk preflight"):
                AtlasCompositor.fast_zoom(plan, paths, display_workspace=root / "small", max_display_bytes=1)
            for im in images:
                im.close()

    def test_reviewed_chain_default_display_derivative_and_source_mutation_hold(self):
        from test_semantic_pyramid import fixture
        from framerudiments.integrated_full_field import open_reviewed_integrated_pyramid

        with tempfile.TemporaryDirectory() as d:
            root, ws = fixture(Path(d), (64, 64))
            display = Path(d) / "integrated-display"
            with open_reviewed_integrated_pyramid(root, ws, display, max_display_bytes=16 * 1024**2) as c:
                proof = c.prepare_fast_camera((32, 32))
                self.assertEqual(len(proof.frames), 253)
            # Review/source mismatch is checked before any prepared display reuse.
            (ws / "depth-001" / "full.png").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                open_reviewed_integrated_pyramid(root, ws, display, max_display_bytes=16 * 1024**2)


if __name__ == "__main__":
    unittest.main()

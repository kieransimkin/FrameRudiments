"""Model-free consumer fixture tests. No native endpoint is qualified."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_semantic_pyramid import fixture, write

from framerudiments.semantic_keyframes import SCHEMA, open_reviewed_child_chain
from framerudiments.semantic_pyramid import sha


def chain(folder, size):
    root, ws = fixture(folder, size)
    dirs = []
    for d in sorted(ws.glob("depth-*")):
        prior = json.loads((d / "final.json").read_text())
        (d / "full.png").rename(d / "registered.png")
        (d / "nominal.png").rename(d / "registered-nominal.png")
        full = {**prior["full"], "file": "registered.png"}
        nominal = {**prior["nominal"], "file": "registered-nominal.png"}
        native = {
            "artifact_sha256": "a" * 64,
            "model_identity": "synthetic",
            "prompt_sha256": "b" * 64,
            "seed": 1,
            "safety_checker_present": True,
            "safety_flagged": False,
        }
        first = {
            "candidate_sha256": "a" * 64,
            "native_receipt_sha256": "c" * 64,
            "accepted": True,
            "recognizable_forms": ["synthetic distinct form"],
            "observation": "Synthetic fixture observation only.",
        }
        receipt = {
            "schema": SCHEMA,
            "geometry": prior["geometry"],
            "parent": prior["parent"],
            "registered": full,
            "registration": {
                "status": "registered_candidate_review_required",
                "registration": True,
                "native_full_geometry": True,
                "actual_coverage_fraction": 1,
                "geometry_motion": {"hard_pass": True},
                "output_size": prior["geometry"]["output_size"],
            },
            "candidate": {
                "file_sha256": "a" * 64,
                "native_receipt_sha256": "c" * 64,
                "native": native,
                "review": first,
            },
        }
        path = d / "registration.json"
        write(path, receipt)
        second = {
            "registration_sha256": sha(path),
            "registered_sha256": full["sha256"],
            "accepted": True,
            "motif_recognized": True,
            "registration_preserved": True,
            "observation": "Synthetic fixture post-registration observation.",
        }
        write(
            d / "registration.review.json",
            {
                "schema": SCHEMA,
                "status": "reviewed_full_registration",
                "registration_sha256": sha(path),
                "review": second,
                "nominal": nominal,
            },
        )
        dirs.append(d)
    return root, dirs


class KeyframeTests(unittest.TestCase):
    def test_reviewed_full_arbitrary_images(self):
        for size in ((64, 64), (64, 32)):
            with tempfile.TemporaryDirectory() as folder:
                root, dirs = chain(Path(folder), size)
                with (
                    patch("framerudiments.raster_overscan_zoom.start"),
                    patch("framerudiments.raster_overscan_zoom.generated_frame_array"),
                    patch("framerudiments.raster_overscan_zoom.ProgressCue"),
                ):
                    with open_reviewed_child_chain(root, dirs) as c:
                        proof = c.prepare_fast_camera((16, 8))
                        self.assertEqual(len(proof.frames), 253)
                        for i in (0, 60, 120, 132, 252):
                            self.assertEqual(
                                c.render_fast_prepared(proof, i, (16, 8)).shape,
                                (8, 16, 3),
                            )
                            self.assertLessEqual(len(c.tiles.cache), 2)

    def test_working_hold_changed_review_and_lineage(self):
        with tempfile.TemporaryDirectory() as folder:
            root, dirs = chain(Path(folder), (64, 64))
            with self.assertRaisesRegex(ValueError, "immediate parent"):
                open_reviewed_child_chain(root, dirs[1:])
            p = dirs[1] / "registration.review.json"
            orig = json.loads(p.read_text())
            write(p, {**orig, "status": "reviewed_working_registration"})
            with self.assertRaisesRegex(ValueError, "working-only"):
                open_reviewed_child_chain(root, dirs)
            write(p, {**orig, "review": {**orig["review"], "accepted": False}})
            with self.assertRaisesRegex(ValueError, "does not bind"):
                open_reviewed_child_chain(root, dirs)


if __name__ == "__main__":
    unittest.main()

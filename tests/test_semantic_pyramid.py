"""Model-free reviewed-chain fixtures, not native generation claims."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from framerudiments.raster_overscan_zoom import CameraPose, camera_viewport
from framerudiments.semantic_pyramid import (
    NATIVE_SCHEMA,
    PYRAMID_SCHEMA,
    digest,
    open_reviewed_pyramid,
    pixel,
    sha,
)


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def artifact(path, image):
    image.save(path)
    return {
        "file": path.name,
        "sha256": sha(path),
        "pixel_sha256": pixel(image),
        "size": list(image.size),
        "mode": "RGB",
    }


def fixture(folder, size):
    root = folder / "arbitrary.png"
    w, h = size
    image = np.full((h, w, 3), 90, np.uint8)
    image[:, :, 0] = np.arange(w)[None, :] * 2 + 24
    im = Image.fromarray(image)
    record = artifact(root, im)
    parent = {"file_sha256": record["sha256"], "pixel_sha256": record["pixel_sha256"]}
    root_rec = {**parent, "size": [w, h], "mode": "RGB"}
    ws = folder / "job"
    ws.mkdir()
    b = [0.0, 0.0, 1.0, h / w]
    z = 1
    rows = []
    layers = []
    for n in range(1, 4):
        d = ws / f"depth-{n:03d}"
        d.mkdir()
        tiles = d / "tiles"
        tiles.mkdir()
        x, y, bw, bh = b
        nominal = [x + bw / 4, y + bh / 4, bw / 2, bh / 2]
        g = {
            "parent_zoom": z,
            "zoom": z * 2,
            "parent_nominal_bounds": b,
            "full_bounds": b,
            "nominal_bounds": nominal,
            "nominal_size": [w, h],
            "output_size": [2 * w, 2 * h],
            "nominal_crop": [w // 2, h // 2, 3 * w // 2, 3 * h // 2],
        }
        opts = {
            "structure_prompt": f"synthetic motif {n}",
            "detail_prompt": "synthetic detail",
        }
        row = {"depth": n, "directory": d.name, "geometry": g, "options": opts}
        rows.append(row)
        plane = np.asarray(im.resize((2 * w, 2 * h))).copy()
        plane[:, :, 1] = np.clip(plane[:, :, 1].astype(np.int16) + n * 7, 0, 255).astype(np.uint8)
        full = Image.fromarray(plane)
        crop = full.crop(g["nominal_crop"])
        fr = artifact(d / "full.png", full)
        nr = artifact(d / "nominal.png", crop)
        native = {
            "geometry": g,
            "parent": parent,
            "options": opts,
            "tiles": [{"index": 0}],
        }
        write(d / "plan.json", native)
        st = {"synthetic": True}
        write(d / "structure.receipt.json", st)
        tr = {"plan_sha256": digest(native), "synthetic": True}
        write(tiles / "00000.receipt.json", tr)
        receipt = {
            "schema": NATIVE_SCHEMA,
            "status": "accepted",
            "geometry": g,
            "parent": parent,
            "plan_sha256": digest(native),
            "full": fr,
            "nominal": nr,
            "structure_receipt_sha256": digest(st),
            "tile_receipts_sha256": [digest(tr)],
            "completed_tiles": 1,
            "total_tiles": 1,
            "detail_qa": {"band_energy_fraction": 0.95, "region_rms": [1] * 16},
        }
        write(d / "final.json", receipt)
        final_hash = sha(d / "final.json")
        review = {
            "final_sha256": final_hash,
            "full_sha256": fr["sha256"],
            "nominal_sha256": nr["sha256"],
            "accepted": True,
            "motif_recognized": True,
            "registration_preserved": True,
            "observation": "Synthetic fixture approval only.",
        }
        write(d / "semantic-review.json", review)
        layers.append(
            {
                "depth": n,
                "directory": d.name,
                "geometry": g,
                "final_sha256": final_hash,
                "full": fr,
                "nominal": nr,
                "review_sha256": sha(d / "semantic-review.json"),
            }
        )
        parent = {"file_sha256": nr["sha256"], "pixel_sha256": nr["pixel_sha256"]}
        b = nominal
        z *= 2
        im.close()
        full.close()
        im = crop
    im.close()
    plan = {"schema": PYRAMID_SCHEMA, "root": root_rec, "depths": rows}
    write(ws / "pyramid.plan.json", plan)
    write(
        ws / "pyramid.final.json",
        {
            "schema": PYRAMID_SCHEMA,
            "status": "reviewed",
            "plan_sha256": digest(plan),
            "root": root_rec,
            "layers": layers,
        },
    )
    return root, ws


class GenericPyramid(unittest.TestCase):
    def test_two_arbitrary_images_and_camera_clocks(self):
        for size, output in (((64, 64), (16, 9)), ((64, 32), (16, 8))):
            with self.subTest(size=size), tempfile.TemporaryDirectory() as folder:
                root, ws = fixture(Path(folder), size)
                with (
                    patch("framerudiments.raster_overscan_zoom.start"),
                    patch("framerudiments.raster_overscan_zoom.generated_frame_array"),
                    patch("framerudiments.raster_overscan_zoom.ProgressCue"),
                ):
                    with open_reviewed_pyramid(root, ws) as c:
                        proof = c.prepare_fast_camera(output)
                        self.assertEqual(len(proof.frames), 253)
                        self.assertEqual(len(c.tiles.cache), 0)
                        for index in (0, 60, 120, 132, 192, 252):
                            f = c.render_fast_prepared(proof, index, output)
                            self.assertEqual(f.shape, (output[1], output[0], 3))
                            self.assertLessEqual(len(c.tiles.cache), 2)

                        # Different user-authored clock/path with same registered plan, not a fixed cube camera.
                        def pose(t):
                            z = 2 ** (3 * max(0, min(1, 1 - abs(t - 3) / 3)))
                            return CameraPose(
                                camera_viewport(
                                    (0.5, (size[1] / size[0]) / 2),
                                    z,
                                    aspect=output[0] / output[1],
                                ),
                                z,
                            )

                        custom = c.prepare_camera(pose, fps=60, first_frame=0, apex_frame=3, last_frame=6)
                        self.assertEqual(len(custom.frames), 7)
                        self.assertEqual(
                            c.render_prepared(custom, 3, output).shape,
                            (output[1], output[0], 3),
                        )
                    self.assertEqual(len(c.tiles.cache), 0)

    def test_tampered_layer_and_review_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root, ws = fixture(Path(folder), (64, 64))
            path = ws / "depth-002" / "semantic-review.json"
            review = json.loads(path.read_text())
            review["accepted"] = False
            write(path, review)
            with self.assertRaisesRegex(ValueError, "receipt bytes differ"):
                open_reviewed_pyramid(root, ws)
        with tempfile.TemporaryDirectory() as folder:
            root, ws = fixture(Path(folder), (64, 64))
            c = open_reviewed_pyramid(root, ws)
            (ws / "depth-001" / "full.png").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "changed before sampling"):
                c.draw(camera_viewport((0.5, 0.5), 1.5), (8, 8), 1.5)
            c.close()


if __name__ == "__main__":
    unittest.main()

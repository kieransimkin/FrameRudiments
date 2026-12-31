"""Open a reviewed RasterMoves recursive pyramid without re-generating imagery.

Exact root/accepted immediate-parent chain and actual artifact geometry are
validated before visibility. The existing full-viewport registered compositor
handles joining/exposure; a bounded cache holds at most two actual RGB layers.
No source-specific motif/UV assumption, spatial paste or automatic quality grant.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, RLock

from PIL import Image

from .raster_overscan_zoom import (
    OverscanCompositor,
    _from_xywh,
    _same_rect,
    plan_overscan_branch,
)
from .raster_pan_atlas import Rect, RegisteredTile

PYRAMID_SCHEMA = "rastermoves.semantic-pyramid/1"
NATIVE_SCHEMA = "rastermoves.registered-overscan/v1"
MAX_JSON = 16 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), "Unsafe or missing pyramid artifact")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def pixel(image):
    return hashlib.sha256(f"{image.mode}:{image.size}:".encode() + image.tobytes()).hexdigest()


def read(path):
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_JSON,
        "Unsafe pyramid receipt",
    )

    def unique(rows):
        out = {}
        for key, val in rows:
            require(key not in out, "Duplicate pyramid receipt field")
            out[key] = val
        return out

    def nonfinite(_):
        raise ValueError("Nonfinite pyramid receipt")

    return json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique,
        parse_constant=nonfinite,
    )


@contextmanager
def checked_image(path, record, size):
    require(sha(path) == record["sha256"], "Pyramid image byte hash differs")
    with Image.open(path) as im:
        require(
            im.mode == "RGB"
            and im.size == tuple(size)
            and list(size) == record["size"]
            and record["mode"] == "RGB"
            and pixel(im) == record["pixel_sha256"],
            "Pyramid image geometry or pixel hash differs",
        )
        yield im


def _verify(root_path, workspace):
    root_path = Path(root_path).absolute()
    workspace = Path(workspace).absolute()
    require(workspace.is_dir() and not workspace.is_symlink(), "Unsafe pyramid workspace")
    plan = read(workspace / "pyramid.plan.json")
    final = read(workspace / "pyramid.final.json")
    require(
        plan.get("schema") == PYRAMID_SCHEMA
        and final.get("schema") == PYRAMID_SCHEMA
        and final.get("status") == "reviewed"
        and final.get("plan_sha256") == digest(plan)
        and final.get("root") == plan.get("root"),
        "Pyramid has no complete reviewed chain",
    )
    rows = plan["depths"]
    layers = final["layers"]
    root = plan["root"]
    require(
        isinstance(rows, list) and 1 <= len(rows) <= 40 and len(rows) == len(layers),
        "Reviewed depth count differs",
    )
    require(sha(root_path) == root["file_sha256"], "Root source hash differs")
    with Image.open(root_path) as image:
        require(
            image.mode == "RGB"
            and root["mode"] == "RGB"
            and list(image.size) == root["size"]
            and pixel(image) == root["pixel_sha256"],
            "Root source pixels differ",
        )
    g = rows[0]["geometry"]
    x, y, w, h = g["parent_nominal_bounds"]
    require(
        type(g["parent_zoom"]) in (int, float) and g["parent_zoom"] == int(g["parent_zoom"]),
        "Invalid parent zoom",
    )
    geometry = plan_overscan_branch(
        int(g["parent_zoom"]), Rect(x, y, x + w, y + h), tuple(root["size"]), len(rows)
    )
    parent = {"file_sha256": root["file_sha256"], "pixel_sha256": root["pixel_sha256"]}
    artifacts = [(root_path, root["file_sha256"], root["pixel_sha256"], tuple(root["size"]))]
    for i, (row, layer, depth, prior) in enumerate(
        zip(rows, layers, geometry.depths[1:], geometry.depths[:-1], strict=True), 1
    ):
        dirname = f"depth-{i:03d}"
        directory = workspace / dirname
        require(
            directory.is_dir()
            and not directory.is_symlink()
            and row["depth"] == layer["depth"] == i
            and row["directory"] == layer["directory"] == dirname,
            "Pyramid depth path/order differs",
        )
        native_geo = row["geometry"]
        require(
            native_geo == layer["geometry"]
            and native_geo["parent_zoom"] == prior.zoom
            and native_geo["zoom"] == depth.zoom
            and _same_rect(_from_xywh(native_geo["parent_nominal_bounds"]), prior.nominal_bounds)
            and _same_rect(_from_xywh(native_geo["full_bounds"]), depth.full_bounds)
            and _same_rect(_from_xywh(native_geo["nominal_bounds"]), depth.nominal_bounds)
            and native_geo["nominal_size"] == root["size"]
            and native_geo["output_size"] == list(depth.output_size)
            and native_geo["nominal_crop"] == list(depth.nominal_crop),
            "Pyramid native geometry differs",
        )
        receipt_path = directory / "final.json"
        review_path = directory / "semantic-review.json"
        require(
            sha(receipt_path) == layer["final_sha256"] and sha(review_path) == layer["review_sha256"],
            "Layer/review receipt bytes differ",
        )
        receipt = read(receipt_path)
        review = read(review_path)
        native_plan = read(directory / "plan.json")
        require(
            receipt.get("schema") == NATIVE_SCHEMA
            and receipt.get("status") == "accepted"
            and receipt.get("parent") == parent == native_plan.get("parent")
            and digest(native_plan) == receipt.get("plan_sha256")
            and receipt.get("geometry") == native_geo == native_plan.get("geometry")
            and native_plan.get("options") == row["options"]
            and receipt.get("full") == layer["full"]
            and receipt.get("nominal") == layer["nominal"],
            "Layer is not the accepted immediate-parent native output",
        )
        structure = read(directory / "structure.receipt.json")
        require(
            digest(structure) == receipt.get("structure_receipt_sha256"),
            "Native structure receipt changed",
        )
        pins = receipt.get("tile_receipts_sha256", [])
        tiles = native_plan.get("tiles", [])
        require(
            len(pins) == len(tiles) == receipt.get("completed_tiles") == receipt.get("total_tiles")
            and len(pins) > 0,
            "Native tile receipt chain incomplete",
        )
        for index, pin in enumerate(pins):
            tr = read(directory / "tiles" / f"{index:05d}.receipt.json")
            require(
                digest(tr) == pin and tr.get("plan_sha256") == receipt["plan_sha256"],
                "Native tile receipt hash changed",
            )
        qa = receipt.get("detail_qa", {})
        require(
            qa.get("band_energy_fraction", 0) >= 0.90
            and sum(x >= 0.5 for x in qa.get("region_rms", [])) >= 12,
            "Native detail QA not accepted",
        )
        require(
            review.get("accepted") is True
            and review.get("motif_recognized") is True
            and review.get("registration_preserved") is True
            and isinstance(review.get("observation"), str)
            and len(review["observation"].strip()) >= 12
            and review.get("final_sha256") == layer["final_sha256"]
            and review.get("full_sha256") == layer["full"]["sha256"]
            and review.get("nominal_sha256") == layer["nominal"]["sha256"],
            "Layer does not have exact semantic and registration review",
        )
        require(
            layer["full"]["file"] == "full.png" and layer["nominal"]["file"] == "nominal.png",
            "Unexpected native output path",
        )
        with (
            checked_image(directory / "full.png", layer["full"], depth.output_size) as full,
            checked_image(directory / "nominal.png", layer["nominal"], root["size"]) as nominal,
            full.crop(depth.nominal_crop) as crop,
        ):
            require(
                pixel(crop) == pixel(nominal),
                "Nominal crop is not the exact unblended full-field center",
            )
        artifacts.append(
            (
                directory / "full.png",
                layer["full"]["sha256"],
                layer["full"]["pixel_sha256"],
                depth.output_size,
            )
        )
        parent = {
            "file_sha256": layer["nominal"]["sha256"],
            "pixel_sha256": layer["nominal"]["pixel_sha256"],
        }
    return geometry, tuple(artifacts)


class _TileCache:
    """Only current registered pair loaded; no all-depth materialization."""

    def __init__(self, plan, artifacts):
        self.plan = plan
        self.artifacts = artifacts
        self.cache = OrderedDict()

    def __getitem__(self, index):
        path, pin, pixels, size = self.artifacts[index]
        require(not path.is_symlink(), "Pyramid layer replaced with symlink")
        stat = path.stat()
        signature = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
        if index in self.cache:
            tile, stored = self.cache[index]
            require(signature == stored, "Cached pyramid source changed")
            self.cache.move_to_end(index)
            return tile
        while len(self.cache) >= 2:
            _, (tile, _) = self.cache.popitem(last=False)
            tile.image.close()
        require(sha(path) == pin, "Pyramid source changed before sampling")
        depth = self.plan.depths[index]
        with Image.open(path) as image:
            require(
                image.mode == "RGB" and image.size == size and pixel(image) == pixels,
                "Pyramid source geometry/pixels changed before sampling",
            )
            tile = RegisteredTile(depth.full_bounds, depth.zoom, image)
        current = path.stat()
        if signature != (current.st_size, current.st_mtime_ns, current.st_ino):
            tile.image.close()
            raise ValueError("Pyramid source changed during sampling load")
        self.cache[index] = (tile, signature)
        return tile

    def close(self):
        for tile, _ in self.cache.values():
            tile.image.close()
        self.cache.clear()


class ReviewedPyramidCompositor(OverscanCompositor):
    """Same native registered blend/exposure, with reviewed disk-backed sources."""

    def __init__(self, root_path, workspace):
        self.plan, artifacts = _verify(root_path, workspace)
        self.tiles = _TileCache(self.plan, artifacts)
        self._monitor_lock = Lock()
        self._monitor = None
        self._cache_lock = RLock()
        self._closed = False

    def draw(self, view, size, camera_zoom):
        with self._cache_lock:
            require(not self._closed, "Pyramid compositor is closed")
            return super().draw(view, size, camera_zoom)

    def close(self):
        with self._cache_lock:
            self.tiles.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def open_reviewed_pyramid(root_path, workspace):
    """Validate complete native/semantic receipt chain and open bounded compositor."""
    return ReviewedPyramidCompositor(root_path, workspace)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--output-size", nargs=2, type=int, metavar=("W", "H"))
    parser.add_argument("--fps", type=float, default=60)
    parser.add_argument("--bpm", type=float, help="Explicit justified BPM, not inferred")
    args = parser.parse_args(argv)
    try:
        with open_reviewed_pyramid(args.root, args.workspace) as c:
            result = {"status": "reviewed-geometry-only", "plan": c.plan.manifest()}
            if args.output_size:
                from .musical_timing import MusicalTiming
                from .timeline import BeatClock

                timing = MusicalTiming(BeatClock(bpm=args.bpm), args.fps) if args.bpm is not None else None
                result["coverage"] = c.prepare_fast_camera(
                    tuple(args.output_size), fps=args.fps, timing=timing
                ).manifest()
            print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

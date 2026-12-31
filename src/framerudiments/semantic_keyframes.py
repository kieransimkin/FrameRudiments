"""Verified full-field independent child registrations, never working previews."""

import argparse
import json
from pathlib import Path
from threading import Lock, RLock

from PIL import Image

from .raster_overscan_zoom import _from_xywh, _same_rect, plan_overscan_branch
from .semantic_pyramid import (
    ReviewedPyramidCompositor,
    _TileCache,
    checked_image,
    pixel,
    read,
    require,
    sha,
)

SCHEMA = "rastermoves.independent-child-registration/1"


def _verify(root_path, workspaces):
    root_path = Path(root_path).absolute()
    dirs = tuple(Path(p).absolute() for p in workspaces)
    require(
        1 <= len(dirs) <= 40 and len(set(dirs)) == len(dirs),
        "Invalid child registration chain",
    )
    require(
        all(p.is_dir() and not p.is_symlink() for p in dirs),
        "Unsafe registration workspace",
    )
    initial = read(dirs[0] / "registration.json")["geometry"]
    with Image.open(root_path) as image:
        require(image.mode == "RGB", "Root must be actual RGB")
        size = image.size
        root_pixels = pixel(image)
    root_sha = sha(root_path)
    zoom = initial["parent_zoom"]
    require(type(zoom) in (int, float) and zoom == int(zoom), "Invalid parent zoom")
    plan = plan_overscan_branch(int(zoom), _from_xywh(initial["parent_nominal_bounds"]), size, len(dirs))
    parent = {"file_sha256": root_sha, "pixel_sha256": root_pixels}
    artifacts = [(root_path, root_sha, root_pixels, size)]
    for directory, prior, depth in zip(dirs, plan.depths[:-1], plan.depths[1:], strict=True):
        path = directory / "registration.json"
        receipt = read(path)
        final = read(directory / "registration.review.json")
        require(
            receipt.get("schema") == final.get("schema") == SCHEMA
            and final.get("status") == "reviewed_full_registration",
            "Not a reviewed native full registration; working-only or held",
        )
        review = final["review"]
        proof = receipt["registration"]
        full = receipt["registered"]
        nominal = final["nominal"]
        require(
            final["registration_sha256"] == review["registration_sha256"] == sha(path)
            and full["sha256"] == review["registered_sha256"]
            and all(review.get(k) is True for k in ("accepted", "registration_preserved", "motif_recognized"))
            and isinstance(review.get("observation"), str)
            and len(review["observation"].strip()) >= 12,
            "Post-registration review does not bind actual image",
        )
        require(
            proof.get("status") == "registered_candidate_review_required"
            and proof.get("registration") is True
            and proof.get("native_full_geometry") is True
            and proof.get("actual_coverage_fraction") == 1
            and proof.get("geometry_motion", {}).get("hard_pass") is True
            and proof.get("output_size") == list(depth.output_size),
            "Registration lacks actual full geometry and hard acceptance",
        )
        candidate = receipt["candidate"]
        native = candidate["native"]
        first = candidate["review"]
        require(
            candidate["file_sha256"] == native.get("artifact_sha256") == first.get("candidate_sha256")
            and candidate["native_receipt_sha256"] == first.get("native_receipt_sha256")
            and first.get("accepted") is True
            and bool(first.get("recognizable_forms"))
            and isinstance(first.get("observation"), str)
            and len(first["observation"].strip()) >= 12,
            "Named forms lack exact candidate review",
        )
        present, flag = (
            native.get("safety_checker_present"),
            native.get("safety_flagged"),
        )
        require(
            (present is True and flag is False) or (present is False and flag is None),
            "Native child report rejected or unknown",
        )
        g = receipt["geometry"]
        require(
            receipt["parent"] == parent
            and g["parent_zoom"] == prior.zoom
            and g["zoom"] == depth.zoom
            and _same_rect(_from_xywh(g["parent_nominal_bounds"]), prior.nominal_bounds)
            and _same_rect(_from_xywh(g["full_bounds"]), depth.full_bounds)
            and _same_rect(_from_xywh(g["nominal_bounds"]), depth.nominal_bounds)
            and g["nominal_size"] == list(size)
            and g["output_size"] == list(depth.output_size)
            and g["nominal_crop"] == list(depth.nominal_crop),
            "Not exact immediate parent/registered geometry",
        )
        require(
            full["file"] == "registered.png" and nominal["file"] == "registered-nominal.png",
            "Invalid output names",
        )
        with (
            checked_image(directory / full["file"], full, depth.output_size) as image,
            checked_image(directory / nominal["file"], nominal, size) as crop,
        ):
            with image.crop(depth.nominal_crop) as actual:
                require(
                    pixel(actual) == pixel(crop),
                    "Nominal crop is not exact registered full-field pixels",
                )
        artifacts.append(
            (
                directory / full["file"],
                full["sha256"],
                full["pixel_sha256"],
                depth.output_size,
            )
        )
        parent = {
            "file_sha256": nominal["sha256"],
            "pixel_sha256": nominal["pixel_sha256"],
        }
    return plan, tuple(artifacts)


class ReviewedChildCompositor(ReviewedPyramidCompositor):
    def __init__(self, root_path, workspaces):
        self.plan, artifacts = _verify(root_path, workspaces)
        self.tiles = _TileCache(self.plan, artifacts)
        self._monitor_lock = Lock()
        self._monitor = None
        self._cache_lock = RLock()
        self._closed = False


def open_reviewed_child_chain(root_path, workspaces):
    """Open only actual, fully registered, separately reviewed full-field children."""
    return ReviewedChildCompositor(root_path, workspaces)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--registration", action="append", required=True, type=Path)
    parser.add_argument("--output-size", nargs=2, type=int)
    parser.add_argument("--fps", type=float, default=60)
    parser.add_argument("--bpm", type=float, help="Explicit justified BPM")
    args = parser.parse_args(argv)
    try:
        with open_reviewed_child_chain(args.root, args.registration) as c:
            result = {
                "status": "registered-camera-proof-only",
                "plan": c.plan.manifest(),
            }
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

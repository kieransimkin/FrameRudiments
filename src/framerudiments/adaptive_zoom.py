"""Actual arbitrary-scale registered full-field zoom; fixed native 2x geometry.

No inferred intermediate imagery, per-patch mask, temporal overlay or stochastic
fallback. A separate accepted-chain reader binds each actual reviewed native
field. Existing dyadic camera/render paths remain unchanged.
"""

from __future__ import annotations
from dataclasses import dataclass
import math
from pathlib import Path
from threading import Lock, RLock
from PIL import Image
from .raster_pan_atlas import Rect
from .raster_overscan_zoom import (
    CameraPose,
    OverscanCompositor,
    _same_rect,
    _covers,
    _from_xywh,
    _valid_rect,
    _size,
    _smoother,
    fast_zoom_pose,
    fast_zoom_clock,
    prepare_camera_exposure,
)
from .semantic_pyramid import (
    require,
    sha,
    pixel,
    read,
    digest,
    checked_image,
    _TileCache,
    ReviewedPyramidCompositor,
)

SCHEMA = "framerudiments.adaptive-full-field/1"


@dataclass(frozen=True)
class AdaptiveDepth:
    ordinal: int
    zoom: float
    nominal_bounds: Rect
    full_bounds: Rect
    output_size: tuple[int, int]
    nominal_crop: tuple[float, float, float, float]

    def manifest(self):
        return {
            "ordinal": self.ordinal,
            "zoom": self.zoom,
            "nominal_bounds": list(self.nominal_bounds.xywh()),
            "full_bounds": list(self.full_bounds.xywh()),
            "output_size": list(self.output_size),
            "nominal_crop": list(self.nominal_crop),
        }


@dataclass(frozen=True)
class AdaptivePlan:
    depths: tuple[AdaptiveDepth, ...]
    nominal_size: tuple[int, int]
    anchor: tuple[float, float]

    def manifest(self):
        return {
            "schema": SCHEMA,
            "overscan_linear": 2,
            "geometry_only": True,
            "nominal_size": list(self.nominal_size),
            "anchor": list(self.anchor),
            "depths": [d.manifest() for d in self.depths],
        }

    @property
    def sha256(self):
        return digest(self.manifest())

    def weights(self, view, zoom):
        _valid_rect(view)
        require(
            math.isfinite(zoom) and self.depths[0].zoom <= zoom <= self.depths[-1].zoom,
            "Zoom outside actual adaptive physical plan",
        )
        result = ((len(self.depths) - 1, 1.0),)
        for i in range(1, len(self.depths)):
            a, b = self.depths[i - 1 : i + 1]
            if zoom < b.zoom:
                u = math.log(zoom / a.zoom) / math.log(b.zoom / a.zoom)
                t = _smoother(u)
                result = tuple((k, v) for k, v in ((i - 1, 1 - t), (i, t)) if v > 0)
                break
        for i, _ in result:
            require(
                _covers(self.depths[i].full_bounds, view),
                "Actual adaptive field does not cover complete viewport; no patch or fallback",
            )
        return result

    def density(self, view, zoom, size):
        w, h = _size(size)
        result = []
        for i, weight in self.weights(view, zoom):
            d = self.depths[i]
            nw, nh = d.output_size
            density = min(
                nw * view.width / d.full_bounds.width / w, nh * view.height / d.full_bounds.height / h
            )
            require(
                density >= 1 - 1e-8,
                "Positive adaptive layer lacks actual native pixel density at requested sampling size",
            )
            result.append((i, weight, density))
        return tuple(result)


def plan_adaptive_branch(parent_zoom, parent_bounds, nominal_size, log_depths, *, anchor=(0.5, 0.5)):
    root = _valid_rect(parent_bounds)
    w, h = _size(nominal_size, even=True)
    ax, ay = anchor
    require(
        math.isfinite(parent_zoom)
        and parent_zoom > 0
        and all(math.isfinite(v) and 0 <= v <= 1 for v in anchor)
        and math.isclose(root.width / root.height, w / h, rel_tol=1e-8),
        "Adaptive root geometry/aspect/anchor invalid",
    )
    values = tuple(log_depths)
    require(
        1 <= len(values) <= 160
        and all(type(v) in (float, int) and math.isfinite(v) for v in values)
        and all(0 < b - a <= 1 + 1e-12 for a, b in zip((0.0,) + values, values))
        and values[-1] <= 40,
        "Strict increasing declared adaptive log-depths required",
    )
    size = (2 * w, 2 * h)
    rows = [AdaptiveDepth(0, parent_zoom, root, root, size, (0.0, 0.0, 2 * w, 2 * h))]
    start = 0.0
    world = root.xywh()
    for i, end in enumerate(values, 1):
        prior = rows[-1]
        b = prior.nominal_bounds
        r = (parent_zoom * 2**end) / (parent_zoom * 2**start)
        fx, fy = ax * (1 - 1 / r), ay * (1 - 1 / r)
        x, y, bw, bh = world
        world = (x + bw * fx, y + bh * fy, bw / r, bh / r)
        nominal = _from_xywh(world)
        require(
            _covers(b, nominal) and 0 < nominal.width < b.width and 0 < nominal.height < b.height,
            "Adaptive world precision/coverage exhausted",
        )
        rows.append(
            AdaptiveDepth(
                i,
                parent_zoom * 2**end,
                nominal,
                b,
                size,
                (2 * w * fx, 2 * h * fy, 2 * w * (fx + 1 / r), 2 * h * (fy + 1 / r)),
            )
        )
        start = end
    return AdaptivePlan(tuple(rows), (w, h), tuple(anchor))


def adaptive_view(plan, zoom, aspect):
    root = plan.depths[0]
    b = root.nominal_bounds
    ax, ay = plan.anchor
    w = min(b.width, b.height * aspect) * root.zoom / zoom
    h = w / aspect
    x, y = b.x0 + (b.width - w) * ax, b.y0 + (b.height - h) * ay
    return CameraPose(Rect(x, y, x + w, y + h), zoom)


class AdaptiveCompositor(OverscanCompositor):
    def draw(self, view, size, camera_zoom):
        self.plan.density(view, camera_zoom, size)
        return super().draw(view, size, camera_zoom)

    def prepare_fast_camera(
        self,
        output_size,
        *,
        pose_at=None,
        peak_zoom=None,
        fps=60,
        first_frame=0,
        push_duration=None,
        hold_duration=None,
        pull_duration=None,
        timing=None,
        samples_per_interval=3,
        recipe_profile=None,
    ):
        w, h = _size(output_size)
        clock = fast_zoom_clock(
            fps=fps,
            first_frame=first_frame,
            push_duration=push_duration,
            hold_duration=hold_duration,
            pull_duration=pull_duration,
            timing=timing,
            recipe_profile="legacy-fast-v1" if pose_at is not None and recipe_profile is None else recipe_profile,
        )
        if pose_at is None:

            def pose_at(t):
                z = fast_zoom_pose(self.plan, clock, t, aspect=w / h, peak_zoom=peak_zoom).zoom
                return adaptive_view(self.plan, z, w / h)

        proof = prepare_camera_exposure(
            self.plan, pose_at, **clock, samples_per_interval=samples_per_interval
        )
        for frame in proof.frames:
            for sample in frame.samples:
                self.plan.density(sample.pose.view, sample.pose.zoom, (2 * w, 2 * h))
        return proof


def _sample_nominal(full, g):
    require(g.get("nominal_sampling") == "lanczos-pixel-edge-v1", "Unknown fractional sampler")
    box = tuple(g["nominal_crop"])
    size = tuple(g["nominal_size"])
    x0, y0, x1, y1 = box
    require(
        0 <= x0 < x1 <= full.width
        and 0 <= y0 < y1 <= full.height
        and x1 - x0 >= size[0] - 1e-8
        and y1 - y0 >= size[1] - 1e-8,
        "Fractional crop has no real source support",
    )
    if all(float(v).is_integer() for v in box) and (x1 - x0, y1 - y0) == size:
        return full.crop(tuple(map(int, box)))
    return full.resize(size, Image.Resampling.LANCZOS, box=box)


class ReviewedAdaptiveCompositor(ReviewedPyramidCompositor, AdaptiveCompositor):
    def __init__(self, root_nominal, root_display, root_display_sha256, workspace):
        ws = Path(workspace)
        rp = read(ws / "adaptive-plan.json")
        spec = rp["spec"]
        root = rp["root"]
        root_nominal = Path(root_nominal)
        root_display = Path(root_display)
        sealed = read(ws / "adaptive-final.json")
        require(
            sealed.get("schema") == rp.get("schema")
            and sealed.get("status") == "reviewed"
            and sealed.get("plan_sha256") == sha(ws / "adaptive-plan.json")
            and sealed.get("native_calls_reserved", 0) <= spec["max_native_calls"],
            "Complete adaptive reviewed journal seal missing",
        )
        require(
            rp["schema"] == "rastermoves.adaptive-native-pyramid/1"
            and sha(root_nominal) == root["file_sha256"]
            and sha(root_display) == root_display_sha256,
            "Adaptive root bytes differ",
        )
        size = tuple(root["size"])
        fullsize = tuple(2 * v for v in size)
        with Image.open(root_nominal) as nominal, Image.open(root_display) as display:
            require(
                nominal.mode == display.mode == "RGB"
                and nominal.size == size
                and display.size == fullsize
                and pixel(nominal) == root["pixel_sha256"],
                "Actual native 2x root display and accepted nominal required",
            )
            with display.resize(size, Image.Resampling.LANCZOS) as down:
                require(pixel(down) == pixel(nominal), "Root display does not produce exact accepted nominal")
            artifacts = [(root_display, root_display_sha256, pixel(display), fullsize)]
        rows = []
        parent = {"file_sha256": root["file_sha256"], "pixel_sha256": root["pixel_sha256"]}
        last = 0.0
        directories = sorted(ws.glob("attempt-*"))
        require(len(directories) == len(sealed["attempts"]), "Adaptive journal attempt count differs")
        for i, d in enumerate(directories, 1):
            require(d.name == f"attempt-{i:04d}" and not d.is_symlink(), "Attempt journal order changed")
            c = read(d / "intent.json")
            r = read(d / "review.json")
            require(
                sealed["attempts"][i - 1]
                == {
                    "attempt": i,
                    "accepted": r["accepted"],
                    "intent_sha256": sha(d / "intent.json"),
                    "review_sha256": sha(d / "review.json"),
                },
                "Adaptive final attempt proof changed",
            )
            require(
                c["attempt"] == i and c["parent"] == parent and c["from_log_depth"] == last,
                "Attempt parent chain changed",
            )
            ev = Path(r["evidence_path"])
            require(sha(ev) == r["evidence_sha256"], "Actual review evidence bytes differ")
            evidence = read(ev)
            if r["accepted"] is False:
                require(
                    evidence.get("accepted") is False
                    and evidence.get("attempt_intent_sha256") == sha(d / "intent.json"),
                    "Held evidence does not bind exact intent",
                )
                continue
            require(r["accepted"] is True and c["to_log_depth"] > last, "No actual accepted child")
            n = d / "native"
            final = read(n / "final.json")
            plan = read(n / "plan.json")
            g = c["geometry"]
            require(
                final["status"] == "accepted"
                and final["parent"] == parent == plan["parent"]
                and final["geometry"] == g == plan["geometry"]
                and plan["options"] == c["options"]
                and digest(plan) == final["plan_sha256"],
                "Native accepted child lineage differs",
            )
            require(
                sha(n / "final.json") == r["final_sha256"]
                and final["full"]["sha256"] == r["full_sha256"] == evidence["candidate_sha256"]
                and evidence["geometry_pass"] is True
                and evidence["visual_pass"] is True
                and evidence["measurement"]["schema"] == "framerudiments.clean-camera-temporal/1"
                and evidence["measurement"]["measured_pass"] is True
                and digest(evidence["measurement"]["policy"]) == spec["temporal_policy_sha256"]
                and bool(evidence["measurement"].get("rows")),
                "Actual temporal and visual review missing",
            )
            structure = read(n / "structure.receipt.json")
            require(
                digest(structure) == final["structure_receipt_sha256"], "Native structure receipt changed"
            )
            pins = final["tile_receipts_sha256"]
            require(
                len(pins) == final["completed_tiles"] == final["total_tiles"] == len(plan["tiles"])
                and len(pins) > 0,
                "Native tile chain incomplete",
            )
            for j, pin in enumerate(pins):
                require(
                    digest(read(n / "tiles" / f"{j:05d}.receipt.json")) == pin, "Native tile receipt changed"
                )
            require(
                final["full"]["file"] == "full.png" and final["nominal"]["file"] == "nominal.png",
                "Unexpected native artifact names",
            )
            with (
                checked_image(n / "full.png", final["full"], fullsize) as full,
                checked_image(n / "nominal.png", final["nominal"], size) as crop,
            ):
                with _sample_nominal(full, g) as sample:
                    require(pixel(sample) == pixel(crop), "Accepted native nominal sampling changed")
            rows.append((c["to_log_depth"], g))
            last = c["to_log_depth"]
            parent = {
                "file_sha256": final["nominal"]["sha256"],
                "pixel_sha256": final["nominal"]["pixel_sha256"],
            }
            artifacts.append(
                (n / "full.png", final["full"]["sha256"], final["full"]["pixel_sha256"], fullsize)
            )
        require(
            rows
            and last == spec["target_log_depths"][-1]
            and set(spec["target_log_depths"]) <= {x for x, _ in rows},
            "Adaptive campaign is incomplete or held",
        )
        self.plan = plan_adaptive_branch(
            spec["parent_zoom"],
            _from_xywh(spec["parent_bounds"]),
            size,
            [x for x, _ in rows],
            anchor=spec["anchor"],
        )
        for (_, g), depth in zip(rows, self.plan.depths[1:], strict=True):
            require(
                math.isclose(g["zoom"], depth.zoom, rel_tol=1e-12)
                and _same_rect(_from_xywh(g["nominal_bounds"]), depth.nominal_bounds)
                and _same_rect(_from_xywh(g["full_bounds"]), depth.full_bounds)
                and all(
                    math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-9)
                    for a, b in zip(g["nominal_crop"], depth.nominal_crop, strict=True)
                ),
                "Actual adaptive geometry differs",
            )
        self.tiles = _TileCache(self.plan, tuple(artifacts))
        self._monitor_lock = Lock()
        self._monitor = None
        self._cache_lock = RLock()
        self._closed = False


def open_reviewed_adaptive(root_nominal, root_display, root_display_sha256, workspace):
    return ReviewedAdaptiveCompositor(root_nominal, root_display, root_display_sha256, workspace)


def main(argv=None):
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root-nominal", required=True, type=Path)
    parser.add_argument("--root-display", required=True, type=Path)
    parser.add_argument("--root-display-sha256", required=True)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--output-size", nargs=2, type=int, required=True)
    parser.add_argument("--bpm", type=float)
    parser.add_argument("--fps", type=float, default=60)
    args = parser.parse_args(argv)
    try:
        with open_reviewed_adaptive(
            args.root_nominal, args.root_display, args.root_display_sha256, args.workspace
        ) as c:
            from .musical_timing import MusicalTiming
            from .timeline import BeatClock

            timing = MusicalTiming(BeatClock(bpm=args.bpm), args.fps) if args.bpm is not None else None
            proof = c.prepare_fast_camera(tuple(args.output_size), timing=timing, fps=args.fps)
            result = {
                "status": "geometry-and-density-only",
                "plan": c.plan.manifest(),
                "coverage": proof.manifest(),
            }
            print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

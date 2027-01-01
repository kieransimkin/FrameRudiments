"""Historic integrated edge-matched display blend on actual full-field overscan.

Uses the same broad/fine taper and backward residual filter as the proven
nominal-stack integration. Source files and accepted parent crops never change.
The historical opacity is expressed over physical scale, constrained to begin
only when the actual full field can cover the viewport. This is not timed patch
insertion, nor synthetic new detail.
"""

from __future__ import annotations
from dataclasses import dataclass
import math
from PIL import Image
import numpy as np
from .raster_integrated_zoom import _radius, _image, _fade
from .raster_pan_atlas import _smootherstep, RegisteredTile
from .raster_overscan_zoom import OverscanCompositor, _covers, _same_rect, _size, _valid_rect, _digest


def _uses_registered_targets(plan, anchor):
    # Panned plans carry independently authored/selected crop geometry. An
    # explicit legacy display anchor is still an override of the taper only.
    from .detail_following_zoom import PannedOverscanPlan

    return isinstance(plan, PannedOverscanPlan) and anchor is None


def _field_target_anchor(depth):
    """Exact registered pixel-edge crop center, normalized in this full field."""
    x, y, right, bottom = _declared_box(
        depth.full_bounds, depth.nominal_bounds, depth.output_size, depth.nominal_crop
    )
    w, h = depth.output_size
    return ((x + right) / (2 * w), (y + bottom) / (2 * h))


@dataclass(frozen=True)
class IntegratedFieldPlan:
    source_plan: object
    handoff_zoom: float = 1.25
    declared_final_zoom: float | None = None
    display_anchor: tuple[float, float] | None = None

    def __post_init__(self):
        if type(self.handoff_zoom) not in (int, float) or not 1 <= self.handoff_zoom < 2:
            raise ValueError("Integrated handoff ratio must be in [1,2)")
        if self.declared_final_zoom is not None and (
            not math.isfinite(self.declared_final_zoom) or self.declared_final_zoom < self.depths[-1].zoom
        ):
            raise ValueError("Declared final zoom must cover the available actual prefix")

    @property
    def depths(self):
        return self.source_plan.depths

    def manifest(self):
        result = {
            "schema": "framerudiments.integrated-full-field/1",
            "source_plan": self.source_plan.manifest(),
            "handoff_zoom": self.handoff_zoom,
            "declared_final_zoom": self.declared_final_zoom or self.depths[-1].zoom,
            "display_anchor": list(self.display_anchor or getattr(self.source_plan, "anchor", (0.5, 0.5))),
            "display_profile": (
                "historic-parent-matched-registered-target-taper-v2"
                if _uses_registered_targets(self.source_plan, self.display_anchor)
                else "historic-parent-matched-broad-fine-backward-residual-v1"
            ),
            "positive_full_viewport_only": True,
        }
        if _uses_registered_targets(self.source_plan, self.display_anchor):
            result["display_anchor"] = None
            result["registered_target_anchors"] = [list(_field_target_anchor(d)) for d in self.depths[1:]]
        return result

    @property
    def sha256(self):
        return _digest(self.manifest())

    def alphas(self, zoom):
        root = self.depths[0].zoom
        final = self.declared_final_zoom or self.depths[-1].zoom
        if not math.isfinite(zoom) or not root <= zoom <= self.depths[-1].zoom:
            raise ValueError("Zoom outside actual integrated physical depth plan")
        turn = root * self.handoff_zoom
        if turn >= final:
            turn = root
        gate = _fade(math.log2(max(zoom / turn, 1)) / min(0.86, math.log2(final / turn)))
        alphas = [1.0]
        for i, d in enumerate(self.depths[1:], 1):
            is_final = d.zoom == final
            natural = d.zoom * 2 ** (-(1.45 if is_final else 0.93))
            start = max(self.depths[i - 1].zoom, natural)
            end = d.zoom if is_final else d.zoom * 2**0.7
            if zoom <= start:
                alpha = 0.0
            elif start == natural:
                stops = math.log2(zoom / d.zoom)
                alpha = gate * _fade((stops + 1.45) / 1.45 if is_final else (stops + 0.93) / 1.63)
            else:
                alpha = gate * _fade(math.log2(zoom / start) / math.log2(end / start))
            alphas.append(alpha)
        return alphas

    def weights(self, view, zoom):
        _valid_rect(view)
        alphas = self.alphas(zoom)
        remaining = 1.0
        weights = []
        for i in range(len(alphas) - 1, -1, -1):
            weight = remaining * alphas[i]
            remaining *= 1 - alphas[i]
            if weight > 0:
                if not _covers(self.depths[i].full_bounds, view):
                    raise ValueError(
                        "Integrated display requires actual complete positive-weight viewport; no clipping or partial patch"
                    )
                weights.append((i, weight))
        return tuple(reversed(weights))


def _box(parent, child, psize):
    if not _covers(parent, child):
        raise ValueError("Child display has no actual parent world coverage")
    w, h = psize
    box = (
        (child.x0 - parent.x0) * w / parent.width,
        (child.y0 - parent.y0) * h / parent.height,
        (child.x1 - parent.x0) * w / parent.width,
        (child.y1 - parent.y0) * h / parent.height,
    )
    # Only floating half-ULP edge excursions proven by actual world geometry.
    return (max(0.0, box[0]), max(0.0, box[1]), min(float(w), box[2]), min(float(h), box[3]))


def _declared_box(parent, child, psize, box):
    actual = _box(parent, child, psize)
    if box is None:
        return actual
    if len(box) != 4 or not all(
        math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-7) for a, b in zip(actual, box, strict=True)
    ):
        raise ValueError("Declared static parent crop differs from actual world mapping")
    return tuple(box)



def _registered_parent_box(plan, child_index):
    """Exact old nominal crop, or actual expanded child crop on parent grid."""
    from .detail_following_zoom import SweptPannedOverscanPlan

    parent, child = plan.depths[child_index-1:child_index+1]
    if not isinstance(plan, SweptPannedOverscanPlan):
        return parent.nominal_crop
    actual = _box(parent.full_bounds, child.full_bounds, parent.output_size)
    box = tuple(round(v) for v in actual)
    _declared_box(parent.full_bounds, child.full_bounds, parent.output_size, box)
    if child.output_size != (2*(box[2]-box[0]), 2*(box[3]-box[1])):
        raise ValueError("Swept field must have exact native 2x registered parent pixels")
    return box


def _anchor(child, world_anchor):
    x, y = world_anchor
    # A target at the exact edge is valid. Use the limiting radial field
    # without division by zero; no source extension or moved world point.
    return (
        min(1 - 1e-6, max(1e-6, (x - child.x0) / child.width)),
        min(1 - 1e-6, max(1e-6, (y - child.y0) / child.height)),
    )


def match_full_field(
    parent, child, parent_bounds, child_bounds, world_anchor, *, box=None, field_anchor=None
):
    """Static parent match; constants retained from historical integrated zoom."""
    import cv2

    box = _declared_box(parent_bounds, child_bounds, parent.size, box)
    with parent.resize(child.size, Image.Resampling.LANCZOS, box=box) as ref:
        inherited = np.asarray(ref)
        delta = cv2.subtract(np.asarray(child), inherited, dtype=cv2.CV_32F)
        size = child.size
        small = tuple(min(side, max(32, side // 28)) for side in size)
        low = cv2.resize(
            cv2.resize(delta, small, interpolation=cv2.INTER_AREA), size, interpolation=cv2.INTER_CUBIC
        )
        radius = _radius(size, _anchor(child_bounds, world_anchor) if field_anchor is None else field_anchor)
        fine = 1 - _smootherstep((radius - 0.48) / (0.995 - 0.48))
        broad = 1 - _smootherstep((radius - 0.22) / (0.93 - 0.22))
        delta *= fine[..., None]
        delta += low * (broad - fine)[..., None]
        return _image(delta + inherited)


def backward_full_field(parent, child, parent_bounds, child_bounds, *, box=None):
    """Same static filtered change only, transformed through exact pixel centres."""
    import cv2

    box = _declared_box(parent_bounds, child_bounds, parent.size, box)
    x, y, right, bottom = box
    x0, y0 = math.floor(x), math.floor(y)
    x1, y1 = math.ceil(right), math.ceil(bottom)
    with parent.resize(child.size, Image.Resampling.LANCZOS, box=box) as ref:
        delta = cv2.subtract(np.asarray(child), np.asarray(ref), dtype=cv2.CV_32F)
    delta = cv2.GaussianBlur(delta, (7, 7), 0.78)
    sx, sy = child.width / (right - x), child.height / (bottom - y)
    transform = np.array(
        [[sx, 0, sx * (x0 - x) + (sx - 1) / 2], [0, sy, sy * (y0 - y) + (sy - 1) / 2]], np.float64
    )
    residual = cv2.warpAffine(
        delta,
        transform,
        (x1 - x0, y1 - y0),
        flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
    )
    display = np.array(parent)
    roi = display[y0:y1, x0:x1]
    roi[:] = np.clip(np.rint(roi + residual), 0, 255).astype(np.uint8)
    return Image.fromarray(display)


def integrate_full_fields(plan, images, *, anchor=None, max_display_pixels=64_000_000):
    """Small-stack display copies. Large jobs must use bounded disk preparation."""
    images = tuple(images)
    depths = plan.depths
    if not 2 <= len(images) == len(depths) or type(max_display_pixels) is not int or max_display_pixels < 1:
        raise ValueError("Actual image count and positive display resource limit required")
    if sum(d.output_size[0] * d.output_size[1] for d in depths) > max_display_pixels:
        raise ValueError(
            "Integrated display exceeds in-memory pixel budget; use disk-backed display workspace"
        )
    for d, image in zip(depths, images, strict=True):
        if not isinstance(image, Image.Image) or image.mode != "RGB" or image.size != d.output_size:
            raise ValueError("Actual opaque native full-field source dimensions required")
    registered_targets = _uses_registered_targets(plan, anchor)
    anchor = tuple(getattr(plan, "anchor", (0.5, 0.5)) if anchor is None else anchor)
    if len(anchor) != 2 or not all(
        type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in anchor
    ):
        raise ValueError("Invalid integrated world anchor")
    root = depths[0].nominal_bounds
    world = (root.x0 + anchor[0] * root.width, root.y0 + anchor[1] * root.height)
    out = [images[0].copy()]
    for i in range(1, len(depths)):
        out.append(
            match_full_field(
                out[-1],
                images[i],
                depths[i - 1].full_bounds,
                depths[i].full_bounds,
                world,
                box=_registered_parent_box(plan, i),
                field_anchor=_field_target_anchor(depths[i]) if registered_targets else None,
            )
        )
    for i in range(len(depths) - 2, 0, -1):
        old = out[i]
        out[i] = backward_full_field(
            old, out[i + 1], depths[i].full_bounds, depths[i + 1].full_bounds, box=_registered_parent_box(plan, i + 1)
        )
        old.close()
    return out


def _draw_integrated(self, view, size, camera_zoom):
    width, height = _size(size)
    if not math.isclose(view.width / view.height, width / height, rel_tol=1e-7):
        raise ValueError("Integrated viewport and sample aspect differ")
    active = self.plan.weights(view, camera_zoom)
    alphas = self.plan.alphas(camera_zoom)
    result = None
    for i, _ in active:
        d, t = self.plan.depths[i], self.tiles[i]
        if (
            t.zoom != d.zoom
            or t.image.size != d.output_size
            or t.join_feather
            or t.core
            or not _same_rect(t.bounds, d.full_bounds)
            or not _covers(t.bounds, view)
        ):
            raise ValueError("Actual integrated display geometry differs")
        pixels = t.sample_continuous(t.projected(view, width, height), (0, 0, width, height)).astype(
            np.float32
        )
        alpha = alphas[i]
        result = pixels if result is None else result * (1 - alpha) + pixels * alpha
    return result


def _prepare_integrated_camera(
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
    pan_segments=None,
    pan_mode="independent-time-quintic-v1",
):
    from .raster_overscan_zoom import fast_zoom_clock, fast_zoom_pose, prepare_camera_exposure, CameraPose
    from .raster_pan_atlas import Rect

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
    if pan_segments is not None or pan_mode != "independent-time-quintic-v1":
        from .smooth_fast_pan import PROFILE
        from .detail_following_zoom import PannedOverscanPlan
        if (pose_at is not None or clock.get("recipe_profile") != PROFILE
                or not isinstance(self.plan.source_plan, PannedOverscanPlan)):
            raise ValueError("Smooth pan settings require a new panned fast recipe")
    if pose_at is None:
        from .detail_following_zoom import PannedOverscanPlan, detail_following_pose

        from .smooth_fast_pan import PROFILE, SmoothFastPanCamera, prepare_smooth_fast_pan
        if clock.get("recipe_profile") == PROFILE and not hasattr(self.plan.source_plan, "anchor"):
            camera = SmoothFastPanCamera(self.plan.source_plan, clock, aspect=w/h, peak_zoom=peak_zoom,
                                         segments=pan_segments, mode=pan_mode)
            return prepare_smooth_fast_pan(self.plan, camera, samples_per_interval=samples_per_interval)[0]
        if isinstance(self.plan.source_plan, PannedOverscanPlan):

            def panned_pose(t):
                return detail_following_pose(
                    self.plan.source_plan, clock, t, aspect=w / h, peak_zoom=peak_zoom
                )

            return prepare_camera_exposure(
                self.plan, panned_pose, **clock, samples_per_interval=samples_per_interval
            )

        def pose_at(t):
            pose = fast_zoom_pose(self.plan, clock, t, aspect=w / h, peak_zoom=peak_zoom)
            if not hasattr(self.plan.source_plan, "anchor"):
                return pose
            ax, ay = self.plan.source_plan.anchor
            b = self.plan.depths[0].nominal_bounds
            vw, vh = pose.view.width, pose.view.height
            x = b.x0 + (b.width - vw) * ax
            y = b.y0 + (b.height - vh) * ay
            return CameraPose(Rect(x, y, x + vw, y + vh), pose.zoom)

    return prepare_camera_exposure(self.plan, pose_at, **clock, samples_per_interval=samples_per_interval)


class IntegratedFullFieldCompositor(OverscanCompositor):
    prepare_fast_camera = _prepare_integrated_camera

    def draw(self, view, size, camera_zoom):
        return _draw_integrated(self, view, size, camera_zoom)

    def __init__(
        self,
        plan,
        images,
        *,
        handoff_zoom=1.25,
        anchor=None,
        max_display_pixels=64_000_000,
        declared_final_zoom=None,
    ):
        images = tuple(images)
        if len(images) != len(plan.depths):
            raise ValueError("A real image is required for every planned physical depth")
        for depth, item in zip(plan.depths, images, strict=True):
            if isinstance(item, RegisteredTile) and (
                item.zoom != depth.zoom
                or not _same_rect(item.bounds, depth.full_bounds)
                or item.join_feather
                or item.core
            ):
                raise ValueError("Actual registered tile is not the planned unfeathered full field")
        inputs = tuple(item.image if isinstance(item, RegisteredTile) else item for item in images)
        display = integrate_full_fields(plan, inputs, anchor=anchor, max_display_pixels=max_display_pixels)
        try:
            super().__init__(
                IntegratedFieldPlan(
                    plan, handoff_zoom, declared_final_zoom, tuple(anchor) if anchor is not None else None
                ),
                display,
            )
        finally:
            for image in display:
                image.close()


def prepare_integrated_display_workspace(
    plan, sources, workspace, *, anchor=None, handoff_zoom=1.25, max_display_bytes, declared_final_zoom=None
):
    """Prepare exact display-only derivative files, bounded by explicit disk budget.

    The root source stays byte-identical and is referenced, never duplicated.
    Forward matching and reverse residual propagation hold at most two full source
    images plus one temporary output. Interrupted work fails closed.
    """
    from pathlib import Path
    import json
    import os
    import shutil
    from .semantic_pyramid import sha, pixel, read

    paths = tuple(Path(p).absolute() for p in sources)
    ws = Path(workspace).absolute()
    if (
        len(paths) != len(plan.depths)
        or len(paths) < 2
        or type(max_display_bytes) is not int
        or max_display_bytes <= 0
    ):
        raise ValueError("Explicit source list and display byte budget required")
    if any(p.is_relative_to(ws) or p.is_symlink() for p in paths) or ws.is_symlink():
        raise ValueError("Source paths must be outside derivative workspace")
    ip = IntegratedFieldPlan(
        plan, handoff_zoom, declared_final_zoom, tuple(anchor) if anchor is not None else None
    )
    registered_targets = _uses_registered_targets(plan, anchor)
    anchor = tuple(getattr(plan, "anchor", (0.5, 0.5)) if anchor is None else anchor)
    if len(anchor) != 2 or not all(
        type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in anchor
    ):
        raise ValueError("Invalid integrated world anchor")
    root = plan.depths[0].nominal_bounds
    world = (root.x0 + anchor[0] * root.width, root.y0 + anchor[1] * root.height)
    pins = [{"sha256": sha(p), "size": list(d.output_size)} for p, d in zip(paths, plan.depths, strict=True)]
    intent = {
        "schema": "framerudiments.integrated-display/1",
        "plan_sha256": ip.sha256,
        "sources": pins,
        "anchor": list(anchor),
    }
    manifest = ws / "display.json"
    if manifest.exists():
        saved = read(manifest)
        if saved.get("intent") != intent:
            raise ValueError("Integrated display workspace source/plan changed; use fresh workspace")
    else:
        if ws.exists():
            raise ValueError("Incomplete display workspace; preserve evidence, use new workspace")
        estimate = sum(d.output_size[0] * d.output_size[1] * 3 + 1_048_576 for d in plan.depths[1:])
        peak = max(d.output_size[0] * d.output_size[1] * 3 + 1_048_576 for d in plan.depths[1:])
        if (
            estimate + peak > max_display_bytes
            or shutil.disk_usage(ws.parent).free < estimate + peak + 256 * 1024**2
        ):
            raise ValueError(
                "Integrated display disk preflight exceeds explicit budget or available headroom"
            )
        ws.mkdir()
        # Exact source preflight before writing physical display derivatives.
        for p, d in zip(paths, plan.depths, strict=True):
            with Image.open(p) as im:
                if im.mode != "RGB" or im.size != d.output_size:
                    raise ValueError("Actual opaque native full-field source dimensions required")

        def target(i):
            return ws / f"display-{i:03d}.png"

        def save(im, p):
            temp = p.with_suffix(".new.png")
            im.save(temp, format="PNG")
            if sum(q.stat().st_size for q in ws.glob("*.png")) > max_display_bytes:
                raise ValueError("Integrated display derivative budget exhausted")
            os.replace(temp, p)

        for i in range(1, len(paths)):
            p = paths[0] if i == 1 else target(i - 1)
            with Image.open(p) as parent, Image.open(paths[i]) as child:
                with match_full_field(
                    parent,
                    child,
                    plan.depths[i - 1].full_bounds,
                    plan.depths[i].full_bounds,
                    world,
                    box=plan.depths[i - 1].nominal_crop,
                    field_anchor=_field_target_anchor(plan.depths[i]) if registered_targets else None,
                ) as display:
                    save(display, target(i))
        for i in range(len(paths) - 2, 0, -1):
            with Image.open(target(i)) as parent, Image.open(target(i + 1)) as child:
                with backward_full_field(
                    parent,
                    child,
                    plan.depths[i].full_bounds,
                    plan.depths[i + 1].full_bounds,
                    box=plan.depths[i].nominal_crop,
                ) as display:
                    # Close source handles before Windows atomic replacement.
                    parent.close()
                    child.close()
                    save(display, target(i))
        if [sha(p) for p in paths] != [p["sha256"] for p in pins]:
            raise ValueError("Native source changed during display preparation")
        saved = {"intent": intent, "artifacts": []}
        for i, p in enumerate((paths[0], *(target(j) for j in range(1, len(paths))))):
            with Image.open(p) as im:
                saved["artifacts"].append(
                    {
                        "sha256": sha(p),
                        "pixel_sha256": pixel(im),
                        "size": list(im.size),
                        "file": p.name if i else None,
                    }
                )
        with manifest.open("x", encoding="utf-8") as out:
            json.dump(saved, out, indent=2, allow_nan=False)
    from .semantic_pyramid import _TileCache, ReviewedPyramidCompositor
    from threading import Lock, RLock

    artifacts = []
    if len(saved["artifacts"]) != len(paths):
        raise ValueError("Integrated display receipt count differs")
    for i, (a, d) in enumerate(zip(saved["artifacts"], plan.depths, strict=True)):
        p = paths[0] if i == 0 else ws / f"display-{i:03d}.png"
        if sha(p) != a["sha256"] or (i and a["file"] != p.name):
            raise ValueError("Integrated display derivative changed")
        with Image.open(p) as im:
            if (
                im.mode != "RGB"
                or im.size != d.output_size
                or pixel(im) != a["pixel_sha256"]
                or list(im.size) != a["size"]
            ):
                raise ValueError("Integrated display derivative geometry/pixels changed")
        artifacts.append((p, a["sha256"], a["pixel_sha256"], tuple(a["size"])))

    class IntegratedDisk(ReviewedPyramidCompositor):
        prepare_fast_camera = _prepare_integrated_camera

        def draw(self, view, size, camera_zoom):
            with self._cache_lock:
                if self._closed:
                    raise ValueError("Integrated display compositor is closed")
                return _draw_integrated(self, view, size, camera_zoom)

    obj = IntegratedDisk.__new__(IntegratedDisk)
    obj.plan = ip
    obj.tiles = _TileCache(ip, tuple(artifacts))
    obj._monitor_lock = Lock()
    obj._monitor = None
    obj._cache_lock = RLock()
    obj._closed = False
    return obj


def open_reviewed_integrated_pyramid(
    root_path,
    native_workspace,
    display_workspace,
    *,
    max_display_bytes,
    handoff_zoom=1.25,
    anchor=None,
    declared_final_zoom=None,
):
    """Verify original accepted dyadic chain, then prepare display-only fast default."""
    from .semantic_pyramid import _verify

    plan, artifacts = _verify(root_path, native_workspace)
    return prepare_integrated_display_workspace(
        plan,
        [a[0] for a in artifacts],
        display_workspace,
        max_display_bytes=max_display_bytes,
        handoff_zoom=handoff_zoom,
        anchor=anchor,
        declared_final_zoom=declared_final_zoom,
    )


def open_reviewed_integrated_adaptive(
    root_nominal,
    root_display,
    root_display_sha256,
    native_workspace,
    display_workspace,
    *,
    max_display_bytes,
    handoff_zoom=1.25,
    declared_final_zoom=None,
):
    """Same default display integration for a fully reviewed actual adaptive chain."""
    from .adaptive_zoom import open_reviewed_adaptive

    with open_reviewed_adaptive(root_nominal, root_display, root_display_sha256, native_workspace) as c:
        return prepare_integrated_display_workspace(
            c.plan,
            [a[0] for a in c.tiles.artifacts],
            display_workspace,
            max_display_bytes=max_display_bytes,
            handoff_zoom=handoff_zoom,
            declared_final_zoom=declared_final_zoom,
        )

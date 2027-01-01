"""Detail-following fast zoom geometry from real accepted full-field pixels.

A proposal is not artistic acceptance. No model, source pixels or native
provenance is changed. Replan every descendant from the exact selected crop.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, replace
import hashlib
import math

import numpy as np
from PIL import Image

from .raster_pan_atlas import Rect
from .raster_overscan_zoom import (
    CameraPose,
    OverscanDepth,
    _covers,
    _digest,
    _smoother,
    _size,
    _valid_rect,
    fast_zoom_clock,
    fast_zoom_pose,
    prepare_camera_exposure,
)
from .integrated_full_field import IntegratedFieldPlan


def _pixel_sha(image):
    if image.mode != "RGB":
        raise ValueError("Actual accepted full field must be RGB")
    return hashlib.sha256(f"{image.width}x{image.height}:RGB:".encode() + image.tobytes()).hexdigest()


def _score(image, crop):
    # Area reduction gives cheap model-free coarse form, not semantic recognition.
    with image.crop(crop) as region, region.resize((64, 64), Image.Resampling.BOX) as small:
        a = np.asarray(small, dtype=np.float32)
    luma = a @ np.float32([0.2126, 0.7152, 0.0722])
    contrast = float(np.std(luma))
    edge = float((np.abs(np.diff(luma, axis=0)).mean() + np.abs(np.diff(luma, axis=1)).mean()) / 2)
    visible = float((luma > 24).mean())
    return {
        "contrast": contrast,
        "edge": edge,
        "visible_fraction": visible,
        "score": (edge + 0.05 * contrast) * (0.9 + 0.1 * visible),
    }


@dataclass(frozen=True)
class TargetDecision:
    full_size: tuple[int, int]
    full_pixel_sha256: str
    original_crop: tuple[int, int, int, int]
    selected_crop: tuple[int, int, int, int]
    selected_pixel_sha256: str
    original_metrics: dict
    selected_metrics: dict
    reason: str

    @property
    def anchor(self):
        w, h = self.full_size
        x, y, right, bottom = self.selected_crop
        return x / (w - (right - x)), y / (h - (bottom - y))

    def manifest(self):
        return asdict(self)


def choose_detail_target(
    image,
    nominal_size,
    *,
    authored_crop=None,
    target_locked=False,
    improvement_ratio=1.5,
    center_edge_floor=3.0,
    center_visible_floor=0.3,
    candidate_visible_floor=0.05,
    grid=9,
    border_fraction=0.016,
):
    """Unlocked fast target default: inspect real full field, shift only on low-detail risk.

    Caller may override risk thresholds or lock its exact authored crop. Candidate
    score is a deterministic coarse-detail proxy, never a claim of motif content.
    """
    w, h = _size(nominal_size, even=True)
    if image.size != (2 * w, 2 * h) or image.mode != "RGB":
        raise ValueError("Require real RGB 2x full field with exact nominal aspect")
    if not (
        type(grid) is int
        and 3 <= grid <= 17
        and 1 < improvement_ratio <= 10
        and 0 <= border_fraction < 0.125
        and 0 <= center_edge_floor <= 255
        and 0 <= center_visible_floor <= 1
        and 0 <= candidate_visible_floor <= 1
    ):
        raise ValueError("Invalid bounded target scoring policy")

    def checked(box):
        box = tuple(box)
        if len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError("Exact integer pixel-edge target crop required")
        x, y, r, b = box
        if not (0 <= x <= r <= 2 * w and 0 <= y <= b <= 2 * h and r - x == w and b - y == h):
            raise ValueError("Target crop outside actual full field")
        return box

    original = checked((w // 2, h // 2, 3 * w // 2, 3 * h // 2) if authored_crop is None else authored_crop)
    initial = _score(image, original)
    selected, chosen, reason = original, initial, "center_has_detail"
    if target_locked or authored_crop is not None:
        reason = "authored_target_preserved"
    elif initial["edge"] < center_edge_floor or initial["visible_fraction"] < center_visible_floor:
        mx, my = math.ceil(2 * w * border_fraction), math.ceil(2 * h * border_fraction)
        xs = sorted({round(x) for x in np.linspace(mx, w - mx, grid)} | {original[0]})
        ys = sorted({round(y) for y in np.linspace(my, h - my, grid)} | {original[1]})
        candidates = []
        for x in xs:
            for y in ys:
                crop = checked((x, y, x + w, y + h))
                score = _score(image, crop)
                distance = ((x - original[0]) / w) ** 2 + ((y - original[1]) / h) ** 2
                candidates.append((score["score"] / (1 + 0.1 * distance), -distance, crop, score))
        _, _, best, best_score = max(candidates, key=lambda c: (c[0], c[1], -c[2][0], -c[2][1]))
        if (
            best_score["score"] > max(initial["score"] * improvement_ratio, 0.5)
            and best_score["edge"] >= center_edge_floor
            and best_score["visible_fraction"] >= candidate_visible_floor
        ):
            selected, chosen, reason = best, best_score, "low_detail_target_shift_proposed"
        else:
            reason = "no_supported_improvement"
    with image.crop(selected) as crop:
        selected_sha = _pixel_sha(crop)
    return TargetDecision(
        image.size, _pixel_sha(image), original, selected, selected_sha, initial, chosen, reason
    )


def extract_reviewed_target(image, decision):
    """Exact unblended target crop, not a generated or display-composite image."""
    if image.size != decision.full_size or _pixel_sha(image) != decision.full_pixel_sha256:
        raise ValueError("Actual target parent field changed")
    crop = image.crop(decision.selected_crop)
    if _pixel_sha(crop) != decision.selected_pixel_sha256:
        crop.close()
        raise ValueError("Exact selected target crop changed")
    return crop


@dataclass(frozen=True)
class PannedOverscanPlan:
    depths: tuple[OverscanDepth, ...]
    decisions: tuple[TargetDecision, ...]

    def manifest(self):
        return {
            "schema": "framerudiments.detail-following-overscan/1",
            "depths": [d.manifest() for d in self.depths],
            "target_decisions": [d.manifest() for d in self.decisions],
            "geometry_only": True,
        }

    @property
    def sha256(self):
        return _digest(self.manifest())



@dataclass(frozen=True)
class SweptPannedOverscanPlan(PannedOverscanPlan):
    """Geometry-only, exact expanded/native dyadic grid; real bytes required separately."""

    sweep_receipt_sha256: str

    def manifest(self):
        result = super().manifest()
        result["schema"] = "framerudiments.swept-detail-following-overscan/1"
        result["sweep_receipt_sha256"] = self.sweep_receipt_sha256
        return result


def expanded_swept_plan(integrated, receipt):
    """Replan on exact parent-compatible pixel boundaries without creating pixels."""
    if (receipt.get("schema") != "framerudiments.smooth-fast-pan-sweep/1"
            or receipt.get("geometry_sha256") != integrated.sha256
            or receipt.get("receipt_sha256") != _digest({k:v for k,v in receipt.items() if k != "receipt_sha256"})):
        raise ValueError("Swept geometry receipt does not match the actual starting plan")
    if receipt["fields"][0]["extension_pixels_ltrb"] != [0]*4:
        raise ValueError("Actual wider root source required before camera-first generation")
    from .raster_overscan_zoom import _from_xywh
    depths = []
    for d, r in zip(integrated.depths, receipt["fields"], strict=True):
        if d.ordinal != r["ordinal"] or d.zoom != r["zoom"]:
            raise ValueError("Swept field ordinal or zoom mismatch")
        left, top, right, bottom = r["extension_pixels_ltrb"]
        if any(type(v) is not int or v < 0 or v % 2 for v in (left, top, right, bottom)):
            raise ValueError("Expected exact parent-aligned swept pixel expansion")
        px, py = d.output_size[0]/d.full_bounds.width, d.output_size[1]/d.full_bounds.height
        x, y = d.full_bounds.x0-left/px, d.full_bounds.y0-top/py
        expected = Rect(x, y, d.full_bounds.x1+right/px, d.full_bounds.y1+bottom/py)
        actual = _from_xywh(r["required_full_bounds"])
        from .raster_overscan_zoom import _same_rect
        if not _same_rect(actual, expected):
            raise ValueError("Expanded field is not the exact native pixel grid")
        size = (d.output_size[0]+left+right, d.output_size[1]+top+bottom)
        crop = (d.nominal_crop[0]+left, d.nominal_crop[1]+top,
                d.nominal_crop[2]+left, d.nominal_crop[3]+top)
        if list(size) != r["required_output_size"] or list(crop) != r["required_nominal_crop"]:
            raise ValueError("Expanded native size or crop mismatch")
        depths.append(replace(d, full_bounds=expected, output_size=size, nominal_crop=crop))
    return SweptPannedOverscanPlan(tuple(depths), getattr(integrated.source_plan, "decisions", ()),
                                  receipt["receipt_sha256"])


def plan_detail_following(parent_zoom, parent_bounds, nominal_size, decisions):
    """Build extent for each genuinely selected crop; following field is that crop.

    Geometry-only; require separate exact native full image hashes before
    rendering. Existing fixed-center plan remains available for authored paths.
    """
    root = _valid_rect(parent_bounds)
    w, h = _size(nominal_size, even=True)
    if (
        type(parent_zoom) is not int
        or parent_zoom < 1
        or not math.isclose(root.width / root.height, w / h, rel_tol=1e-8)
    ):
        raise ValueError("Invalid root world scale/aspect")
    decisions = tuple(decisions)
    if not 1 <= len(decisions) <= 40:
        raise ValueError("Need 1..40 actual target decisions")
    depths = [OverscanDepth(0, parent_zoom, root, root, (w, h), (0, 0, w, h))]
    for i, decision in enumerate(decisions, 1):
        if not isinstance(decision, TargetDecision) or decision.full_size != (2 * w, 2 * h):
            raise ValueError("Expected exact actual full field target decision")
        x, y, r, b = decision.selected_crop
        if not (0 <= x < r <= 2 * w and 0 <= y < b <= 2 * h and r - x == w and b - y == h):
            raise ValueError("Invalid actual registered target")
        full = depths[-1].nominal_bounds
        nominal = Rect(
            full.x0 + full.width * x / (2 * w),
            full.y0 + full.height * y / (2 * h),
            full.x0 + full.width * r / (2 * w),
            full.y0 + full.height * b / (2 * h),
        )
        if not _covers(full, nominal):
            raise ValueError("Target outside genuine full field")
        depths.append(
            OverscanDepth(i, parent_zoom * 2**i, nominal, full, (2 * w, 2 * h), decision.selected_crop)
        )
    return PannedOverscanPlan(tuple(depths), decisions)


def detail_following_pose(plan, clock, t, *, aspect, peak_zoom=None, authored_pose=None):
    """Stable squared-quintic pan per log octave, exact reverse and musical clock."""
    if authored_pose is not None:
        return authored_pose(t)
    from .smooth_fast_pan import PROFILE, SmoothFastPanCamera
    if clock.get("recipe_profile") == PROFILE:
        return SmoothFastPanCamera(plan, clock, aspect=aspect, peak_zoom=peak_zoom)(t)
    if (
        t > clock["hold_end_frame"]
        and clock["last_frame"] - clock["hold_end_frame"] == clock["apex_frame"] - clock["first_frame"]
    ):
        t = clock["first_frame"] + clock["last_frame"] - t
    pose = fast_zoom_pose(plan, clock, t, aspect=aspect, peak_zoom=peak_zoom)
    z = pose.zoom
    i = min(len(plan.depths) - 2, max(0, math.floor(math.log2(z / plan.depths[0].zoom))))
    a, b = plan.depths[i : i + 2]
    t = _smoother(math.log2(z / a.zoom)) ** 2
    ax, ay = (a.nominal_bounds.x0 + a.nominal_bounds.x1) / 2, (a.nominal_bounds.y0 + a.nominal_bounds.y1) / 2
    bx, by = (b.nominal_bounds.x0 + b.nominal_bounds.x1) / 2, (b.nominal_bounds.y0 + b.nominal_bounds.y1) / 2
    x, y = ax + (bx - ax) * t, ay + (by - ay) * t
    w, h = pose.view.width, pose.view.height
    return CameraPose(Rect(x - w / 2, y - h / 2, x + w / 2, y + h / 2), z)


def prepare_detail_following_camera(
    plan,
    output_size,
    *,
    authored_pose=None,
    handoff_zoom=1.25,
    declared_final_zoom=None,
    peak_zoom=None,
    samples_per_interval=3,
    pan_segments=None,
    pan_mode="independent-time-quintic-v1",
    **clock_options,
):
    """Preflight actual positive integrated contributions at all shutter samples."""
    w, h = _size(output_size)
    if authored_pose is not None and "recipe_profile" not in clock_options:
        clock_options["recipe_profile"] = "legacy-fast-v1"
    clock = fast_zoom_clock(**clock_options)
    integrated = IntegratedFieldPlan(plan, handoff_zoom, declared_final_zoom)
    from .smooth_fast_pan import PROFILE, SmoothFastPanCamera, prepare_smooth_fast_pan
    if authored_pose is None and clock.get("recipe_profile") == PROFILE:
        if plan.depths[0].output_size[0] < 2*w or plan.depths[0].output_size[1] < 2*h:
            raise ValueError("Require actual nominal source at least 2x output dimensions")
        return prepare_smooth_fast_pan(
            integrated, SmoothFastPanCamera(plan, clock, aspect=w/h, peak_zoom=peak_zoom, segments=pan_segments, mode=pan_mode),
            samples_per_interval=samples_per_interval)[0]

    if pan_segments is not None or pan_mode != "independent-time-quintic-v1":
        raise ValueError("Smooth pan settings require the new explicit recipe profile")

    def pose(t):
        return detail_following_pose(
            plan, clock, t, aspect=w / h, peak_zoom=peak_zoom, authored_pose=authored_pose
        )

    # Each nominal source contains actual 2x output dimensions; inherited
    # coarse integrated contributors retain their native densities by design.
    root = plan.depths[0]
    if root.output_size[0] < 2 * w or root.output_size[1] < 2 * h:
        raise ValueError("Require actual nominal source at least 2x output dimensions")
    return prepare_camera_exposure(integrated, pose, **clock, samples_per_interval=samples_per_interval)


def open_detail_following_compositor(plan, images, **options):
    """Bind actual accepted field bytes before constructing integrated display.

    Caller still verifies native receipts and actual accepted parent lineage;
    pixel identity here prevents accidental use of the prior unpanned stack.
    """
    from .integrated_full_field import IntegratedFullFieldCompositor

    images = tuple(images)
    if len(images) != len(plan.depths) or images[0].size != plan.depths[0].output_size:
        raise ValueError("Missing actual panned source field")
    for image, decision in zip(images[1:], plan.decisions, strict=True):
        with extract_reviewed_target(image, decision):
            pass
    return IntegratedFullFieldCompositor(plan, images, **options)

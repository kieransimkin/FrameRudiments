"""Calibrated clean-frame temporal QA for actual registered camera transitions.

No artistically qualified thresholds are built in. A caller supplies a frozen
policy calibrated on accepted comparable clean footage and separately verifies
fractional viewport coverage, native output provenance and visual motif quality.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Callable, Iterable

import numpy as np
from PIL import Image

from .raster_overscan_zoom import CameraPose


@dataclass(frozen=True)
class TemporalPolicy:
    """All limits in 8-bit RGB mean absolute error, calibrated at exact output scale."""

    output_size: tuple[int, int]
    margin_xy: tuple[int, int]
    patch_size: tuple[int, int]
    motion_absolute: tuple[float, float, float]
    same_view_absolute: tuple[float, float, float]
    boundary_excess: tuple[float, float, float]
    calibration_sha256: str
    neighbor_radius: int = 2
    minimum_neighbors: int = 2

    def __post_init__(self):
        import re

        w, h = self.output_size
        mx, my = self.margin_xy
        pw, ph = self.patch_size
        if (
            any(type(v) is not int for v in (w, h, mx, my, pw, ph))
            or min(w, h, pw, ph) <= 0
            or min(mx, my) < 2
            or w - 2 * mx < pw
            or h - 2 * my < ph
        ):
            raise ValueError("Invalid calibrated output, ROI margin or patch geometry")
        if any(
            len(v) != 3 or any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in v)
            for v in (self.motion_absolute, self.same_view_absolute, self.boundary_excess)
        ):
            raise ValueError("Explicit finite nonnegative calibrated error triples required")
        if not re.fullmatch(r"[a-f0-9]{64}", self.calibration_sha256):
            raise ValueError("Exact calibration evidence SHA-256 required")
        if (
            type(self.neighbor_radius) is not int
            or type(self.minimum_neighbors) is not int
            or not 1 <= self.minimum_neighbors <= 2 * self.neighbor_radius <= 40
        ):
            raise ValueError("Invalid boundary neighbor policy")


def _rgb(frame, policy):
    a = np.asarray(frame, dtype=np.float32)
    w, h = policy.output_size
    if a.shape != (h, w, 3) or not np.isfinite(a).all() or a.min() < 0 or a.max() > 255:
        raise ValueError("Expected finite actual clean RGB frames at calibrated output size")
    return a


def frame_difference(a, b, policy):
    """Mean, 95th-percentile patch mean and maximum patch mean on exact ROI."""
    a, b = _rgb(a, policy), _rgb(b, policy)
    mx, my = policy.margin_xy
    pw, ph = policy.patch_size
    d = np.abs(a - b).mean(2)[my:-my, mx:-mx]
    # Fixed non-overlapping complete patches, identical to the calibrated metric.
    patch = np.array(
        [
            d[y : y + ph, x : x + pw].mean()
            for y in range(0, d.shape[0] - ph + 1, ph)
            for x in range(0, d.shape[1] - pw + 1, pw)
        ]
    )
    return (float(d.mean()), float(np.percentile(patch, 95)), float(patch.max()))


def _compensated_frame(previous, prior_pose, pose, policy):
    """Project destination pixel centers to prior camera's actual world samples.

    Only known scale/translation camera geometry is compensated. ROI must have
    complete actual prior cubic source support; never compare synthetic border
    fills or infer away a content translation. Missing support is a hold.
    """
    import cv2  # Existing optional motion_flow/raster_detail dependency.

    a = _rgb(previous, policy)
    w, h = policy.output_size
    mx, my = policy.margin_xy
    old, new = prior_pose.view, pose.view
    sx, sy = new.width / old.width, new.height / old.height
    tx = (new.x0 - old.x0) * w / old.width + (sx - 1) / 2
    ty = (new.y0 - old.y0) * h / old.height + (sy - 1) / 2
    if (
        sx * (mx) + tx < 1
        or sx * (w - mx - 1) + tx > w - 2
        or sy * (my) + ty < 1
        or sy * (h - my - 1) + ty > h - 2
    ):
        raise ValueError("Calibrated ROI lacks actual prior camera sample support")
    transform = np.array([[sx, 0, tx], [0, sy, ty]], np.float32)
    return cv2.warpAffine(a, transform, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP)


def _unchecked_difference(a, b, policy):
    # Cubic can overshoot. Preserve calibrated old metric without clipping.
    mx, my = policy.margin_xy
    d = np.abs(a - b).mean(2)[my:-my, mx:-mx]
    pw, ph = policy.patch_size
    patches = np.array(
        [
            [d[y : y + ph, x : x + pw].mean() for x in range(0, d.shape[1] - pw + 1, pw)]
            for y in range(0, d.shape[0] - ph + 1, ph)
        ]
    )
    i, j = np.unravel_index(np.argmax(patches), patches.shape)
    return (float(d.mean()), float(np.percentile(patches, 95)), float(patches.max())), (
        mx + j * pw,
        my + i * ph,
    )


def compensated_difference(previous, current, prior_pose, pose, policy):
    """Original camera-warp metric; no clipped overshoot or synthetic borders."""
    return _unchecked_difference(
        _compensated_frame(previous, prior_pose, pose, policy), _rgb(current, policy), policy
    )[0]


def _boundary_attribution(row, neighbors, motion, same, policy):
    """Independent camera-only evidence for each exact failed boundary component."""
    camera = tuple(
        float(v)
        for v in np.array(row["camera_only"]) - np.median([r["camera_only"] for r in neighbors], axis=0)
    )
    failed = [i for i, (v, cap) in enumerate(zip(motion, policy.boundary_excess, strict=True)) if v > cap]
    attributed = all(
        camera[i] > policy.boundary_excess[i]
        and (i != 2 or row["motion_max_patch_position"] == row["camera_only_max_patch_position"])
        for i in failed
    )
    return dict(
        direct_world_excess=same,
        camera_only_excess=camera,
        previous_warp_boundary_pass=_within(motion, policy.boundary_excess)
        and _within(same, policy.boundary_excess),
        warp_failed_components=failed,
        resampling_attribution_pass=attributed,
        passed=_within(same, policy.boundary_excess) and attributed,
    )


def _within(measured, limits):
    return all(a <= b for a, b in zip(measured, limits, strict=True))


def evaluate_clean_camera(
    indexed_poses: Iterable[tuple[int, CameraPose]],
    draw: Callable[[CameraPose, float], np.ndarray],
    policy: TemporalPolicy,
    *,
    complete_camera: bool,
    resampling_attribution_sha256: str | None = None,
):
    """Actual camera poses plus renderer's exact draw at a specified contribution zoom.

    Evaluate actual adjacent frames and current-view renders with the prior
    contribution setting. The callback must use the same real registered
    renderer and exact calibrated output filter, not a fitted transform or an
    alternative transition. Any unsupported view from draw must raise. A partial
    prefix never claims final full-camera readiness. Separate true fractional
    coverage proof remains required even if all measured rows pass.
    """
    if resampling_attribution_sha256 is not None:
        import re

        if not re.fullmatch(r"[a-f0-9]{64}", resampling_attribution_sha256):
            raise ValueError("Exact independently validated resampling attribution policy SHA-256 required")
    poses = tuple(indexed_poses)
    if type(complete_camera) is not bool or len(poses) < 2 or any(type(i) is not int for i, _ in poses):
        raise ValueError("Two or more consecutive actual camera poses required")
    if any(b[0] != a[0] + 1 for a, b in zip(poses, poses[1:])):
        raise ValueError("Actual frame indices must be consecutive")
    rows = []
    crossed = set()
    older = poses[0][1]
    old = _rgb(draw(older, older.zoom), policy)
    for i, pose in poses[1:]:
        current = _rgb(draw(pose, pose.zoom), policy)
        warped = _compensated_frame(old, older, pose, policy)
        motion, motion_pos = _unchecked_difference(warped, current, policy)
        previous_world = _rgb(draw(pose, older.zoom), policy)
        same = frame_difference(previous_world, current, policy)
        if math.floor(math.log2(older.zoom) + 1e-10) != math.floor(math.log2(pose.zoom) + 1e-10):
            crossed.add(i)
        rows.append(
            dict(
                frame=i,
                motion=motion,
                same_view=same,
                motion_pass=_within(motion, policy.motion_absolute),
                same_view_pass=_within(same, policy.same_view_absolute),
            )
        )
        if resampling_attribution_sha256 is not None:
            camera, camera_pos = _unchecked_difference(warped, previous_world, policy)
            rows[-1].update(
                direct_world=same,
                camera_only=camera,
                motion_max_patch_position=motion_pos,
                camera_only_max_patch_position=camera_pos,
            )
        older, old = pose, current
    excess = []
    unassessed = []
    for row in rows:
        i = row["frame"]
        if i not in crossed:
            continue
        neighbors = [
            r
            for r in rows
            if 1 <= abs(i - r["frame"]) <= policy.neighbor_radius and r["frame"] not in crossed
        ]
        # An endpoint boundary has no future adjacent sample; defer rather than
        # reporting fake boundary evidence or borrowing a different octave.
        if len(neighbors) < policy.minimum_neighbors:
            unassessed.append(i)
            continue
        motion = tuple(
            float(v) for v in np.array(row["motion"]) - np.median([r["motion"] for r in neighbors], axis=0)
        )
        same = tuple(
            float(v)
            for v in np.array(row["same_view"]) - np.median([r["same_view"] for r in neighbors], axis=0)
        )
        excess.append(
            dict(
                frame=i,
                motion_excess=motion,
                same_view_excess=same,
                passed=_within(motion, policy.boundary_excess) and _within(same, policy.boundary_excess),
            )
        )
        if resampling_attribution_sha256 is not None:
            excess[-1].update(_boundary_attribution(row, neighbors, motion, same, policy))
    measured_pass = all(r["motion_pass"] and r["same_view_pass"] for r in rows) and all(
        r["passed"] for r in excess
    )
    result = dict(
        schema="framerudiments.clean-camera-temporal/1",
        policy=asdict(policy),
        rows=rows,
        boundary_excess=excess,
        unassessed_boundary_frames=unassessed,
        measured_pass=measured_pass,
        partial_prefix_only=not complete_camera,
        complete_camera_temporal_pass=complete_camera and measured_pass and not unassessed,
        separate_fractional_coverage_and_visual_review_required=True,
    )
    if resampling_attribution_sha256 is not None:
        result.update(
            schema="framerudiments.clean-camera-direct-world/1",
            resampling_attribution_sha256=resampling_attribution_sha256,
            original_warp_boundary_pass=all(r["previous_warp_boundary_pass"] for r in excess),
            unchanged_original_absolute_caps_pass=all(r["motion_pass"] and r["same_view_pass"] for r in rows),
        )
    return result


def clean_compositor_draw(compositor, policy, *, supersample=2):
    """Draw with actual native full-field geometry, then one calibrated downsample."""
    if type(supersample) is not int or supersample < 1:
        raise ValueError("Explicit positive supersampling required")
    size = policy.output_size

    def draw(pose, contribution_zoom):
        actual = compositor.draw(pose.view, tuple(v * supersample for v in size), contribution_zoom)
        rgb = np.uint8(np.rint(np.clip(actual, 0, 255)))
        with Image.fromarray(rgb) as im:
            with im.resize(size, Image.Resampling.LANCZOS) as reduced:
                return np.asarray(reduced, dtype=np.float32)

    return draw

"""Registered, full-viewport overscan zooms and continuous camera exposure.

Geometry and coverage are decided before sampling a pixel. Generation is
separate: supply real full-field RGB images and accepted parent crops from
the owning image workflow. This path has no spatial feather or look-ahead
feedback, and existing atlas modes and saved projects retain their recipes.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Callable, Iterable

import numpy as np
from PIL import Image

from .raster_pan_atlas import Rect, RegisteredTile
from .asset_ipc import ProgressCue, generated_frame_array, start
from .timeline import half_up
from .eased_fast_zoom import EASED_TWO_BEAT, LEGACY_FAST, EasedFastDepthCurve, eased_depth_at, eased_curve
from .smooth_fast_pan import PROFILE as SMOOTH_FAST_PAN

PLAN_SCHEMA = "framerudiments.registered-overscan-plan/1"
CAMERA_SCHEMA = "framerudiments.registered-overscan-camera/1"
COVERAGE_SCHEMA = "framerudiments.registered-overscan-coverage/1"
SHUTTER_DEGREES = 216
INTERVAL_WEIGHTS = (.26, .48, .26)
MAX_DOUBLINGS = 40
# Musical defaults use DanceFlow's native 16 ticks / 64 pips per beat.
FAST_LEG_BEATS = 4  # 64 ticks, 256 pips
FAST_HOLD_PIPS = 32  # half beat, 8 ticks
# Only used when no justified BPM/beat grid is supplied.
FAST_LEG_SECONDS = 2
FAST_HOLD_SECONDS = .2
FAST_SUPERSAMPLE = 2
FAST_VELOCITY_RAMP_SECONDS = Fraction(8, 60)


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def _valid_rect(rect: Rect):
    if (not isinstance(rect, Rect) or not all(_finite(i) for i in rect.xywh())
            or rect.width <= 0 or rect.height <= 0):
        raise ValueError("Expected a finite, nonempty world rectangle.")
    return rect


def _from_xywh(values):
    if not isinstance(values, (list, tuple)) or len(values) != 4 or not all(_finite(i) for i in values):
        raise ValueError("Expected world rectangle [x,y,width,height].")
    x, y, w, h = values
    return _valid_rect(Rect(x, y, x+w, y+h))


def _size(size, *, even=False):
    if (not isinstance(size, (tuple, list)) or len(size) != 2
            or any(type(n) is not int or n <= 0 or (even and n % 2) for n in size)):
        raise ValueError("Expected positive integer size (even dimensions for nominal crops).")
    return tuple(size)


def _smoother(x):
    q = min(1., max(0., x))
    return q*q*q*(10+q*(-15+6*q))


def _covers(outer: Rect, inner: Rect):
    # Geometry is computed in normalized world coordinates. Allow rounding
    # at the exact shared edge only; unlike atlas Rect.contains's default
    # absolute tolerance this never expands a very deep tile materially.
    _valid_rect(outer)
    _valid_rect(inner)
    for a, b in ((outer.x0, inner.x0), (outer.y0, inner.y0),
                 (inner.x1, outer.x1), (inner.y1, outer.y1)):
        tolerance = max(math.ulp(a), math.ulp(b)) * 2
        if a > b + tolerance:
            return False
    return True


def _same_rect(a, b):
    return _covers(a, b) and _covers(b, a)


@dataclass(frozen=True)
class OverscanDepth:
    """One physical depth: nominal content and actual generated coverage."""

    ordinal: int
    zoom: int
    nominal_bounds: Rect
    full_bounds: Rect
    output_size: tuple[int, int]
    nominal_crop: tuple[int, int, int, int]

    def manifest(self):
        return {
            "ordinal": self.ordinal, "zoom": self.zoom,
            "nominal_bounds": list(self.nominal_bounds.xywh()),
            "full_bounds": list(self.full_bounds.xywh()),
            "output_size": list(self.output_size), "nominal_crop": list(self.nominal_crop),
            "parent_ordinal": self.ordinal-1 if self.ordinal else None,
            "parent_source": "previous_accepted_unblended_nominal_crop" if self.ordinal else None,
        }


@dataclass(frozen=True)
class OverscanPlan:
    depths: tuple[OverscanDepth, ...]

    def __post_init__(self):
        if not self.depths or len(self.depths) < 2 or len(self.depths) > MAX_DOUBLINGS+1:
            raise ValueError("Expected one real root and 1..40 overscan depths.")
        root = self.depths[0]
        w, h = _size(root.output_size, even=True)
        if (root.ordinal != 0 or type(root.zoom) is not int or root.zoom < 1
                or not _same_rect(root.full_bounds, root.nominal_bounds)
                or root.nominal_crop != (0, 0, w, h)):
            raise ValueError("Invalid overscan root geometry.")
        for i, (parent, child) in enumerate(zip(self.depths, self.depths[1:]), 1):
            b = parent.nominal_bounds
            nominal = Rect(b.x0+b.width/4, b.y0+b.height/4, b.x1-b.width/4, b.y1-b.height/4)
            if (child.ordinal != i or child.zoom != parent.zoom*2
                    or not _same_rect(child.full_bounds, b) or not _same_rect(child.nominal_bounds, nominal)
                    or child.output_size != (2*w, 2*h) or child.nominal_crop != (w//2, h//2, 3*w//2, 3*h//2)):
                raise ValueError("Invalid actual overscan child geometry.")

    def manifest(self):
        return {"schema": PLAN_SCHEMA, "overscan_linear": 2,
                "geometry_only": True, "depths": [d.manifest() for d in self.depths]}

    @property
    def sha256(self):
        return _digest(self.manifest())

    def weights(self, view: Rect, zoom: float) -> tuple[tuple[int, float], ...]:
        """Pure scale-driven weights; no alpha is returned for clipped views."""
        _valid_rect(view)
        lo, hi = self.depths[0].zoom, self.depths[-1].zoom
        if not _finite(zoom) or not lo <= zoom <= hi:
            raise ValueError("Camera zoom is outside the physical registered depth plan.")
        # At a child's birth (previous nominal zoom), the child contributes
        # zero. At its own nominal zoom it is fully opaque. No future depth
        # can enter early, and push and pull use the identical scalar curve.
        active = [(len(self.depths)-1, 1.)]
        for i in range(1, len(self.depths)):
            if zoom < self.depths[i].zoom:
                ramp = _smoother(math.log2(zoom/self.depths[i-1].zoom))
                active = [(i-1, 1-ramp), (i, ramp)]
                break
        result = tuple((i, alpha) for i, alpha in active if alpha > 0.)
        for i, _ in result:
            if not _covers(self.depths[i].full_bounds, view):
                raise ValueError(
                    f"Full viewport is not covered by registered depth {self.depths[i].zoom}x; "
                    "positive alpha prohibited. Replan or provide a real complete overscan field."
                )
        return result


def plan_overscan_branch(parent_zoom: int, parent_nominal_bounds: Rect,
                         nominal_size: tuple[int, int], doublings: int) -> OverscanPlan:
    """Plan a fixed-centre 2× branch, independent of generation or camera FPS.

    The existing parent is an accepted nominal crop, not a composited frame.
    A child covers that entire parent rectangle and its central crop has
    half the world width/height but the same nominal pixel dimensions.
    """
    root = _valid_rect(parent_nominal_bounds)
    if type(parent_zoom) is not int or parent_zoom < 1:
        raise ValueError("Parent nominal zoom must be a positive integer.")
    if type(doublings) is not int or not 1 <= doublings <= MAX_DOUBLINGS:
        raise ValueError("Overscan branch requires 1..40 successive doublings.")
    w, h = _size(nominal_size, even=True)
    if not math.isclose(root.width/root.height, w/h, rel_tol=1e-8):
        raise ValueError("Parent geometry and native pixel aspect ratio differ.")
    rows = [OverscanDepth(0, parent_zoom, root, root, (w, h), (0, 0, w, h))]
    for i in range(1, doublings+1):
        parent = rows[-1]
        b = parent.nominal_bounds
        nominal = _valid_rect(Rect(b.x0+b.width/4, b.y0+b.height/4,
                                   b.x1-b.width/4, b.y1-b.height/4))
        if not (0 < nominal.width < b.width and 0 < nominal.height < b.height):
            raise ValueError("World precision is exhausted before requested depth.")
        rows.append(OverscanDepth(i, parent.zoom*2, nominal, b, (2*w, 2*h),
                                  (w//2, h//2, 3*w//2, 3*h//2)))
    return OverscanPlan(tuple(rows))


def accepted_nominal_crop(image: Image.Image, depth: OverscanDepth) -> Image.Image:
    """Extract the central unblended crop after external generation QA passes."""
    if image.size != depth.output_size:
        raise ValueError("Real generated output dimensions differ from planned overscan.")
    return image.crop(depth.nominal_crop)


def camera_viewport(center: tuple[float, float], zoom: float, *, aspect: float = 1.) -> Rect:
    """World viewport of an unwarped source: width=1/zoom, height=width/aspect."""
    if (not isinstance(center, (tuple, list)) or len(center) != 2
            or not all(_finite(c) for c in center) or not _finite(zoom) or zoom <= 0
            or not _finite(aspect) or aspect <= 0):
        raise ValueError("Invalid camera centre, zoom or viewport aspect.")
    x, y = center
    w, h = .5/zoom, .5/(zoom*aspect)
    return _valid_rect(Rect(x-w, y-h, x+w, y+h))


@dataclass(frozen=True)
class CameraPose:
    view: Rect
    zoom: float

    def __post_init__(self):
        _valid_rect(self.view)
        if not _finite(self.zoom) or self.zoom <= 0:
            raise ValueError("Camera zoom must be finite and positive.")


@dataclass(frozen=True)
class ExposureSample:
    time_frames: float
    weight: float
    pose: CameraPose
    interval: int | None


@dataclass(frozen=True)
class ExposureFrame:
    frame: int
    samples: tuple[ExposureSample, ...]


def sample_exposure(frame: int, pose_at: Callable[[float], CameraPose], *, fps: float,
                    first_frame: int, last_frame: int, apex_frame: int,
                    hold_end_frame: int | None = None, samples_per_interval: int = 3,
                    wide_turns: tuple[int, ...] | None = None, recipe_profile=None) -> ExposureFrame:
    """Physically evaluate the authored fractional camera path, not nearby rendered frames.

    Time is in frame units, interval centres span the 0.60-frame shutter.
    At the exact apex and any specified hold use only the sharp camera pose.
    The gradual focus return keeps the 9/60-second and 6/60-second durations.
    Exposure beyond the authored endpoints samples the held endpoint.
    """
    end = apex_frame if hold_end_frame is None else hold_end_frame
    wide_turns = (first_frame, last_frame) if wide_turns is None else wide_turns
    if (not _finite(fps) or fps <= 0 or any(type(i) is not int for i in
            (frame, first_frame, last_frame, apex_frame, end))
            or not first_frame <= frame <= last_frame
            or not first_frame <= apex_frame <= end <= last_frame
            or type(samples_per_interval) is not int or not 2 <= samples_per_interval <= 16
            or any(type(t) is not int or not first_frame <= t <= last_frame for t in wide_turns)):
        raise ValueError("Invalid authored exposure clock or shutter subdivisions.")
    if recipe_profile not in (None, LEGACY_FAST, EASED_TWO_BEAT, SMOOTH_FAST_PAN):
        raise ValueError("Unknown fast zoom recipe profile")
    if recipe_profile in (EASED_TWO_BEAT, SMOOTH_FAST_PAN) and frame in (first_frame, last_frame):
        return ExposureFrame(frame, (ExposureSample(float(frame), 1., pose_at(float(frame)), None),))
    radius = max(1, round(9*fps/60))
    wide_radius = max(1, round(6*fps/60))
    distance = max(apex_frame-frame, frame-end, 0)
    sharp = 1-_smoother(distance/radius)
    wide = max((.16*(1-_smoother(abs(frame-turn)/wide_radius)) for turn in wide_turns), default=0.)
    sharp = max(sharp, wide)
    work = []
    if sharp < 1:
        # Equal duration intervals, calibrated interval weights. Midpoint
        # quadrature evaluates the real scale and lateral pose in each.
        for interval, weight in enumerate(INTERVAL_WEIGHTS):
            for j in range(samples_per_interval):
                offset = -.3 + .2*(interval+(j+.5)/samples_per_interval)
                t = min(float(last_frame), max(float(first_frame), frame+offset))
                work.append(ExposureSample(t, (1-sharp)*weight/samples_per_interval, pose_at(t), interval))
    if sharp > 0:
        work.append(ExposureSample(float(frame), sharp, pose_at(float(frame)), None))
    return ExposureFrame(frame, tuple(work))


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class CoverageProof:
    geometry_sha256: str
    frames: tuple[ExposureFrame, ...]
    weights: tuple[tuple[tuple[tuple[int, float], ...], ...], ...]
    recipe_profile: str | None = None

    def manifest(self):
        rows = []
        for frame, weights in zip(self.frames, self.weights, strict=True):
            rows.append({"frame": frame.frame, "samples": [
                {"time_frames": s.time_frames, "weight": s.weight, "interval": s.interval,
                 "viewport": list(s.pose.view.xywh()), "zoom": s.pose.zoom,
                 "alpha": {str(i): a for i, a in w}}
                for s, w in zip(frame.samples, weights, strict=True)]})
        result = {"schema": COVERAGE_SCHEMA, "geometry_sha256": self.geometry_sha256,
                  "geometry_only": True, "full_viewport_coverage": True,
                  "frames": rows}
        if self.recipe_profile is not None:
            result["recipe_profile"] = self.recipe_profile
        return {**result, "coverage_sha256": _digest(result)}


def prove_coverage(plan: OverscanPlan, frames: Iterable[ExposureFrame]) -> CoverageProof:
    """Validate every actual contributing pose in the supplied contiguous range before drawing."""
    frames = tuple(frames)
    if (not frames or any(type(f.frame) is not int for f in frames)
            or any(b.frame != a.frame+1 for a, b in zip(frames, frames[1:]))):
        raise ValueError("Coverage requires a nonempty contiguous authored frame range.")
    all_weights = []
    for frame in frames:
        if (not frame.samples or any(not _finite(s.time_frames) or not _finite(s.weight)
                or s.weight <= 0 or not isinstance(s.pose, CameraPose)
                or (s.interval is not None and (type(s.interval) is not int or s.interval not in (0, 1, 2)))
                for s in frame.samples)
                or not math.isclose(sum(s.weight for s in frame.samples), 1, rel_tol=1e-10)):
            raise ValueError("Invalid exposure sample weights or poses.")
        all_weights.append(tuple(plan.weights(s.pose.view, s.pose.zoom) for s in frame.samples))
    return CoverageProof(plan.sha256, frames, tuple(all_weights))


def prepare_camera_exposure(plan: OverscanPlan, pose_at: Callable[[float], CameraPose], *,
                            fps: float, first_frame: int, last_frame: int, apex_frame: int,
                            hold_end_frame: int | None = None, samples_per_interval: int = 3,
                            wide_turns: tuple[int, ...] | None = None,
                            timing=None, hold_duration=None, recipe_profile=None) -> CoverageProof:
    """Freeze every physical fractional camera sample and prove full shot coverage first.

    Authored boundary positions can use explicit musical unit objects with the
    project's MusicalTiming; physical exposure still samples actual frame time.
    """
    def position(value):
        if isinstance(value, dict):
            if timing is None or timing.fps != fps:
                raise ValueError("Musical camera boundaries require the matching project clock/FPS")
            return half_up(timing.position(value) * timing.fps)
        return value

    first_frame, last_frame, apex_frame = map(position, (first_frame, last_frame, apex_frame))
    hold_end_frame = position(hold_end_frame)
    if wide_turns is not None:
        wide_turns = tuple(map(position, wide_turns))
    if hold_duration is not None:
        if hold_end_frame is not None or timing is None or timing.fps != fps:
            raise ValueError("Choose one hold boundary or duration with matching project clock/FPS")
        from fractions import Fraction
        hold_end_frame = apex_frame + timing.frames(hold_duration, start=Fraction(apex_frame) / Fraction(str(fps)))
    if type(first_frame) is not int or type(last_frame) is not int or last_frame < first_frame:
        raise ValueError("Invalid camera frame range.")
    if last_frame-first_frame > 120000:
        raise ValueError("Prepare bounded camera ranges of at most 120001 frames.")
    frames = (sample_exposure(f, pose_at, fps=fps, first_frame=first_frame, last_frame=last_frame,
                              apex_frame=apex_frame, hold_end_frame=hold_end_frame,
                              samples_per_interval=samples_per_interval, wide_turns=wide_turns, recipe_profile=recipe_profile)
              for f in range(first_frame, last_frame+1))
    proof = prove_coverage(plan, frames)
    return CoverageProof(proof.geometry_sha256, proof.frames, proof.weights, recipe_profile)


def fast_zoom_clock(*, fps=60, first_frame=0, push_duration=None,
                    hold_duration=None, pull_duration=None, timing=None, recipe_profile=None):
    """Default eased two beats push/pull and zero hold on a verified musical clock.

    Pass the verified MusicalTiming (including a unit-valued first frame if
    appropriate). Authored beats/ticks/pips, frames or seconds override
    musical defaults. Only with no justified beat clock use 2s/.2s/2s.
    Round exact cumulative endpoints, not separate approximate durations.
    """
    from .musical_timing import MusicalTiming, rational
    rate = rational(fps)
    if rate <= 0:
        raise ValueError("Fast zoom needs positive FPS")
    timing = timing if timing is not None else MusicalTiming(None, rate)
    if timing.fps != rate:
        raise ValueError("Fast zoom timing must use the output FPS")
    if isinstance(first_frame, dict):
        start = timing.position(first_frame)
    elif type(first_frame) is int and first_frame >= 0:
        start = Fraction(first_frame, 1) / rate
    else:
        raise ValueError("Choose a nonnegative first frame or explicit musical position")
    if start < 0:
        raise ValueError("Fast zoom start must be nonnegative")
    musical = timing.clock is not None
    if recipe_profile is None:
        recipe_profile = (SMOOTH_FAST_PAN if musical and
                          all(x is None for x in (push_duration,hold_duration,pull_duration)) else LEGACY_FAST)
    if recipe_profile not in (EASED_TWO_BEAT, SMOOTH_FAST_PAN, LEGACY_FAST):
        raise ValueError("Unknown fast zoom recipe profile")
    if recipe_profile in (EASED_TWO_BEAT, SMOOTH_FAST_PAN):
        if not musical and (push_duration is None or pull_duration is None):
            raise ValueError("Eased two-beat default requires known tempo or explicit leg durations")
        leg = {"beats": 2}
        dwell = {"frames": 0}
    else:
        leg = {"beats": FAST_LEG_BEATS} if musical else {"seconds": FAST_LEG_SECONDS}
        dwell = {"pips": FAST_HOLD_PIPS} if musical else {"seconds": FAST_HOLD_SECONDS}
    spans = (push_duration if push_duration is not None else leg,
             hold_duration if hold_duration is not None else dwell,
             pull_duration if pull_duration is not None else leg)
    exact = [start]
    for duration in spans:
        delta = timing.duration(duration, start=exact[-1])
        if delta < 0:
            raise ValueError("Fast zoom durations cannot be negative")
        exact.append(exact[-1] + delta)
    first, apex, hold_end, last = (half_up(value * rate) for value in exact)
    if not first < apex <= hold_end < last:
        raise ValueError("Fast zoom legs need at least one frame each")
    clock = {"fps": float(rate), "first_frame": first, "apex_frame": apex,
             "hold_end_frame": hold_end, "last_frame": last}
    if recipe_profile in (EASED_TWO_BEAT, SMOOTH_FAST_PAN):
        clock["recipe_profile"] = recipe_profile
    return clock


def _fast_travel(t, length, fps):
    """Integrated raised-cosine acceleration/deceleration in log depth.

    Sample the same integer-frame camera recipe then interpolate fractional
    exposures in log2, preserving the actual validated authored path.
    """
    ramp = min(length / 2, max(1, round(float(FAST_VELOCITY_RAMP_SECONDS)*fps)))
    def at(i):
        if i > length-ramp:
            return 1-at(length-i)
        if i <= ramp:
            return .5*(i-ramp/math.pi*math.sin(math.pi*i/ramp))/(length-ramp)
        return (i-ramp/2)/(length-ramp)
    t = min(float(length), max(0., t))
    i = math.floor(t)
    return at(i) if i == length else at(i)+(at(i+1)-at(i))*(t-i)


def fast_zoom_pose(plan, clock, t, *, aspect, peak_zoom=None):
    """Fixed-centre, log-depth push/hold/pull; never spin or change geometry."""
    root = plan.depths[0]
    peak_zoom = plan.depths[-1].zoom if peak_zoom is None else peak_zoom
    if (not _finite(t) or not _finite(aspect) or aspect <= 0 or not _finite(peak_zoom)
            or not root.zoom < peak_zoom <= plan.depths[-1].zoom):
        raise ValueError("Invalid fast zoom pose, aspect or authored peak")
    first, apex, hold, last = (clock[k] for k in ("first_frame", "apex_frame", "hold_end_frame", "last_frame"))
    if not first < apex <= hold < last:
        raise ValueError("Invalid fast zoom clock")
    if clock.get("recipe_profile") in (EASED_TWO_BEAT, SMOOTH_FAST_PAN):
        if clock.get("recipe_profile") == SMOOTH_FAST_PAN:
            curve = EasedFastDepthCurve(math.log2(peak_zoom/root.zoom), apex-first, clock["fps"])
            coordinate = t-first if t <= apex else apex-first if t <= hold else (apex-first)*(last-t)/(last-hold)
            depth = curve.depth(coordinate)
        else:
            depth = eased_depth_at(plan, clock, t, peak_zoom)
        fraction = depth/math.log2(peak_zoom/root.zoom)
    elif t <= apex:
        fraction = _fast_travel(t-first, apex-first, clock["fps"])
    elif t <= hold:
        fraction = 1.
    else:
        fraction = 1-_fast_travel(t-hold, last-hold, clock["fps"])
    # Explicit endpoint values avoid tiny rounding excursions beyond coverage.
    zoom = root.zoom if fraction == 0 else peak_zoom if fraction == 1 else (
        root.zoom*2**depth if clock.get("recipe_profile") in (EASED_TWO_BEAT, SMOOTH_FAST_PAN)
        else root.zoom*(peak_zoom/root.zoom)**fraction)
    b = root.nominal_bounds
    width = min(b.width, b.height*aspect)*(root.zoom/zoom)
    height = width/aspect
    x, y = (b.x0+b.x1)/2, (b.y0+b.y1)/2
    return CameraPose(Rect(x-width/2, y-height/2, x+width/2, y+height/2), zoom)


class OverscanCompositor:
    """One real opaque registered image per depth; full-viewport blend by scale.

    New fast-zoom branches use this path. The caller supplies actual output
    images in plan order; geometry-only planning does not generate imagery.
    """

    def __init__(self, plan: OverscanPlan, images: Iterable[Image.Image | RegisteredTile]):
        self.plan = plan
        tiles = []
        images = tuple(images)
        if len(images) != len(plan.depths):
            raise ValueError("A real image is required for every planned physical depth.")
        for depth, item in zip(plan.depths, images, strict=True):
            if isinstance(item, RegisteredTile):
                if (item.zoom != depth.zoom or not _same_rect(item.bounds, depth.full_bounds)
                        or item.join_feather or item.core):
                    raise ValueError("Actual registered tile is not the planned unfeathered full field.")
                image = item.image
            else:
                image = item
            if (image.size != depth.output_size or image.mode not in ("RGB", "RGBA")
                    or (image.mode == "RGBA" and image.getchannel("A").getextrema() != (255, 255))):
                raise ValueError("Expected real opaque RGB data at exact registered image dimensions.")
            tiles.append(RegisteredTile(depth.full_bounds, depth.zoom, image))
        self.tiles = tuple(tiles)
        self._monitor_lock = Lock()
        self._monitor = None

    def draw(self, view: Rect, size: tuple[int, int], camera_zoom: float):
        """Proof precedes every whole-image sample; a clipped child cannot be painted."""
        width, height = _size(size)
        _valid_rect(view)
        if not math.isclose(view.width/view.height, width/height, rel_tol=1e-7):
            raise ValueError("Viewport and output aspect differ; use camera_viewport for native geometry.")
        weights = self.plan.weights(view, camera_zoom)
        # Recheck actual tile metadata, not just the declared plan, before
        # ANY sample. An externally mutated tile must never create clipping.
        for i, _ in weights:
            t, d = self.tiles[i], self.plan.depths[i]
            if (t.zoom != d.zoom or t.image.size != d.output_size or t.join_feather or t.core
                    or not _same_rect(t.bounds, d.full_bounds) or not _covers(t.bounds, view)):
                raise ValueError("Actual registered image differs from proven depth geometry.")
        result = None
        for i, alpha in weights:
            tile = self.tiles[i]
            pixels = tile.sample_continuous(tile.projected(view, width, height),
                                            (0, 0, width, height)).astype(np.float32)
            if len(weights) == 1:
                return pixels
            if result is None:
                result = pixels * alpha
            else:
                result += pixels * alpha
        return result

    def prepare(self, frames: Iterable[ExposureFrame]) -> CoverageProof:
        return prove_coverage(self.plan, frames)

    def prepare_camera(self, pose_at: Callable[[float], CameraPose], **clock) -> CoverageProof:
        return prepare_camera_exposure(self.plan, pose_at, **clock)

    def prepare_fast_camera(self, output_size, *, pose_at=None, peak_zoom=None,
                            fps=60, first_frame=0, push_duration=None,
                            hold_duration=None, pull_duration=None, timing=None,
                            samples_per_interval=3, recipe_profile=None):
        """New fast-shot path with proven timing, unchanged strict coverage."""
        w, h = _size(output_size)
        clock = fast_zoom_clock(fps=fps, first_frame=first_frame, push_duration=push_duration,
                                hold_duration=hold_duration, pull_duration=pull_duration, timing=timing,
                                recipe_profile=LEGACY_FAST if pose_at is not None and recipe_profile is None else recipe_profile)
        if pose_at is None:
            def pose_at(t):
                return fast_zoom_pose(self.plan, clock, t, aspect=w/h, peak_zoom=peak_zoom)
        return prepare_camera_exposure(self.plan, pose_at, **clock, samples_per_interval=samples_per_interval)

    def render_fast_prepared(self, proof, frame_index, output_size, *, supersample=FAST_SUPERSAMPLE):
        """Render actual subframe geometry at 2x by default; downsample once."""
        return self.render_prepared(proof, frame_index, output_size, supersample=supersample)

    def render_prepared(self, proof: CoverageProof, frame_index: int, size: tuple[int, int], *, supersample=1):
        """Sample an accepted geometry proof, with squared-RGB exposure integration."""
        width, height = _size(size)
        if type(supersample) is not int or not 1 <= supersample <= 4:
            raise ValueError("Supersampling needs an explicit integer factor 1..4")
        if proof.geometry_sha256 != self.plan.sha256 or not 0 <= frame_index < len(proof.frames):
            raise ValueError("Coverage proof is for another geometry or frame range.")
        with self._monitor_lock:
            monitor = self._monitor
            if monitor is None or monitor["proof"] is not proof or monitor["size"] != (tuple(size), supersample):
                monitor = {"proof": proof, "size": (tuple(size), supersample), "done": set(),
                           "cue": ProgressCue("FrameRudiments registered overscan"),
                           "last": float("-inf"), "failed": False}
                self._monitor = monitor
                start()
                monitor["cue"].report("running", 0, len(proof.frames))
        try:
            pixels = self._render_frame(proof, frame_index, (width*supersample, height*supersample))
            if supersample != 1:
                # Composite/expose the complete high-resolution viewport first;
                # downsample only the final image. Never upscale a preview.
                with Image.fromarray(np.rint(np.clip(pixels, 0, 255)).astype(np.uint8)) as full:
                    with full.resize((width, height), Image.Resampling.LANCZOS) as output:
                        pixels = np.asarray(output, dtype=np.float32).copy()
        except BaseException:
            with self._monitor_lock:
                if not monitor["failed"] and len(monitor["done"]) < len(proof.frames):
                    monitor["failed"] = True
                    monitor["cue"].report("failed", len(monitor["done"]), len(proof.frames))
            raise
        with self._monitor_lock:
            if not monitor["failed"] and frame_index not in monitor["done"]:
                monitor["done"].add(frame_index)
                count = len(monitor["done"])
                now = monotonic()
                complete = count == len(proof.frames)
                if complete or count == 1 or now - monitor["last"] >= 1.0:
                    generated_frame_array(pixels, proof.frames[frame_index].frame)
                    monitor["cue"].report("completed" if complete else "running", count, len(proof.frames))
                    monitor["last"] = now
        return pixels

    def _render_frame(self, proof, frame_index, size):
        frame = proof.frames[frame_index]
        # Revalidate all contributions first, including a forged/stale proof,
        # before any sample is rendered.
        current = prove_coverage(self.plan, (frame,))
        if current.weights[0] != proof.weights[frame_index]:
            raise ValueError("Coverage proof weights differ from actual geometry.")
        if len(frame.samples) == 1:
            s = frame.samples[0]
            return self.draw(s.pose.view, size, s.pose.zoom)
        linear = proof.recipe_profile in (EASED_TWO_BEAT, SMOOTH_FAST_PAN)
        energy = None
        for s in frame.samples:
            pixels = self.draw(s.pose.view, size, s.pose.zoom)
            part = (pixels if linear else np.square(pixels)) * s.weight
            if energy is None:
                energy = part
            else:
                energy += part
        return energy if linear else np.sqrt(energy)


def _read_camera(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(16*1024*1024+1)
    if len(raw) > 16*1024*1024:
        raise ValueError("Camera proof manifest exceeds 16 MiB.")
    def unique(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError("Duplicate camera proof key.")
            out[k] = v
        return out
    def nonfinite(_):
        raise ValueError("Nonfinite camera proof value.")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)


def main(argv=None):
    """No-model command for depth plans and actual fractional geometry proof."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--parent-zoom", type=int, required=True)
    plan.add_argument("--parent-bounds", type=float, nargs=4, required=True, metavar=("X","Y","W","H"))
    plan.add_argument("--nominal-size", type=int, nargs=2, required=True)
    plan.add_argument("--doublings", type=int, required=True)
    fast = sub.add_parser("fast-plan", help="Prove new fast-shot default geometry and timing; no generation")
    fast.add_argument("--parent-zoom", type=int, required=True)
    fast.add_argument("--parent-bounds", type=float, nargs=4, required=True)
    fast.add_argument("--nominal-size", type=int, nargs=2, required=True)
    fast.add_argument("--doublings", type=int, required=True)
    fast.add_argument("--output-size", type=int, nargs=2, required=True)
    fast.add_argument("--fps", type=float, default=60)
    first = fast.add_mutually_exclusive_group()
    first.add_argument("--first-frame", type=int)
    for unit in ("beats", "ticks", "pips"):
        first.add_argument(f"--start-{unit}")
    fast.add_argument("--bpm", type=float, help="Explicit justified BPM; musical defaults when supplied")
    fast.add_argument("--peak-zoom", type=float)
    fast.add_argument("--recipe-profile", choices=(EASED_TWO_BEAT, SMOOTH_FAST_PAN, LEGACY_FAST))
    for stage in ("push", "hold", "pull"):
        group = fast.add_mutually_exclusive_group()
        for unit in ("beats", "ticks", "pips", "frames", "seconds"):
            group.add_argument(f"--{stage}-{unit}")
    proof = sub.add_parser("prove")
    proof.add_argument("camera_manifest", help="Actual authored fractional camera poses and geometry")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            result = plan_overscan_branch(args.parent_zoom, _from_xywh(args.parent_bounds),
                                          args.nominal_size, args.doublings).manifest()
        elif args.command == "fast-plan":
            p = plan_overscan_branch(args.parent_zoom, _from_xywh(args.parent_bounds), args.nominal_size, args.doublings)
            w, h = _size(args.output_size)
            from .musical_timing import MusicalTiming
            from .timeline import BeatClock
            timing = MusicalTiming(BeatClock(bpm=args.bpm), args.fps) if args.bpm is not None else None
            def explicit(stage, units):
                for unit in units:
                    value = getattr(args, f"{stage}_{unit}")
                    if value is not None:
                        return {unit:value}
                return None
            start = explicit("start", ("beats","ticks","pips"))
            units = ("beats","ticks","pips","frames","seconds")
            clock = fast_zoom_clock(fps=args.fps, timing=timing,
                                    first_frame=start if start is not None else (args.first_frame or 0),
                                    push_duration=explicit("push",units), hold_duration=explicit("hold",units),
                                    pull_duration=explicit("pull",units),recipe_profile=args.recipe_profile)
            proof = prepare_camera_exposure(p, lambda t: fast_zoom_pose(p, clock, t, aspect=w/h,
                                               peak_zoom=args.peak_zoom), **clock)
            result = {"geometry": p.manifest(), "clock": clock, "output_size": [w,h],
                      "composite_size": [w*FAST_SUPERSAMPLE,h*FAST_SUPERSAMPLE],
                      "supersample": FAST_SUPERSAMPLE, "proof": proof.manifest()}
            if clock.get("recipe_profile") in (EASED_TWO_BEAT, SMOOTH_FAST_PAN):
                if clock["recipe_profile"] == SMOOTH_FAST_PAN:
                    from .smooth_fast_pan import SmoothFastPanCamera
                    result["recipe"] = SmoothFastPanCamera(p, clock, aspect=args.nominal_size[0]/args.nominal_size[1],
                                                          peak_zoom=args.peak_zoom).manifest()
                else:
                    result["recipe"] = eased_curve(p,clock,args.peak_zoom or p.depths[-1].zoom).manifest()
        else:
            data = _read_camera(args.camera_manifest)
            if data.get("schema") != CAMERA_SCHEMA:
                raise ValueError("Unsupported camera proof manifest.")
            p = plan_overscan_branch(data["parent_zoom"], _from_xywh(data["parent_bounds"]),
                                     data["nominal_size"], data["doublings"])
            frames = [ExposureFrame(f["frame"], tuple(ExposureSample(
                s["time_frames"], s["weight"], CameraPose(_from_xywh(s["viewport"]), s["zoom"]),
                s["interval"]) for s in f["samples"])) for f in data["frames"]]
            # Require the complete authored clock and exact canonical shutter
            # schedule; a partial or integer-only frame trace is not proof.
            clock = data["clock"]
            expected = prepare_camera_exposure(p, lambda _: CameraPose(
                p.depths[0].full_bounds, p.depths[0].zoom), **clock)
            def signatures(fs):
                return tuple((f.frame, tuple((s.time_frames, s.weight, s.interval)
                                             for s in f.samples)) for f in fs)
            if signatures(frames) != signatures(expected.frames):
                raise ValueError("Actual poses do not cover the complete fractional exposure schedule.")
            actual = prove_coverage(p, frames)
            result = CoverageProof(actual.geometry_sha256, actual.frames, actual.weights, clock.get("recipe_profile")).manifest()
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

"""Camera-first C2 fast pans and conservative swept-field geometry preflight.

The path is independent of field boundaries. A plan is not accepted imagery:
all reported required pixels must actually be generated and registered, then
native exposure coverage and visual review must pass before encoding.
"""
from dataclasses import dataclass
import math

from .eased_fast_zoom import EasedFastDepthCurve, _smoother
from .raster_pan_atlas import Rect

PROFILE = "raised-cosine-2beat-smooth-pan-v2"
INDEPENDENT = "independent-time-quintic-v1"
WIDE_REUSE = "verified-wide-time-quintic-reuse-v1"
DEPTH_REUSE = "verified-bounded-depth-hermite-reuse-v1"
DEFAULT_WINDOW_SECONDS = 37 / 60


@dataclass(frozen=True)
class PanSegment:
    start: float
    end: float
    dx: float
    dy: float
    power: int = 1

    def __post_init__(self):
        if (not all(math.isfinite(x) for x in (self.start, self.end, self.dx, self.dy))
                or not 0 <= self.start < self.end or self.power not in (1, 2)):
            raise ValueError("Invalid independent pan interval or delta")

    def manifest(self):
        return [self.start, self.end, self.dx, self.dy, self.power]


def _center(bounds):
    return (bounds.x0+bounds.x1)/2, (bounds.y0+bounds.y1)/2


def _pan_deltas(plan, peak):
    root = plan.depths[0].zoom
    for a, b in zip(plan.depths, plan.depths[1:]):
        if b.zoom > peak:
            break
        ax, ay = _center(a.nominal_bounds)
        bx, by = _center(b.nominal_bounds)
        if ax != bx or ay != by:
            yield math.log2(a.zoom/root), bx-ax, by-ay


def _inverse(curve, depth):
    depth = max(0., min(curve.octaves, depth))
    lo, hi = 0., float(curve.push_frames)
    target = curve.depth_mass(depth)
    for _ in range(55):
        mid = (lo+hi)/2
        if curve.time_mass(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo+hi)/2


class ReallocatedDepthCurve(EasedFastDepthCurve):
    """Only for explicit reuse candidates. New camera-first plans keep original zoom speed."""
    def __init__(self, octaves, push_frames, fps, starts, *, mass, pre, post):
        object.__setattr__(self, "pre", pre)
        object.__setattr__(self, "post", post)
        super().__init__(octaves, push_frames, fps, starts, pan_bonus_seconds=mass/60)

    def bonus_mass(self, d):
        return self.pan_bonus_seconds*self.fps*sum(
            _smoother((d-i+self.pre)/(1+self.pre+self.post)) for i in self.pan_starts)


def _hermite_fraction(s, e=.6):
    """C2 correction near the end of the old squared cubic pan."""
    s = max(0., min(1., s))
    g = s*s*(3-2*s)
    if s <= 1-e or s >= 1:
        return g*g
    a = 1-e
    g = a*a*(3-2*a)
    gp, gpp = 6*a*(1-a), 6-12*a
    c0, c1, c2 = g*g, 2*g*gp*e, (gp*gp+g*gpp)*e*e
    # Quintic Hermite: f(1)=1, f'(1)=f''(1)=0.
    A, B, C = 1-c0-c1-c2, -c1-2*c2, -2*c2
    c3, c4, c5 = 10*A-4*B+C/2, -15*A+7*B-C, 6*A-3*B+C/2
    u = (s-a)/e
    return c0+u*(c1+u*(c2+u*(c3+u*(c4+u*c5))))


class SmoothFastPanCamera:
    def __init__(self, plan, clock, *, aspect, peak_zoom=None, segments=None, mode=INDEPENDENT):
        self.plan, self.clock, self.aspect = plan, dict(clock), aspect
        self.peak = plan.depths[-1].zoom if peak_zoom is None else peak_zoom
        root = plan.depths[0]
        if not (math.isfinite(aspect) and aspect > 0 and root.zoom < self.peak <= plan.depths[-1].zoom):
            raise ValueError("Invalid smooth fast camera geometry")
        length = clock["apex_frame"]-clock["first_frame"]
        if not 0 < length or not clock["apex_frame"] <= clock["hold_end_frame"] < clock["last_frame"]:
            raise ValueError("Invalid camera clock")
        self.deltas = tuple(_pan_deltas(plan, self.peak))
        starts = tuple(x[0] for x in self.deltas)
        stops, fps = math.log2(self.peak/root.zoom), clock["fps"]
        self.mode = mode
        if mode == INDEPENDENT:
            self.curve = EasedFastDepthCurve(stops, length, fps, pan_bonus_seconds=0.)
            if segments is None:
                # Proposed authoring windows are fixed in time, not sampled
                # from current depth. Artists may supply their own exact segments.
                window = min(length, DEFAULT_WINDOW_SECONDS*fps)
                segments = []
                for i, dx, dy in self.deltas:
                    midpoint = _inverse(self.curve, i+.5)
                    lo = min(length-window, max(0., midpoint-window/2))
                    segments.append(PanSegment(lo, lo+window, dx, dy))
        elif mode == WIDE_REUSE:
            self.curve = ReallocatedDepthCurve(stops, length, fps, starts, mass=16, pre=1.5, post=1.)
            if segments is not None:
                raise ValueError("Reuse profile has fixed verified params")
            segments = [PanSegment(_inverse(self.curve, i-1.5), _inverse(self.curve, i+2), dx, dy, 2)
                        for i, dx, dy in self.deltas]
        elif mode == DEPTH_REUSE:
            self.curve = ReallocatedDepthCurve(stops, length, fps, starts, mass=6, pre=.15, post=.15)
            if segments is not None:
                raise ValueError("Reuse profile has fixed verified params")
            segments = []
        else:
            raise ValueError("Unknown smooth pan profile; never substitute legacy")
        self.segments = tuple(s if isinstance(s, PanSegment) else PanSegment(*s) for s in segments)
        if any(s.end > length for s in self.segments):
            raise ValueError("Pan segment extends beyond inward leg")

    def __call__(self, t):
        from .raster_overscan_zoom import CameraPose
        first, apex, hold, last = (self.clock[k] for k in ("first_frame", "apex_frame", "hold_end_frame", "last_frame"))
        length = self.curve.push_frames
        u = min(float(length), max(0., t-first if t <= apex else length if t <= hold
                                    else length*(last-t)/(last-hold)))
        d = self.curve.depth(u)
        root = self.plan.depths[0]
        zoom = root.zoom if d == 0 else self.peak if d == self.curve.octaves else root.zoom*2**d
        x, y = _center(root.nominal_bounds)
        if self.mode == DEPTH_REUSE:
            for i, dx, dy in self.deltas:
                f = _hermite_fraction(d-i)
                x += f*dx
                y += f*dy
        else:
            for s in self.segments:
                f = _smoother((u-s.start)/(s.end-s.start))**s.power
                x += f*s.dx
                y += f*s.dy
        w = min(root.nominal_bounds.width, root.nominal_bounds.height*self.aspect)*root.zoom/zoom
        h = w/self.aspect
        return CameraPose(Rect(x-w/2, y-h/2, x+w/2, y+h/2), zoom)

    def manifest(self):
        curve = self.curve.manifest()
        if self.mode != INDEPENDENT:
            curve["mass_window_pre_octaves"] = self.curve.pre
            curve["mass_window_post_octaves"] = self.curve.post
        return {"profile": PROFILE, "pan_mode": self.mode, "clock": dict(self.clock),
                "peak_zoom": self.peak, "aspect": self.aspect,
                "segments": [s.manifest() for s in self.segments],
                "depth_deltas": [list(v) for v in self.deltas],
                "zoom_time_mass": curve,
                "endpoint_mirrored": True, "camera_independent_of_field_zoom": self.mode == INDEPENDENT}


def swept_pan_requirements(integrated, camera, *, dense_samples_per_frame=100, samples_per_interval=3):
    """Exact positive exposure contributors plus dense timeline sweep; no missing-pixel clipping.

    Retain all positive alphas before effective alpha discard conservatively.
    Pixel expansions are rounded outward on each registered field's native grid.
    This is a planning receipt only, not a generated coverage assertion.
    """
    from .raster_overscan_zoom import _covers, _digest, sample_exposure
    if type(dense_samples_per_frame) is not int or not 100 <= dense_samples_per_frame <= 1000:
        raise ValueError("Dense camera sweep needs at least 100 samples/frame")
    clock = camera.clock
    first, last = clock["first_frame"], clock["last_frame"]
    if (last-first)*dense_samples_per_frame > 1_000_000:
        raise ValueError("Bounded fast pan sweep budget exceeded")
    needed = [None]*len(integrated.depths)
    counts = {"exposure_samples": 0, "exposure_contributors": 0, "dense_samples": 0, "dense_contributors": 0}

    def sample(pose, kind):
        counts[kind+"_samples"] += 1
        for i, alpha in enumerate(integrated.alphas(pose.zoom)):
            if alpha <= 0:
                continue
            counts[kind+"_contributors"] += 1
            v = pose.view
            needed[i] = v if needed[i] is None else needed[i].union(v)

    for i in range(first, last+1):
        frame = sample_exposure(i, camera, **clock, samples_per_interval=samples_per_interval)
        for s in frame.samples:
            if s.weight > 0:
                sample(s.pose, "exposure")
    for k in range((last-first)*dense_samples_per_frame+1):
        sample(camera(first+k/dense_samples_per_frame), "dense")
    fields = []
    # Ensure each expanded child field can inherit from a real parent full
    # field, working backward from the deepest required footprint.
    for i in range(len(needed)-1, -1, -1):
        depth = integrated.depths[i]
        old = depth.full_bounds
        target = old if needed[i] is None else old.union(needed[i])
        px, py = depth.output_size[0]/old.width, depth.output_size[1]/old.height
        extensions = (0, 0, 0, 0) if _covers(old, target) else (
            2*max(0, math.ceil((old.x0-target.x0)*px/2)), 2*max(0, math.ceil((old.y0-target.y0)*py/2)),
            2*max(0, math.ceil((target.x1-old.x1)*px/2)), 2*max(0, math.ceil((target.y1-old.y1)*py/2)))
        left, top, right, bottom = extensions
        bound = Rect(old.x0-left/px, old.y0-top/py, old.x1+right/px, old.y1+bottom/py)
        if i:
            # Same-world parent pixels must cover the entire expanded child.
            needed[i-1] = bound if needed[i-1] is None else needed[i-1].union(bound)
        crop = depth.nominal_crop
        fields.append({"ordinal": i, "zoom": depth.zoom,
                       "required_full_bounds": list(bound.xywh()),
                       "required_output_size": [depth.output_size[0]+left+right, depth.output_size[1]+top+bottom],
                       "required_nominal_crop": [crop[0]+left,crop[1]+top,crop[2]+left,crop[3]+top],
                       "extension_pixels_ltrb": list(extensions), "existing_covers": not any(extensions)})
    fields.reverse()
    result = {"schema": "framerudiments.smooth-fast-pan-sweep/1", "camera": camera.manifest(),
              "geometry_sha256": integrated.sha256, "fields": fields, **counts,
              "existing_geometry_covers": all(x["existing_covers"] for x in fields),
              "requires_real_source_expansion": any(not x["existing_covers"] for x in fields),
              "dense_samples_per_frame": dense_samples_per_frame, "geometry_only": True}
    result["receipt_sha256"] = _digest(result)
    return result


def prepare_smooth_fast_pan(integrated, camera, *, dense_samples_per_frame=100, samples_per_interval=3):
    """No implicit alternative when the chosen path requires real expansion."""
    from .raster_overscan_zoom import prepare_camera_exposure
    receipt = swept_pan_requirements(integrated, camera, dense_samples_per_frame=dense_samples_per_frame,
                                     samples_per_interval=samples_per_interval)
    if not receipt["existing_geometry_covers"]:
        raise ValueError("Smooth camera swept coverage requires real registered field expansion; "
                         "plan from camera first or explicitly review an existing-field reuse candidate")
    proof = prepare_camera_exposure(integrated, camera, **camera.clock, samples_per_interval=samples_per_interval)
    return proof, receipt


def select_reused_smooth_pan(integrated, clock, *, aspect, peak_zoom=None, segments=None):
    """Report an explicit existing-field reuse candidate, never silently choose legacy.

    Caller must record the selected mode, proof and visual approval. If even
    the bounded C2 alternative fails, return the camera-first expansion plan.
    """
    attempts = []
    camera = SmoothFastPanCamera(integrated.source_plan, clock, aspect=aspect,
                                 peak_zoom=peak_zoom, segments=segments)
    initial = swept_pan_requirements(integrated, camera)
    attempts.append(initial)
    if initial["existing_geometry_covers"]:
        return camera, {"selected": initial, "attempts": attempts, "requires_visual_review": True}
    for mode in (WIDE_REUSE, DEPTH_REUSE):
        try:
            candidate = SmoothFastPanCamera(integrated.source_plan, clock, aspect=aspect,
                                           peak_zoom=peak_zoom, mode=mode)
            proof = swept_pan_requirements(integrated, candidate)
        except ValueError as exc:
            attempts.append({"pan_mode": mode, "reason": str(exc)})
            continue
        attempts.append(proof)
        if proof["existing_geometry_covers"]:
            return candidate, {"selected": proof, "attempts": attempts, "requires_visual_review": True}
    return camera, {"selected": initial, "attempts": attempts, "requires_real_source_expansion": True,
                    "requires_visual_review": True}

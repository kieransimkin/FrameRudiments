"""Named analytic fast zoom replay, independent of model and creative prompt."""

from __future__ import annotations

from dataclasses import dataclass
import math

EASED_TWO_BEAT = "raised-cosine-2beat-v1"
LEGACY_FAST = "legacy-fast-v1"
RAMP_SECONDS = 7 / 60
PAN_BONUS_SECONDS = 4 / 60


def _smoother(x):
    x = min(1.0, max(0.0, x))
    return x * x * x * (10 + x * (-15 + 6 * x))


@dataclass(frozen=True)
class EasedFastDepthCurve:
    """Analytic raised-cosine time mass and quintic mass at actual pan intervals.

    Values are relative to the push leg; the pull exactly reverses the push
    coordinate with its own rounded duration. No model or frame interpolation.
    """

    octaves: float
    push_frames: int
    fps: float
    pan_starts: tuple[float, ...] = ()
    ramp_seconds: float = RAMP_SECONDS
    pan_bonus_seconds: float = PAN_BONUS_SECONDS

    def __post_init__(self):
        if not (
            math.isfinite(self.octaves)
            and self.octaves > 0
            and type(self.push_frames) is int
            and self.push_frames > 0
            and math.isfinite(self.fps)
            and self.fps > 0
            and math.isfinite(self.ramp_seconds)
            and self.ramp_seconds > 0
            and math.isfinite(self.pan_bonus_seconds)
            and self.pan_bonus_seconds >= 0
        ):
            raise ValueError("Invalid eased depth curve geometry/timing")
        if any(not math.isfinite(x) or not 0 <= x < self.octaves for x in self.pan_starts) or any(
            b < a + 1 for a, b in zip(self.pan_starts, self.pan_starts[1:])
        ):
            raise ValueError("Pan starts must be ordered distinct non-overlapping log octaves")
        if self.bonus_mass(self.octaves) >= self.push_frames:
            raise ValueError("Pan allocation exceeds this authored camera leg; review timing or geometry")

    @property
    def ramp(self):
        return min(self.push_frames / 2, max(1, round(self.ramp_seconds * self.fps)))

    def bonus_mass(self, d):
        return self.pan_bonus_seconds * self.fps * sum(_smoother(d - x) for x in self.pan_starts)

    def depth_mass(self, d):
        base = (self.push_frames - self.bonus_mass(self.octaves)) / self.octaves
        return base * d + self.bonus_mass(d)

    def time_mass(self, t):
        L, r = self.push_frames, self.ramp
        t = min(float(L), max(0.0, t))

        def area(q):
            return 0.5 * q - r / (2 * math.pi) * math.sin(math.pi * q / r)

        if t < r:
            a = area(t)
        elif t > L - r:
            a = L - r - area(L - t)
        else:
            a = t - r / 2
        return L * a / (L - r)

    def depth(self, t):
        if t <= 0:
            return 0.0
        if t >= self.push_frames:
            return self.octaves
        target = self.time_mass(t)
        lo, hi = 0.0, self.octaves
        for _ in range(55):
            mid = (lo + hi) / 2
            if self.depth_mass(mid) < target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def manifest(self):
        return {
            "profile": EASED_TWO_BEAT,
            "octaves": self.octaves,
            "push_frames": self.push_frames,
            "fps": self.fps,
            "pan_starts": list(self.pan_starts),
            "ramp_frames": self.ramp,
            "pan_bonus_mass_frames": self.pan_bonus_seconds * self.fps,
            "ramp_seconds": self.ramp_seconds,
            "pan_bonus_seconds": self.pan_bonus_seconds,
            "analytic_fractional_samples": True,
            "sharp_wide_endpoints": True,
            "mirrored_pull": True,
            "creative_approval_not_generic_qualification": True,
        }


def registered_pan_starts(plan, peak_zoom):
    """Actual non-central dyadic nominal crops, not fitted camera movement."""
    from .detail_following_zoom import PannedOverscanPlan

    source = getattr(plan, "source_plan", plan)
    if not isinstance(source, PannedOverscanPlan):
        return ()
    root = source.depths[0].zoom
    result = []
    for prior, child in zip(source.depths, source.depths[1:]):
        if prior.zoom >= peak_zoom:
            break
        x, y, right, bottom = child.nominal_crop
        w, h = child.output_size
        if x + right != w or y + bottom != h:
            result.append(math.log2(prior.zoom / root))
    return tuple(result)


def eased_curve(plan, clock, peak_zoom):
    return EasedFastDepthCurve(
        math.log2(peak_zoom / plan.depths[0].zoom),
        clock["apex_frame"] - clock["first_frame"],
        clock["fps"],
        registered_pan_starts(plan, peak_zoom),
    )


def eased_depth_at(plan, clock, t, peak_zoom):
    curve = eased_curve(plan, clock, peak_zoom)
    first, apex, hold, last = (
        clock[k] for k in ("first_frame", "apex_frame", "hold_end_frame", "last_frame")
    )
    if t <= apex:
        coordinate = t - first
    elif t <= hold:
        coordinate = curve.push_frames
    else:
        coordinate = curve.push_frames * (last - t) / (last - hold)
    return curve.depth(coordinate)

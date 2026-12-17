"""Stateless common viewport and keyframed flights for procedural fractals."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math

from .io import fields, number
from .motion import Motion


CAMERA_DEFAULTS = {
    "field_camera_pan": [0., 0.],
    "field_camera_anchor": [0., 0.],
    "field_camera_drift": [0., 0.],
    "field_camera_zoom": 1.,
}
CAMERA_RANGES = {
    "field_camera_pan.x": (-16, 16), "field_camera_pan.y": (-16, 16),
    "field_camera_anchor.x": (-8, 8), "field_camera_anchor.y": (-8, 8),
    "field_camera_drift.x": (-4, 4), "field_camera_drift.y": (-4, 4),
    "field_camera_zoom": (1/64, 2**20),
}
CAMERA_CLOCKS = {
    "beat": "beat", "source_beat": "source_beat",
    "source_seconds": "source_seconds", "output_seconds": "output_seconds",
}
CAMERA_MODES = ("hold", "loop", "ping_pong")
CAMERA_EASINGS = ("linear", "smoothstep", "ease_in", "ease_out", "step")
CAMERA_PAN_PATHS = ("linear", "zoom_weighted")
MAX_CAMERA_KEYS = 256
VIEWPORT_BORDERS = frozenset({"transparent", "clamp", "repeat", "mirror"})
VIEWPORT_FIELDS = frozenset(CAMERA_DEFAULTS) | {"field_camera_timeline", "field_camera_border", "rastermoves_zoom"}


def camera_zoom_bounds(config):
    return (1/64, 2**40) if "rastermoves_zoom" in config else CAMERA_RANGES["field_camera_zoom"]


def _pair(value, field):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{field} requires two components")
    return tuple(number(v, f"{field}.{axis}", minimum=CAMERA_RANGES[f"{field}.{axis}"][0],
                        maximum=CAMERA_RANGES[f"{field}.{axis}"][1]) for axis, v in zip("xy", value))


@dataclass(frozen=True, slots=True)
class CameraKey:
    at: float
    pan: tuple
    zoom: float
    ease: str


def _eased(t, mode):
    if mode == "step":
        return 0.
    if mode == "ease_in":
        return t*t
    if mode == "ease_out":
        return 1-(1-t)**2
    if mode == "smoothstep":
        return t*t*(3-2*t)
    return t


class CameraTimeline:
    """Resolve a flight by absolute time, with exact endpoint and seek semantics."""

    def __init__(self, config):
        authored = config["field_camera_timeline"]
        fields(authored, {"clock", "mode", "pan_path", "easing", "keyframes", "motions"}, "fractal camera timeline")
        self.clock = authored.get("clock", "beat")
        if not isinstance(self.clock, str) or self.clock not in CAMERA_CLOCKS:
            raise ValueError("fractal camera clock must be beat, source_beat, source_seconds or output_seconds")
        self.mode = authored.get("mode", "hold")
        if self.mode not in CAMERA_MODES:
            raise ValueError("fractal camera mode must be hold, loop or ping_pong")
        self.pan_path = authored.get("pan_path", "zoom_weighted")
        if self.pan_path not in CAMERA_PAN_PATHS:
            raise ValueError("fractal camera pan_path must be linear or zoom_weighted")
        ease = authored.get("easing", "smoothstep")
        if ease not in CAMERA_EASINGS:
            raise ValueError("unknown fractal camera easing")
        rows = authored.get("keyframes")
        if not isinstance(rows, list) or not 2 <= len(rows) <= MAX_CAMERA_KEYS:
            raise ValueError("fractal camera needs 2–256 keyframes")
        self.centered = any(isinstance(row, dict) and "center" in row for row in rows)
        if self.centered and (any(config.get("field_camera_pan", (0, 0))) or any(
                isinstance(row, dict) and "pan" in row for row in rows)):
            raise ValueError("camera center keyframes cannot be mixed with pan offsets")
        if self.centered and authored.get("pan_path", "linear") != "linear":
            raise ValueError("camera center tracks interpolate in source space; use pan_path linear")
        self.anchor = _pair(config.get("field_camera_anchor", (0, 0)), "field_camera_anchor")
        self.drift = _pair(config.get("field_camera_drift", (0, 0)), "field_camera_drift")
        keys, channels = [], set()
        pan = _pair(config.get("field_camera_pan", (0, 0)), "field_camera_pan")
        minimum, maximum = camera_zoom_bounds(config)
        zoom = number(config.get("field_camera_zoom", 1), "field_camera_zoom", minimum=minimum, maximum=maximum)
        self.zoom_bounds = minimum, maximum
        self.motions = {}
        motions = authored.get("motions", [])
        if not isinstance(motions, list) or len(motions) > 3:
            raise ValueError("camera motions must be a list of up to three bindings")
        if motions and ("rastermoves_zoom" not in config or not self.centered
                        or config["rastermoves_zoom"].get("strategy", "auto") not in {"auto", "timeline"}):
            raise ValueError("camera motions require a planned RasterMoves flight with center keyframes")
        for row in motions:
            fields(row, {"target", "axis", "amount", "clock", "motion"}, "camera motion")
            target = row.get("target")
            if target not in ("pan_x", "pan_y", "zoom") or target in self.motions:
                raise ValueError("camera motion target must be unique and one of pan_x, pan_y or zoom")
            axis = row.get("axis", "x")
            clock = row.get("clock", self.clock if self.clock in ("beat", "source_beat") else "source_beat")
            if axis not in ("x", "y", "z") or clock not in ("beat", "source_beat"):
                raise ValueError("camera motion requires axis x/y/z and clock beat/source_beat")
            amount = number(row.get("amount"), "camera motion amount", minimum=-1, maximum=1)
            motion = row.get("motion")
            fields(motion, {"kind", "pattern", "rate", "origin_beat", "phase_beats", "interpolate"}, "camera motion pattern")
            if motion.get("kind", "named") != "named":
                raise ValueError("camera motion requires a named DanceRudiments pattern")
            sampler = Motion({"interpolate": True, **motion}, None, None)
            self.motions[target] = (sampler, "xyz".index(axis), amount, clock)
        self.pan_motion_bounds = tuple(self._motion_bound(target) for target in ("pan_x", "pan_y"))
        stops = self._motion_bound("zoom")
        self.zoom_motion_factors = (2 ** -stops, 2 ** stops)
        default_zoom = zoom
        center_keys, zoom_keys = [], []
        for row in rows:
            fields(row, {"at", "pan", "center", "zoom", "easing"}, "fractal camera keyframe")
            at = number(row.get("at"), "fractal camera key time", minimum=-1_000_000, maximum=1_000_000)
            if keys and at - keys[-1].at < 1e-6:
                raise ValueError("fractal camera key times must strictly increase by at least 0.000001")
            segment_ease = row.get("easing", ease)
            if segment_ease not in CAMERA_EASINGS:
                raise ValueError("unknown fractal camera keyframe easing")
            if "pan" in row:
                pan = _pair(row["pan"], "field_camera_pan")
                channels.add("pan")
            if "center" in row:
                point = row["center"]
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise ValueError("camera center must be [x, y] in source fractions")
                center = tuple(number(v, "camera center", minimum=0, maximum=1) for v in point)
                center_keys.append((at, center, segment_ease))
                channels.add("pan")
            if "zoom" in row:
                zoom = number(row["zoom"], "field_camera_zoom", minimum=minimum, maximum=maximum)
                zoom_keys.append((at, zoom, segment_ease))
                channels.add("zoom")
            keys.append(CameraKey(at, pan, zoom, segment_ease))
        if not channels:
            raise ValueError("fractal camera timeline needs pan or zoom on a keyframe")
        self.channels = frozenset(channels)
        self.keys = tuple(keys)
        self.times = tuple(key.at for key in keys)
        if self.centered:
            initial = self.times[0]
            def track(rows, default):
                if not rows or rows[0][0] > initial:
                    rows.insert(0, (initial, default, keys[0].ease))
                return tuple(row[0] for row in rows), tuple(rows)
            self.center_track = track(center_keys, (.5, .5))
            self.zoom_track = track(zoom_keys, default_zoom)

    def _motion_bound(self, target):
        return abs(self.motions[target][2]) if target in self.motions else 0.

    def zoom_with_motion(self, zoom, factor):
        minimum, maximum = self.zoom_bounds
        return min(maximum, max(minimum, zoom * factor))

    def _modulated_pose(self, pan, zoom, context):
        offsets = {}
        for target, (motion, axis, amount, clock) in self.motions.items():
            beat = number(getattr(context, clock, None), f"camera motion {clock}")
            sample = motion._sample_beat(beat)[axis]
            offsets[target] = max(-1., min(1., sample)) * amount
        moved = tuple(offset + offsets.get(target, 0.) / zoom
                      for offset, target in zip(pan, ("pan_x", "pan_y")))
        return moved, self.zoom_with_motion(zoom, 2 ** offsets.get("zoom", 0.))

    @staticmethod
    def _track_at(track, when, left, logarithmic=False):
        times, rows = track
        search = bisect_left if left else bisect_right
        i = search(times, when)-1
        if i < 0:
            return rows[0][1]
        if i >= len(rows)-1:
            return rows[-1][1]
        a, start, ease = rows[i]
        b, end, _ = rows[i+1]
        t = _eased((when-a)/(b-a), ease)
        if t == 0:
            return start
        if t == 1:
            return end
        if logarithmic:
            return start * math.exp(t * math.log(end/start))
        return tuple((1-t)*x+t*y for x,y in zip(start,end))

    def path_at(self, when, *, left=False):
        """Single cycle, unwrapped; return (centre or pan offset, zoom).

        At a step key the left limit preserves the old pose. The planner must
        see both sides of the cut without turning it into a continuous sweep.
        """
        if self.centered:
            return (self._track_at(self.center_track, when, left),
                    self._track_at(self.zoom_track, when, left, logarithmic=True))
        search = bisect_left if left else bisect_right
        i = search(self.times, when) - 1
        if i < 0:
            return self.keys[0].pan, self.keys[0].zoom
        if i >= len(self.keys)-1:
            return self.keys[-1].pan, self.keys[-1].zoom
        a, b = self.keys[i:i+2]
        t = _eased((when-a.at)/(b.at-a.at), a.ease)
        if t == 0:
            return a.pan, a.zoom
        if t == 1:
            return b.pan, b.zoom
        log_ratio = math.log(b.zoom/a.zoom)
        zoom = a.zoom * math.exp(t*log_ratio)
        # Integrating inverse magnification moves more slowly in world units
        # on the legacy relative pan track without changing playback timing.
        w = (math.expm1(-t*log_ratio)/math.expm1(-log_ratio)
             if self.pan_path == "zoom_weighted" and abs(log_ratio) > 1e-10 else t)
        return tuple((1-w)*x+w*y for x,y in zip(a.pan,b.pan)), zoom

    def _pose_at(self, when):
        first, last = self.times[0], self.times[-1]
        if self.mode != "hold" and when >= last:
            length = last-first
            cycle, offset = divmod(when-first,length)
            if self.mode == "ping_pong" and cycle % 2:
                offset = length-offset
            when = first+offset
        position, zoom = self.path_at(when)
        if not self.centered:
            return position, zoom
        # Existing viewport and bitmap cameras use the same normalized
        # source-space offset. Map absolute centres to that representation
        # rather than adding an independent transform to either renderer.
        return tuple(p-.5 for p in position), zoom

    def values(self, context):
        when = self.times[0] if context is None else getattr(context, CAMERA_CLOCKS[self.clock], None)
        if when is None:
            raise ValueError(f"fractal camera requires {self.clock} in the render context")
        pan, zoom = self._pose_at(number(when, "fractal camera time"))
        if self.motions and context is not None:
            pan, zoom = self._modulated_pose(pan, zoom, context)
        result = {}
        if "pan" in self.channels:
            result.update({"field_camera_pan.x": pan[0], "field_camera_pan.y": pan[1]})
        if self.centered:
            # Absolute centre owns the whole pose; legacy anchor/drift cannot
            # offset it. Zeroing them also avoids giant compensating offsets.
            for prop in ("field_camera_anchor", "field_camera_drift"):
                result[f"{prop}.x"] = result[f"{prop}.y"] = 0.
        if "zoom" in self.channels or "zoom" in self.motions:
            result["field_camera_zoom"] = zoom
        return result


def camera_enabled(config):
    return (config.get("field_camera_zoom", 1) != 1
            or any(config.get("field_camera_pan", (0, 0))) or any(config.get("field_camera_drift", (0, 0))))


def camera_coordinates(u, v, config, prefix=None):
    """Compose a common camera before the family transform, with pan in formula units."""
    if not camera_enabled(config):
        return u, v
    from .fractals import normalized_turn_radians

    zoom = config.get("field_camera_zoom", 1)
    px, py = config.get("field_camera_pan", (0, 0))
    ax, ay = config.get("field_camera_anchor", (0, 0))
    dx, dy = config.get("field_camera_drift", (0, 0))
    # The family applies inverse rotation and its base zoom downstream.
    # Undo those two factors on the *offset*, not the camera trajectory.
    factor = config.get(f"{prefix}_zoom", 1) if prefix else 1
    angle = normalized_turn_radians(config.get(f"{prefix}_rotation", 0)) if prefix else 0
    c, s = math.cos(angle), math.sin(angle)
    return (ax + (u - ax + dx) / zoom + factor*(c*px - s*py),
            ay + (v - ay + dy) / zoom + factor*(s*px + c*py))


def validate_viewport_camera(config, input_count=1):
    fields(config, VIEWPORT_FIELDS | {"id", "type", "inputs", "opacity"}, "viewport_camera")
    if type(input_count) is not int or input_count != 1:
        raise ValueError("viewport_camera needs one rendered image")
    for key in ("field_camera_pan", "field_camera_anchor", "field_camera_drift"):
        _pair(config.get(key, CAMERA_DEFAULTS[key]), key)
    lo, hi = camera_zoom_bounds(config)
    number(config.get("field_camera_zoom", 1), "field_camera_zoom", minimum=lo, maximum=hi)
    number(config.get("opacity", 1), "viewport_camera opacity", minimum=0, maximum=1)
    border = config.get("field_camera_border", "transparent")
    if not isinstance(border, str) or border not in VIEWPORT_BORDERS:
        raise ValueError("unknown viewport_camera border")
    if "rastermoves_zoom" in config:
        from .raster_detail import validate_detail
        validate_detail(config["rastermoves_zoom"])
    if "field_camera_timeline" in config:
        CameraTimeline(config)


def viewport_parameter_descriptors(config, *, input_count=1):
    validate_viewport_camera(config, input_count)
    rows = {}
    for name, bounds in CAMERA_RANGES.items():
        if name == "field_camera_zoom":
            bounds = camera_zoom_bounds(config)
        group, dot, axis = name.partition(".")
        default = CAMERA_DEFAULTS[group]
        value = config.get(group, default)
        if dot:
            offset = "xy".index(axis)
            default, value = default[offset], value[offset]
        rows[name] = dict(type="number", value=value, default=default, range=list(bounds), animatable=True,
                          active=True, units="canvas_fraction" if dot else "ratio", interpolation="linear")
    rows["field_camera_border"] = dict(type="enum", value=config.get("field_camera_border", "transparent"),
                                       default="transparent", choices=sorted(VIEWPORT_BORDERS), animatable=True,
                                       active=True, interpolation="discrete")
    rows["opacity"] = dict(type="number", value=config.get("opacity", 1), default=1, range=[0, 1],
                           animatable=True, active=True, units="ratio", interpolation="linear")
    return rows


def render_viewport_camera(image, config, *, original_alpha=None):
    """Transform an already-rendered RGBA surface and its original-alpha lineage."""
    from .effect_graph_spatial import render_mapped_with_alpha, validate_spatial_images

    validate_viewport_camera(config)
    validate_spatial_images(image, original_alpha=original_alpha)
    if not camera_enabled(config):
        return image.copy(), original_alpha.copy() if original_alpha is not None else None
    width, height = image.size

    def inverse(x, y, _map):
        u, v = camera_coordinates((x + .5) / width - .5, (y + .5) / height - .5, config)
        return (u + .5) * width - .5, (v + .5) * height - .5

    return render_mapped_with_alpha(image, inverse, original_alpha=original_alpha,
                                    border=config.get("field_camera_border", "transparent"))

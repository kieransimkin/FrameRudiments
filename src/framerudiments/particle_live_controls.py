"""Sample native motion for the paint-time pose of an already-born particle.

Unlike birth controls, these values do not change event ownership, collision
times, or child births. The compositor may sample the same controls at a
historical frame for a trail without starting or advancing a simulation.
"""

from functools import lru_cache
import math

from .io import integer, number
from .modulation import MAX_MODULATORS, RudimentModulations
from .particle_engine import PARAMETERS


_PATH_PARAMETERS = {
    "path_x": (-2, 2, 0),
    "path_y": (-2, 2, 0),
    "path_rotation": (-360, 360, 0),
    "path_scale": (0.05, 8, 1),
}
_PAINT_EXTRAS = {
    "sprite_frame_offset": (-32768, 32767, 0),
    "trail_width": (0.05, 8, 0.45),
    "trail_opacity": (0, 1, 0.5),
}
_LIVE_PAINT = (
    "opacity", "size", "hue", "brightness", "saturation", "rotation", "spin",
    "softness", "stretch", "pulse_amount", "pulse_frequency",
)
LIVE_PARAMETERS = {
    **{name: PARAMETERS[name] for name in _LIVE_PAINT},
    **_PATH_PARAMETERS,
    **_PAINT_EXTRAS,
}
MAX_LIVE_SAMPLES = 1024


def _value(name, value):
    lower, upper, _default = LIVE_PARAMETERS[name]
    value = number(value, f"live particle {name}", minimum=lower, maximum=upper)
    return round(value) if name == "sprite_frame_offset" else value


class LiveParticleControls:
    """Apply causal Native DanceRudiment drivers to a particle's birth baseline."""

    def __init__(self, project, configs, context_at):
        if not isinstance(configs, list) or len(configs) > MAX_MODULATORS:
            raise ValueError(f"Particle live_modulations must be a list with <= {MAX_MODULATORS} entries")
        for row in configs:
            if not isinstance(row, dict):
                raise ValueError("A particle live modulator must be an object")
            target = row.get("target")
            if not isinstance(target, str) or not target.startswith("style.") or target[6:] not in LIVE_PARAMETERS:
                raise ValueError(f"Unsupported live particle target: {target!r}; use a paint or path style target")
        self.context_at = context_at
        self._drivers = RudimentModulations(project, configs, context_at)
        self.files = self._drivers.files
        self.evidence = self._drivers.evidence
        self.enabled = bool(configs)
        # Other birth fields (e.g. colours and randomization) cannot influence
        # these driver combinations, and must not fragment the bounded cache.
        self._targets = tuple(sorted({driver.property for driver in self._drivers.drivers}))
        self._cached = lru_cache(maxsize=MAX_LIVE_SAMPLES)(self._sample)

    def _sample(self, frame, baseline):
        start = dict(zip(self._targets, baseline))
        effective, _, report = self._drivers.apply(self.context_at(frame), start, {})
        values = {name: _value(name, value) for name, value in effective.items()}
        # Report integer-quantized sprite offsets actually used by the rasterizer.
        report = {
            key: dict(row, value=round(row["value"]))
            if row["target"] == "style.sprite_frame_offset" else row
            for key, row in report.items()
        }
        return values, report

    def sample(self, frame, birth_style):
        """Return independent style, path pose, and readback dicts for this frame."""
        paint = {name: limits[2] for name, limits in _PAINT_EXTRAS.items()}
        paint.update(birth_style)
        pose = {name[5:]: paint.pop(name, limits[2]) for name, limits in _PATH_PARAMETERS.items()}
        if not self.enabled:
            return paint, pose, {}
        frame = integer(frame, "live particle sample frame", minimum=0)
        # Retain fractional baselines during a combination. Sprite frames are
        # quantized only after applying all native operators.
        baseline = tuple(number(
            birth_style.get(name, LIVE_PARAMETERS[name][2]), f"live particle {name} baseline",
            minimum=LIVE_PARAMETERS[name][0], maximum=LIVE_PARAMETERS[name][1],
        ) for name in self._targets)
        values, report = self._cached(frame, baseline)
        for name, value in values.items():
            if name in _PATH_PARAMETERS:
                pose[name[5:]] = value
            else:
                paint[name] = value
        # Native report entries contain only scalar readbacks. Detach them so
        # callers (and serializers) cannot poison subsequent cache hits.
        return paint, pose, {key: dict(row) for key, row in report.items()}

    def clear(self):
        self._cached.cache_clear()


def transform_position(position, centre, pose, aspect):
    """Apply a visual-only, aspect-correct similarity transform to a path point.

    The coordinates and shifts are viewport fractions; aspect is height/width.
    A positive angle rotates clockwise, since the viewport's Y points down.
    """
    x, y = position
    if pose["rotation"] or pose["scale"] != 1:
        cx, cy = centre
        dx, dy = (x-cx)/aspect, y-cy
        angle = math.radians(pose["rotation"])
        c, s = math.cos(angle), math.sin(angle)
        x = cx + aspect*pose["scale"]*(c*dx - s*dy)
        y = cy + pose["scale"]*(s*dx + c*dy)
    return x + pose["x"], y + pose["y"]

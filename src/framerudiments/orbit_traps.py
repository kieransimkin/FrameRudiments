"""Bounded scalar orbit traps for planar fractal recurrence loops.

Only a closest distance and its iteration are retained per pixel, not a trace.
Distances are measured in the complex plane, independently of canvas pixels.
"""
from dataclasses import dataclass
import math

from .io import number


SHAPES = frozenset({"point", "line", "cross", "circle", "box", "diamond", "segment", "spiral"})
TRAP_ENUMS = {
    "field_trap_shape": SHAPES | {"none"},
    "field_trap_detail": frozenset({"distance", "bands", "hit_time"}),
    "field_trap_region": frozenset({"all", "resolved", "unresolved"}),
    "field_trap_combine": frozenset({"mix", "max", "add"}),
}
TRAP_RANGES = {
    "field_trap_center.x": (-4, 4), "field_trap_center.y": (-4, 4),
    "field_trap_rotation": (-1, 1), "field_trap_radius": (.01, 4),
    "field_trap_width": (.005, 2), "field_trap_bands": (1, 12), "field_trap_mix": (0, 1),
}
TRAP_DEFAULTS = {
    "field_trap_shape": "none", "field_trap_detail": "distance",
    "field_trap_region": "all", "field_trap_combine": "mix", "field_trap_center": [0, 0],
    "field_trap_rotation": 0, "field_trap_radius": .5, "field_trap_width": .16,
    "field_trap_bands": 3, "field_trap_mix": 1,
}


@dataclass(frozen=True, slots=True)
class OrbitTrap:
    shape: str = "circle"
    center: tuple = (0., 0.)
    rotation: float = 0.
    radius: float = .5
    width: float = .16
    bands: float = 3.
    mix: float = 1.
    detail: str = "distance"
    region: str = "all"
    combine: str = "mix"

    def __post_init__(self):
        for key, choices in TRAP_ENUMS.items():
            value = getattr(self, key.removeprefix("field_trap_"))
            if not isinstance(value, str) or value not in choices:
                raise ValueError(f"invalid {key}")
        if not isinstance(self.center, (tuple, list)) or len(self.center) != 2:
            raise ValueError("field_trap_center needs two components")
        center = []
        for path, bounds in TRAP_RANGES.items():
            name = path.removeprefix("field_trap_")
            value = self.center["xy".index(name[-1])] if "." in name else getattr(self, name)
            value = number(value, path, minimum=bounds[0], maximum=bounds[1])
            if "." in name:
                center.append(value)
        object.__setattr__(self, "center", tuple(center))

    @property
    def enabled(self):
        return self.shape != "none" and self.mix > 0


def configured_trap(config):
    if config.get("field_trap_shape", "none") == "none" or config.get("field_trap_mix", 1) == 0:
        return None
    return OrbitTrap(**{key.removeprefix("field_trap_"): config.get(key, default)
                       for key, default in TRAP_DEFAULTS.items()})


def orbit_step_cost(shape):
    return 5 if shape == "spiral" else 3 if shape in {"box", "diamond", "segment"} else 2


class OrbitMeasure:
    """Per-tile distance reduction, ignoring initial seeds and invalid poles."""

    def __init__(self, trap, shape):
        import numpy as np

        from .fractals import normalized_turn_radians

        self.trap = trap
        self.closest = np.full(shape, np.inf, dtype=np.float64)
        self.iteration = np.zeros(shape, dtype=np.uint16) if trap.detail == "hit_time" else None
        self.resolved = np.zeros(shape, dtype=bool) if trap.region != "all" else None
        angle = normalized_turn_radians(trap.rotation)
        self.cos, self.sin = math.cos(angle), math.sin(angle)
        if trap.shape == "diamond":
            k = math.sqrt(.5)
            self.cos, self.sin = k * (self.cos - self.sin), k * (self.cos + self.sin)

    def distance(self, samples):
        import numpy as np

        trap = self.trap
        x, y = samples.real - trap.center[0], samples.imag - trap.center[1]
        if trap.shape == "point":
            return np.hypot(x, y)
        if trap.shape == "circle":
            return np.abs(np.hypot(x, y) - trap.radius)
        rx, ry = self.cos * x + self.sin * y, self.cos * y - self.sin * x
        if trap.shape == "line":
            return np.abs(ry)
        if trap.shape == "cross":
            return np.minimum(np.abs(rx), np.abs(ry))
        if trap.shape == "segment":
            return np.hypot(np.maximum(0, np.abs(rx) - trap.radius), ry)
        if trap.shape == "spiral":
            # Wrapped radial distance: one winding every radius units.
            turn = np.arctan2(ry, rx) / math.tau
            phase = (np.hypot(rx, ry) / trap.radius - turn + .5) % 1 - .5
            return np.abs(phase) * trap.radius
        size = trap.radius * (math.sqrt(.5) if trap.shape == "diamond" else 1)
        dx, dy = np.abs(rx) - size, np.abs(ry) - size
        return np.abs(np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0))

    def observe(self, active, samples, index, *, valid=None):
        import numpy as np

        # The renderer's supported complex plane is bounded. Reject wild
        # divergent values before even evaluating a rotated/spiral distance.
        usable = np.isfinite(samples) & (np.abs(samples.real) <= 1e12) & (np.abs(samples.imag) <= 1e12)
        if valid is not None:
            usable &= valid
        if not usable.any():
            return
        indices = np.flatnonzero(active)[usable]
        d = self.distance(samples[usable])
        better = d < self.closest.flat[indices]
        best = indices[better]
        self.closest.flat[best] = d[better]
        if self.iteration is not None:
            self.iteration.flat[best] = index

    def mark_resolved(self, indices):
        if self.resolved is not None:
            self.resolved.flat[indices] = True

    def apply(self, field, iterations):
        import numpy as np

        trap = self.trap
        eligible = np.isfinite(self.closest)
        if trap.region == "resolved":
            eligible &= self.resolved
        elif trap.region == "unresolved":
            eligible &= ~self.resolved
        distance = self.closest[eligible] / trap.width
        strength = np.exp(-distance)
        if trap.detail == "bands":
            strength *= .5 + .5 * np.cos(math.tau * trap.bands * distance)
        elif trap.detail == "hit_time":
            strength *= .2 + .8 * (1 - self.iteration[eligible] / max(1, iterations - 1))
        base = field[eligible]
        if trap.combine == "add":
            field[eligible] = np.clip(base + trap.mix * strength, 0, 1)
        elif trap.combine == "max":
            field[eligible] = np.maximum(base, trap.mix * strength)
        else:
            field[eligible] = (1 - trap.mix) * base + trap.mix * strength
        return field

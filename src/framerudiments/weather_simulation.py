"""Seeded, fixed-60-Hz replay of the published wind and 3-D snow equations.

The effect originally used animation-frame deltas and Math.random. A retained
seed and explicit source clock make the same mechanism seekable offline. No
audio analysis, inferred beat, global random state or wall-clock time is used.
"""

from copy import deepcopy
import math

from .io import integer, number


class WeatherSimulation:
    RATE = 60

    def __init__(self, viewport, *, seed=7, count=None, drive_windows=(), inputs=()):
        try:
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("Weather requires framerudiments[gpu]") from exc
        self.np = np
        if not isinstance(viewport, (list, tuple)) or len(viewport) != 2:
            raise ValueError("Weather viewport needs width and height")
        self.viewport = tuple(integer(x, "weather viewport", minimum=16, maximum=7680) for x in viewport)
        self.seed = integer(seed, "weather seed", maximum=0xFFFFFFFF)
        default = max(320, min(820, math.floor(math.prod(self.viewport) / 2300 + 0.5)))
        self.count = integer(
            default if count is None else count, "weather particle count", minimum=1, maximum=820
        )
        self.windows = []
        if not isinstance(drive_windows, (list, tuple)) or len(drive_windows) > 64:
            raise ValueError("Weather drive windows must be a bounded sequence")
        previous = 0
        for row in drive_windows:
            if not isinstance(row, (list, tuple)) or len(row) != 4:
                raise ValueError("Weather window needs start, end, rise seconds and fall seconds")
            a, b, rise, fall = [number(x, "weather drive window", minimum=0, maximum=600) for x in row]
            if a < previous or not a < b or min(rise, fall) <= 0:
                raise ValueError("Weather drive windows must be ordered, disjoint and positive")
            previous = b
            self.windows.append((a, b, rise, fall))
        if not isinstance(inputs, (list, tuple)) or len(inputs) > 10000:
            raise ValueError("Weather input take must be a bounded sequence")
        self.inputs = []
        previous = -1
        for row in inputs:
            if not isinstance(row, (list, tuple)) or len(row) != 3:
                raise ValueError("Weather input needs time, normalized x and normalized y")
            t = number(row[0], "weather input time", minimum=0, maximum=600)
            x, y = [number(v, "weather normalized input", minimum=-1, maximum=1) for v in row[1:]]
            if t <= previous:
                raise ValueError("Weather input times must strictly increase")
            previous = t
            self.inputs.append((t, x, y))
        self.reset()

    def random(self):
        self.random_state = (1664525 * self.random_state + 1013904223) & 0xFFFFFFFF
        return self.random_state / 4294967296

    @staticmethod
    def wrap(value):
        return math.atan2(math.sin(value), math.cos(value))

    @staticmethod
    def reflect(value, lo, hi):
        while value < lo or value > hi:
            if value < lo:
                value = lo + (lo - value)
            if value > hi:
                value = hi - (value - hi)
        return value

    def reset(self):
        np = self.np
        self.random_state = self.seed
        self.tick = 0
        self.input_index = 0
        self.drive_level = self.drive = 0.0
        self.weather = dict(
            speed=0.3,
            targetSpeed=0.3,
            angle=0.08,
            targetAngle=0.08,
            freeAngle=0.08,
            freeTarget=0.08,
            pointerAngle=0.08,
            pointerMotion=0.0,
            pointerInfluence=0.28,
            pointerLastX=None,
            pointerLastY=None,
            pointerLastTime=0.0,
            wander=0.0,
            wanderTarget=0.0,
            x=1.0,
            y=0.08,
            offsetX=0.0,
            offsetY=0.0,
            last=0.0,
            nextStep=0.650,
        )
        self.p = {
            key: np.zeros(self.count, dtype=np.float64)
            for key in (
                "x",
                "y",
                "z",
                "vx",
                "vy",
                "speed",
                "drift",
                "size",
                "alpha",
                "seed",
                "shape",
                "warmth",
            )
        }
        for i in range(self.count):
            self.p["seed"][i] = self.random()
            self.p["shape"][i] = self.random()
            self.p["warmth"][i] = self.random() if self.random() < 0.09 else 0.0
        # The published initialization resets once before buffer setup and once
        # during its initial resize. Retain that order and the static attributes.
        for _ in range(2):
            for i in range(self.count):
                self._reset_particle(i, False)
        self.static = np.column_stack(
            [self.p[k] for k in ("size", "alpha", "seed", "shape", "warmth")]
        ).astype("f4")
        self.checkpoints = {0: self._snapshot()}

    def _snapshot(self):
        return dict(
            tick=self.tick,
            random_state=self.random_state,
            weather=deepcopy(self.weather),
            p={key: value.copy() for key, value in self.p.items()},
            input_index=self.input_index,
            drive=self.drive,
            drive_level=self.drive_level,
        )

    def _restore(self, value):
        self.tick, self.random_state = value["tick"], value["random_state"]
        self.weather = deepcopy(value["weather"])
        self.p = {key: array.copy() for key, array in value["p"].items()}
        self.input_index, self.drive, self.drive_level = (
            value["input_index"],
            value["drive"],
            value["drive_level"],
        )

    def _reset_particle(self, i, top):
        p = self.p
        p["z"][i] = -(3 + self.random() ** 0.72 * 19)
        half_y = math.tan(50 * math.pi / 360) * -p["z"][i] * 1.18
        half_x = half_y * self.viewport[0] / self.viewport[1]
        x = self.random() * 2 - 1
        if top:
            x -= self.drive * self.random() * 2.2
        p["x"][i] = x * half_x
        p["y"][i] = (
            half_y + self.random() * max(1.5, half_y * 0.28) if top else (self.random() * 2 - 1) * half_y
        )
        near = 1 - min(1, (-p["z"][i] - 3) / 19)
        p["speed"][i] = 0.42 + self.random() * 0.72 + near * 1.28
        p["drift"][i] = (self.random() * 2 - 1) * (0.045 + near * 0.14)
        p["vx"][i] = p["drift"][i] * 0.25
        p["vy"][i] = -p["speed"][i]
        p["size"][i] = 0.55 + self.random() ** 0.72 * 3.4 + near * 2.35
        p["alpha"][i] = 0.24 + self.random() * 0.56
        p["seed"][i] = self.random()
        p["shape"][i] = self.random()

    @staticmethod
    def smooth(value):
        value = max(0, min(1, value))
        return value * value * (3 - 2 * value)

    def _advance(self, t):
        np, p, w = self.np, self.p, self.weather
        dt = 1 / self.RATE
        while self.input_index < len(self.inputs) and self.inputs[self.input_index][0] <= t:
            when, x, y = self.inputs[self.input_index]
            if w["pointerLastX"] is not None:
                elapsed = max(0.008, when - w["pointerLastTime"])
                velocity = math.hypot(x - w["pointerLastX"], y - w["pointerLastY"]) / elapsed
                motion = max(0, min(1, (velocity - 0.06) / 2.8))
                w["pointerMotion"] = max(w["pointerMotion"], motion)
            w["pointerLastX"], w["pointerLastY"], w["pointerLastTime"] = x, y, when
            if math.hypot(x, y) > 0.075:
                w["pointerAngle"] = math.atan2(y, x)
            self.input_index += 1
        target = 0.0
        for a, b, rise, fall in self.windows:
            if a <= t < b:
                target = min(self.smooth((t - a) / rise), self.smooth((b - t) / fall))
                break
        self.drive_level += (target - self.drive_level) * (1 - math.exp(-dt / 0.55))
        if self.drive_level < 0.001:
            self.drive_level = 0.0
        self.drive = float(f"{self.drive_level:.3f}")
        if t >= w["nextStep"]:
            w["targetSpeed"] = self.reflect(w["targetSpeed"] + (self.random() * 2 - 1) * 0.105, 0.1, 0.5)
            w["wanderTarget"] = self.reflect(w["wanderTarget"] + (self.random() * 2 - 1) * 0.34, -0.95, 0.95)
            w["freeTarget"] = self.wrap(w["freeTarget"] + (self.random() * 2 - 1) * 0.52)
            w["nextStep"] = t + 0.420 + self.random() * 1.150
        w["speed"] += (w["targetSpeed"] - w["speed"]) * (1 - math.exp(-dt * 0.82))
        w["speed"] = max(0.1, min(0.5, w["speed"]))
        w["wander"] += (w["wanderTarget"] - w["wander"]) * (1 - math.exp(-dt * 0.48))
        w["freeAngle"] = self.wrap(
            w["freeAngle"] + self.wrap(w["freeTarget"] - w["freeAngle"]) * (1 - math.exp(-dt * 0.34))
        )
        w["pointerMotion"] *= math.exp(-dt * 1.7)
        w["pointerInfluence"] = 0.28 + w["pointerMotion"] * 0.64
        bearing = self.wrap(w["pointerAngle"] + w["wander"] * 0.72)
        w["targetAngle"] = self.wrap(
            w["freeAngle"] + self.wrap(bearing - w["freeAngle"]) * w["pointerInfluence"]
        )
        w["angle"] = self.wrap(
            w["angle"] + self.wrap(w["targetAngle"] - w["angle"]) * (1 - math.exp(-dt * 0.58))
        )
        w["x"], w["y"] = math.cos(w["angle"]), math.sin(w["angle"])
        w["offsetX"] += w["x"] * w["speed"] * dt
        w["offsetY"] += w["y"] * w["speed"] * dt
        if max(abs(w["offsetX"]), abs(w["offsetY"])) > 10000:
            w["offsetX"] *= 0.1
            w["offsetY"] *= 0.1
        w["last"] = t
        near = 1 - np.minimum(1, (-p["z"] - 3) / 19)
        energy = (w["speed"] - 0.1) / 0.4
        broad = np.sin(p["y"] * 0.44 + t * 0.37 + p["seed"] * 19) * 0.15
        crossing = np.sin((p["x"] - p["y"]) * 0.31 - t * 0.23 + p["seed"] * 37) * 0.09
        eddy = np.cos(p["x"] * 0.52 + t * 0.29 + p["seed"] * 11) * np.sin(p["y"] * 0.36 - t * 0.17) * 0.11
        lift = (
            np.cos(p["x"] * 0.38 - t * 0.31 + p["seed"] * 29) * 0.10
            + np.sin(p["y"] * 0.27 + t * 0.21) * 0.055
        )
        vx = (
            self.drive * (2.2 + near * 3)
            + w["x"] * w["speed"] * (0.85 + near * 1.35) * (0.9 + energy * 0.32)
            + (broad + crossing + eddy) * (0.48 + near * 0.76) * (0.9 + energy * 0.48)
            + p["drift"]
        )
        vy = (
            -p["speed"] * (1 + w["speed"] * 0.1 + self.drive * 2.2)
            + w["y"] * w["speed"] * (0.36 + near * 0.42) * (0.88 + energy * 0.28)
            + lift * (0.44 + near * 0.72)
            + w["speed"] * np.sin(p["seed"] * 43 + t * 0.41) * 0.085
        )
        inertia = 1 - np.exp(-dt * (0.55 + near * 1.15))
        p["vx"] += (vx - p["vx"]) * inertia
        p["vy"] += (vy - p["vy"]) * inertia
        p["x"] += p["vx"] * dt
        p["y"] += p["vy"] * dt
        half_y = math.tan(50 * math.pi / 360) * -p["z"] * 1.22
        for i in np.flatnonzero(
            (p["y"] < -half_y - 1)
            | ((self.drive > 0.05) & (p["x"] > half_y * self.viewport[0] / self.viewport[1] + 1))
        ):
            if p["y"][i] < -half_y[i] - 1:
                self._reset_particle(i, True)
            else:
                self._reset_particle(i, False)
                p["x"][i] = (
                    -math.tan(50 * math.pi / 360)
                    * -p["z"][i]
                    * 1.22
                    * self.viewport[0]
                    / self.viewport[1]
                    * (1.08 + self.random() * 0.6)
                )

    def sample(self, seconds):
        seconds = number(seconds, "weather source seconds", minimum=0, maximum=600)
        target = math.floor(seconds * self.RATE + 1e-9)
        if target < self.tick:
            self._restore(self.checkpoints[max(t for t in self.checkpoints if t <= target)])
        while self.tick < target:
            self.tick += 1
            self._advance(self.tick / self.RATE)
            if self.tick % 300 == 0:
                self.checkpoints[self.tick] = self._snapshot()
                while len(self.checkpoints) > 8:
                    del self.checkpoints[next(t for t in self.checkpoints if t != 0)]
        positions = self.np.column_stack([self.p[k] for k in ("x", "y", "z")]).astype("f4")
        return positions, self.static.copy(), deepcopy(self.weather), self.drive

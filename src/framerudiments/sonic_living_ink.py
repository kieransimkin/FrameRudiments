"""Fixed-step, source-clocked Gray–Scott fields for composited visual art."""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
import math

import numpy as np
from PIL import Image

from .io import fields, integer, number

PRESETS = {"coral": (0.018, 0.052), "marble": (0.029, 0.058)}
STEP_HZ = 360
CHECKPOINTS = 32
MAX_STEPS = 216_000  # ten minutes of source time, regardless of repeats
MAX_SEEDS_PER_TICK = 8


@dataclass(frozen=True)
class Seed:
    tick: int
    seconds: float
    lane: str
    x: int
    y: int
    radius: int
    strength: float

    def report(self):
        return dict(
            source_seconds=self.seconds,
            lane=self.lane,
            cell=[self.x, self.y],
            radius=self.radius,
            strength=self.strength,
            activation_tick=self.tick,
        )


def _laplace(a):
    # Four orthogonal and four diagonal neighbours; wrap at the field edge.
    north, south = np.roll(a, 1, axis=0), np.roll(a, -1, axis=0)
    west, east = np.roll(a, 1, axis=1), np.roll(a, -1, axis=1)
    diagonals = north + south
    return (
        (north + south + west + east) * 0.2
        + (np.roll(diagonals, 1, axis=1) + np.roll(diagonals, -1, axis=1)) * 0.05
        - a
    )


def evolve(a, b, feed, kill):
    reaction = a * b * b
    new_a = a + _laplace(a) - reaction + feed * (1 - a)
    new_b = b + 0.5 * _laplace(b) + reaction - (kill + feed) * b
    return np.clip(new_a, 0, 1, out=new_a), np.clip(new_b, 0, 1, out=new_b)


class LivingInk:
    def __init__(self, config, *, start, end, size, names, events, seed, bands_at=None):
        fields(
            config,
            {
                "preset",
                "resolution",
                "feed",
                "kill",
                "radius",
                "seed_gain",
                "peak_lanes",
                "band_drive",
                "relief",
            },
            "living ink",
        )
        self.preset = config.get("preset", "coral")
        if not isinstance(self.preset, str) or self.preset not in PRESETS:
            raise ValueError("Living Ink preset must be coral or marble")
        feed, kill = PRESETS[self.preset]
        self.feed = number(config.get("feed", feed), "Living Ink feed", minimum=0.018, maximum=0.075)
        self.kill = number(config.get("kill", kill), "Living Ink kill", minimum=0.037, maximum=0.075)
        self.radius = integer(config.get("radius", 5), "Living Ink radius", minimum=2, maximum=12)
        self.seed_gain = number(config.get("seed_gain", 1), "Living Ink seed gain", minimum=0, maximum=2)
        self.relief = number(config.get("relief", 0.55), "Living Ink relief", minimum=0, maximum=1)
        resolution = integer(config.get("resolution", 160), "Living Ink resolution", minimum=64, maximum=256)
        w, h = size
        self.width, self.height = (max(24, round(resolution * v / max(w, h))) for v in (w, h))
        self.start, self.end = start, end
        self.max_tick = math.ceil((end - start) * STEP_HZ - 1e-9)
        if self.max_tick > MAX_STEPS:
            raise ValueError("Living Ink is limited to a ten-minute source excerpt")
        self.stride = max(STEP_HZ, math.ceil(self.max_tick / CHECKPOINTS))
        lanes = config.get("peak_lanes", list(names))
        if (
            not isinstance(lanes, list)
            or any(not isinstance(x, str) for x in lanes)
            or len(set(lanes)) != len(lanes)
            or not set(lanes).issubset(names)
        ):
            raise ValueError("Living Ink peak_lanes must be unique configured peak names")
        drive = config.get("band_drive", {})
        fields(drive, {"feed", "kill"}, "Living Ink band drive")
        drive_weights = []
        for key in ("feed", "kill"):
            weights = drive.get(key, [0, 0, 0])
            if not isinstance(weights, list) or len(weights) != 3:
                raise ValueError("Living Ink band drive needs three low/mid/high weights")
            drive_weights.append(
                tuple(number(v, f"Living Ink {key} weight", minimum=-0.012, maximum=0.012) for v in weights)
            )
        self.drive = tuple(drive_weights)
        if any(any(row) for row in self.drive) and bands_at is None:
            raise ValueError("Living Ink band drive requires a pinned spectrum")
        self.bands_at = bands_at if any(any(row) for row in self.drive) else None

        by_tick = defaultdict(list)
        self.seeds = []
        omitted = 0
        if self.seed_gain:
            for ordinal, (seconds, index, strength) in enumerate(events):
                if names[index] not in lanes or not start <= seconds < end:
                    continue
                tick = math.ceil((seconds - start) * STEP_HZ - 1e-9)
                if len(by_tick[tick]) >= MAX_SEEDS_PER_TICK:
                    omitted += 1
                    continue
                rng = np.random.default_rng(np.random.SeedSequence([seed, ordinal]))
                x = int(self.width * rng.uniform(0.18, 0.82))
                y = int(self.height * rng.uniform(0.18, 0.82))
                power = min(1, strength * self.seed_gain)
                nozzle = Seed(
                    tick,
                    seconds,
                    names[index],
                    x,
                    y,
                    max(2, round(self.radius * (0.55 + 0.45 * power))),
                    power,
                )
                by_tick[tick].append(nozzle)
                self.seeds.append(nozzle)
        self.by_tick = dict(by_tick)
        self.seed_ticks = tuple(s.tick for s in self.seeds)
        a = np.ones((self.height, self.width), dtype=np.float32)
        b = np.zeros_like(a)
        self._inject(a, b, 0)
        self.checkpoints = {0: (a, b)}
        self.current = (0, a, b)
        self.evidence = dict(
            preset=self.preset,
            resolution=[self.width, self.height],
            simulation_hz=STEP_HZ,
            boundary="wrap",
            checkpoint_stride=self.stride,
            source_seconds=[start, end],
            peak_lanes=lanes,
            scheduled_seeds=len(self.seeds),
            omitted_same_tick_budget=omitted,
            feed=self.feed,
            kill=self.kill,
            radius=self.radius,
            seed_gain=self.seed_gain,
            relief=self.relief,
            band_drive=drive_weights,
            trigger_policy="first fixed tick at or after source peak; resets on excerpt repeat",
        )

    def _inject(self, a, b, tick):
        for seed in self.by_tick.get(tick, ()):
            r = seed.radius
            yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
            # A lopsided soft disk prevents the no-flow pattern from locking into axial symmetry.
            distance = np.hypot(xx + yy * 0.21, yy * 0.82)
            angle = np.arctan2(yy, xx)
            petals = 0.17 * np.cos(3 * angle + seed.x) + 0.09 * np.sin(5 * angle + seed.y)
            brush = np.clip(1.35 + petals - distance / r, 0, 1) * (0.65 + seed.strength * 0.35)
            take = np.ix_((seed.y + yy[:, 0]) % self.height, (seed.x + xx[0]) % self.width)
            a[take] = np.minimum(a[take], 1 - 0.54 * brush)
            b[take] = np.maximum(b[take], 0.30 * brush)

    def rates(self, tick):
        if self.bands_at is None:
            return self.feed, self.kill
        bands = self.bands_at(self.start + tick / STEP_HZ)
        result = tuple(
            base + sum(a * b for a, b in zip(row, bands, strict=True))
            for base, row in zip((self.feed, self.kill), self.drive, strict=True)
        )
        return min(0.075, max(0.018, result[0])), min(0.075, max(0.037, result[1]))

    def state(self, seconds):
        target = min(self.max_tick, max(0, math.floor((seconds - self.start) * STEP_HZ + 1e-9)))
        current, a, b = self.current
        if current > target or self.stride <= target - current:
            cached = max(tick for tick in self.checkpoints if tick <= target)
            if current > target or cached > current:
                current = cached
                a, b = self.checkpoints[current]
        for tick in range(current + 1, target + 1):
            a, b = evolve(a, b, *self.rates(tick))
            self._inject(a, b, tick)
            if tick % self.stride == 0:
                self.checkpoints.setdefault(tick, (a, b))
        self.current = (target, a, b)
        return target, a, b

    def draw(self, canvas, now, palette):
        tick, a, b = self.state(now)
        density = np.clip(b * 2.45, 0, 1)
        # Colour ridges from concentration and optional directional relief, not particle sprites.
        dy, dx = np.gradient(a)
        light = (dx * 1.1 - dy) * self.relief * 1.35
        tone = np.clip(density + light, 0, 1)
        feed, kill = self.rates(tick)
        stops = np.asarray(palette[:4], dtype=np.float32)
        rgba = np.empty((*density.shape, 4), dtype=np.uint8)
        for index in range(4):
            component = np.interp(tone, [0, 0.28, 0.68, 1], stops[:, index])
            if index == 3:
                component *= np.clip((density - 0.035) * 2.9, 0, 1)
            rgba[:, :, index] = np.rint(component).astype(np.uint8)
        tile = Image.fromarray(rgba).resize(canvas.size, Image.Resampling.BICUBIC)
        canvas.alpha_composite(tile)
        landed = bisect_right(self.seed_ticks, tick)
        just_planted = self.by_tick.get(tick, ())
        return dict(
            tick=tick,
            seeds_planted=landed,
            seeded_this_tick=[s.report() for s in just_planted],
            mass=float(b.sum(dtype=np.float64)),
            coverage=float(np.mean(b > 0.10)),
            feed=feed,
            kill=kill,
        )

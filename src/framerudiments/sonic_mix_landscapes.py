"""Source-timed overhead shores and multitrack weather fronts."""

from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageDraw


@lru_cache(maxsize=8)
def _coordinates(width, height):
    return (
        np.linspace(0, 1, width, dtype=np.float32)[None, :],
        np.linspace(0, 1, height, dtype=np.float32)[:, None],
    )


def _field_size(canvas, largest):
    w, h = canvas.size
    scale = min(1, largest / max(w, h))
    return max(8, round(w * scale)), max(8, round(h * scale))


def _present(canvas, rgb, alpha):
    image = np.empty((*rgb.shape[:2], 4), dtype=np.uint8)
    image[:, :, :3] = np.clip(rgb, 0, 255)
    image[:, :, 3] = np.clip(alpha, 0, 255)
    canvas.alpha_composite(Image.fromarray(image).resize(canvas.size, Image.Resampling.BILINEAR))


def _tides(canvas, now, palette, seed, data):
    low, mid, high = data["bands"]
    swell, backwash, foam = (data[k] for k in ("swell", "backwash", "foam"))
    x, y = _coordinates(*_field_size(canvas, 320))
    phase = (seed % 1009) * 0.075
    coast = (
        0.52
        - 0.21 * (x - 0.5)
        + 0.075 * np.sin(x * 6.4 + phase)
        + 0.027 * np.sin(x * 16.3 + 1.2 + phase * 0.5)
    )
    # Incoming crests displace the whole shoreline; outgoing water leaves a
    # thin channel beyond the main line rather than replaying the same pulse.
    shore = coast - 0.125 * swell + 0.072 * backwash + 0.009 * mid * np.sin(33 * x + now * 1.1)
    z = y - shore
    wet = np.clip(1 - np.abs(z + 0.055 + backwash * 0.014) / (0.075 + swell * 0.032), 0, 1)
    speckle = np.sin(x * 471.2 + y * 651.1 + phase) * np.sin(x * 671.7 - y * 344.9 + 1.7)
    strata = np.cos(27 * y + 13 * x + 4.0 * np.cos(4 * x + phase))
    dry_sand = np.array((225, 185, 129), dtype=np.float32) + np.array(palette[1][:3]) * 0.075
    sand = dry_sand + (strata * 8 + speckle * 5)[:, :, None] - wet[:, :, None] * np.array((73, 58, 40))
    depth = np.clip(z * (1.9 + 0.35 * low), 0, 1)
    deep = np.array((9, 29, 57), dtype=np.float32) + np.array(palette[2][:3]) * 0.095
    shallows = np.array((28, 130, 141), dtype=np.float32) + np.array(palette[0][:3]) * 0.12
    water = shallows + (deep - shallows) * depth[:, :, None]
    wings = 0.5 + 0.5 * np.sin(52 * z + x * 10 * mid - now * (1.1 + swell * 2))
    surf_ribbons = wings**9 * np.clip(1 - z * 2.15, 0, 1)
    water += surf_ribbons[:, :, None] * np.array((23, 36, 44)) * (0.15 + swell * 0.85)
    outgoing = np.exp(-(((z - 0.043 - backwash * 0.07) / 0.017) ** 2))
    runnels = (0.5 + 0.5 * np.sin(x * 73 + 7 * np.sin(x * 11 + phase) - y * 44 + now * 2)) ** 3
    water -= (outgoing * runnels * backwash)[:, :, None] * np.array((18, 68, 75))
    rgb = np.where((z >= 0)[:, :, None], water, sand)

    # Two frequencies of lace lie on the breaker, with a sparse fan trailing it.
    width = 0.010 + 0.022 * foam + 0.007 * high
    front = np.exp(-(((z - 0.006 * np.sin(x * 94 + phase + now * 1.3)) / width) ** 2))
    fine = (0.5 + 0.5 * np.sin(x * (132 + high * 95) + 30 * z + 3 * np.sin(x * 29 - y * 49) + phase)) ** (
        2.2 - high
    )
    scatter = np.clip(1 - z / (0.02 + foam * 0.055), 0, 1) * (z > 0)
    cap = np.clip(
        front * (0.20 + 0.56 * foam + 0.14 * fine)
        + scatter * fine * (0.06 + high * 0.30)
        + outgoing * runnels * (0.46 * backwash),
        0,
        0.94,
    )
    rgb += (np.array((242, 252, 246)) - rgb) * cap[:, :, None]
    _present(canvas, rgb, 233 + 12 * np.clip(1 - abs(z) * 6, 0, 1))


_WEATHER_SITES = ((0.31, 0.67), (0.61, 0.31), (0.76, 0.61), (0.27, 0.32))
_ROLES = {"bass": 0, "vocal": 1, "drums": 2, "other": 3}


def _weather(canvas, now, palette, seed, data):
    x, y = _coordinates(*_field_size(canvas, 256))
    tracks, hits = data["tracks"], data["hits"]
    phase = (seed % 169) * 0.18
    # Contours underneath the weather fields read as a relief-map background.
    terrain = (
        0.57 * np.sin(13 * x + 6 * y + phase)
        + 0.37 * np.sin(-9 * x + 17 * y + 1.8 * phase)
        + 0.18 * np.sin(30 * x + 23 * y + 4.0 * np.sin(y * 4 + phase))
    )
    isolines = np.maximum(0, 1 - 17 * abs(np.sin(15 * terrain))) ** 2
    grid = (abs(np.sin(math.tau * x * 6)) < 0.028) | (abs(np.sin(math.tau * y * 5)) < 0.028)
    rgb = np.broadcast_to(np.array((10, 24, 33)), (*terrain.shape, 3)).astype(np.float32).copy()
    rgb += terrain[:, :, None] * np.array((4, 7, 5)) + isolines[:, :, None] * 12 + grid[:, :, None] * 9
    anchors = []
    occupied = {}
    for axis, (role, raw) in enumerate(tracks):
        group = _ROLES.get(role, 3)
        nth = occupied.get(group, 0)
        occupied[group] = nth + 1
        mx, my = _WEATHER_SITES[group]
        theta = phase + group * 1.7 + nth * 2.39996
        mx += min(nth, 3) * math.cos(theta) * 0.042
        my += min(nth, 3) * math.sin(theta) * 0.039
        ux, uy = math.cos(theta), math.sin(theta)
        mx += 0.020 * math.sin(now * 0.41 + theta)
        my += 0.020 * math.cos(now * 0.37 + theta)
        anchors.append((mx, my))
        values = np.asarray(raw, dtype=np.float32)
        values = (
            values[np.linspace(0, len(values) - 1, min(12, len(values)), dtype=np.intp)]
            if len(values)
            else [0.0]
        )
        tint = np.array(palette[group % len(palette)][:3], dtype=np.float32)
        # Historical position recedes upwind. Continuous density comes from
        # the actual sequence, rather than letting one current sample clone itself.
        density = np.zeros_like(terrain)
        n = max(1, len(values) - 1)
        for j, value in enumerate(values):
            if value <= 0.003:
                continue
            age = (len(values) - 1 - j) / n
            radius = (0.081, 0.049, 0.057, 0.054)[group] + (0.118 if group == 0 else 0.070) * value
            cx, cy = mx - ux * age * 0.27, my - uy * age * 0.20
            dx, dy = (x - cx), (y - cy)
            forward = dx * ux + dy * uy
            sideways = (-dx * uy + dy * ux) * (1.28 + 0.43 * (group == 1))
            q = (forward**2 + sideways**2) / (radius * radius)
            feather = np.maximum(0, 1 - q)
            density = np.maximum(density, feather**1.3 * value * (1 - 0.77 * age))

        little_eddies = 0.8 + 0.2 * np.sin(terrain * 4.9 + theta + now * 0.8)
        density *= little_eddies
        front = (
            np.exp(-(((density - 0.13) / 0.016) ** 2))
            + 0.76 * np.exp(-(((density - 0.30) / 0.020) ** 2))
            + 0.58 * np.exp(-(((density - 0.50) / 0.035) ** 2))
        )
        fill = np.minimum(0.78, 1.17 * density + front * 0.27) * (density > 0.034)
        rgb += (tint - rgb) * fill[:, :, None]
        if values[-1] > 0.04:
            eye = np.exp(-((x - mx) ** 2 + (y - my) ** 2) / 0.00011)
            rgb += eye[:, :, None] * tint * (0.18 + 0.35 * values[-1])

    # Retain an actual peak-driven radar impulse. Other stems never cause it.
    _present(canvas, rgb, 215 - 8 * isolines)
    overlay = Image.new("RGBA", canvas.size)
    draw = ImageDraw.Draw(overlay)
    w, h = overlay.size
    for axis, age, strength in hits:
        if not 0 <= axis < len(anchors) or tracks[axis][0] != "drums" or not 0 <= age < 0.52 or strength <= 0:
            continue
        mx, my = anchors[axis]
        cx, cy = mx * w, my * h
        radius = min(w, h) * (0.032 + age * (0.30 + 0.25 * strength))
        alpha = round(220 * (1 - age / 0.52) ** 1.5 * strength)
        draw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            outline=(255, 239, 206, alpha),
            width=max(1, round(min(w, h) * (0.002 + strength * 0.008))),
        )
        spark = radius * 0.75
        if age < 0.22:
            draw.line((cx - spark, cy, cx + spark, cy), fill=(255, 250, 229, alpha))
            draw.line((cx, cy - spark, cx, cy + spark), fill=(255, 250, 229, alpha))
    canvas.alpha_composite(overlay)


def draw_landscapes(mode, canvas, now, palette, seed, data):
    """Render a bounded graphic at its requested source time, with no state."""
    if min(canvas.size) < 8:
        return
    if mode == "spectral-tides":
        _tides(canvas, now, palette, seed, data)
    elif mode == "stem-weather-map":
        _weather(canvas, now, palette, seed, data)
    else:
        raise ValueError(f"Unknown mix landscape visualiser: {mode}")

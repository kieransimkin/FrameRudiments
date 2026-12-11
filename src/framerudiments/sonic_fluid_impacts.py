"""Analytic droplet impacts and a bounded signed ripple field for transient art."""

from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageDraw


# Each axis keeps its own site across the whole show, so hits from separate
# stems can be followed even when their ripple packets interfere.
SITES = (
    (0.31, 0.62),
    (0.67, 0.68),
    (0.48, 0.49),
    (0.57, 0.81),
    (0.22, 0.76),
    (0.78, 0.54),
    (0.36, 0.84),
    (0.77, 0.80),
)


@lru_cache(maxsize=12)
def _lattice(width, height):
    """Normalised sample coordinates; no time-varying state is cached."""
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    return x, y


def ripple_field(width, height, bands, hits, lifetime, controls):
    """Return signed height and local impact glints on the bounded UV lattice."""
    x, y = _lattice(width, height)
    low, mid, high = bands
    speed = (0.32 + low * 0.09) * controls["speed"]
    damping = controls["damping"]
    spread = controls["spread"]
    field = np.zeros((height, width), dtype=np.float32)
    front_glow = np.zeros_like(field)
    for axis, age, strength in hits:
        if not 0 <= age < lifetime or strength <= 0:
            continue
        sx, sy = SITES[axis]
        front = speed * age
        extent = max(front, 0.075)
        x0, x1 = np.searchsorted(x[0], [sx - extent, sx + extent])
        y0, y1 = np.searchsorted(y[:, 0], [sy - extent / 1.77, sy + extent / 1.77])
        tile = np.s_[y0:y1, x0:x1]
        distance = np.sqrt((x[:, x0:x1] - sx) ** 2 + ((y[y0:y1] - sy) * 1.77) ** 2)
        behind = front - distance
        # Evaluate only behind the leading front. The signed sum is computed
        # before shading, so neighbouring crests and troughs really cancel.
        packet_width = spread * (0.065 + 0.047 * low + 0.034 * age)
        zone = np.clip(behind / packet_width, 0, 1)
        support = zone * (1 - zone) * 4 * (behind < packet_width)
        primary = np.cos(math.tau * behind / (0.073 + 0.028 * low))
        capillary = 0.37 * high * np.cos(math.tau * behind / (0.028 + 0.007 * mid))
        envelope = strength * math.exp(-damping * age * 1.5) * (1 - age / lifetime) ** 0.65
        field[tile] += envelope * support * (primary + capillary)
        # A soft displaced meniscus is also visible at the source instantly.
        front_glow[tile] += (
            strength * math.exp(-age * 14) * np.exp(-(distance**2) / (0.00023 + 0.00016 * spread))
        )
    return field, front_glow


def _ripple_pool(canvas, bands, hits, palette, lifetime, controls):
    w, h = canvas.size
    ratio = min(1.0, 224 / max(w, h))
    width, height = max(8, round(w * ratio)), max(8, round(h * ratio))
    x, y = _lattice(width, height)
    mid = bands[1]
    field, front_glow = ripple_field(width, height, bands, hits, lifetime, controls)
    # Shading acts on the signed height field and its slopes. No per-hit
    # circles are drawn, and tone mapping is smooth for stacked sources.
    dy, dx = np.gradient(field)
    light = np.tanh((0.52 * dx - 0.75 * dy) * (10 + 8 * mid) + field * 0.51)
    sheen = np.clip(light, 0, 1)
    shade = np.clip(-light, 0, 1)
    crest = np.maximum(0, sheen - 0.26) * 1.22 + front_glow * 0.75
    # Soft perspective edge, with a quiet fine line near the horizon.
    left = 0.13 - 0.13 * y
    edge = np.clip((y - 0.29) * 12, 0, 1) * np.clip((x - left) * 18, 0, 1)
    edge *= np.clip((1 - left - x) * 18, 0, 1) * np.clip((1 - y) * 18, 0, 1)
    horizon = np.exp(-(((y - 0.38) / 0.006) ** 2)) * (0.53 + 0.47 * np.cos((x - 0.5) * math.pi))
    output = np.empty((height, width, 4), dtype=np.uint8)
    for channel, base in enumerate((12, 27, 45)):
        bright = palette[0][channel] * 0.62 + 255 * 0.38
        valley = palette[2][channel] * 0.47
        rgb = base + bright * (sheen * 0.51 + crest * 0.29) + valley * shade * 0.52 + horizon * 15
        output[:, :, channel] = np.clip(rgb, 0, 255)
    output[:, :, 3] = np.clip(edge * (85 + 172 * np.abs(light) + 132 * crest + horizon * 33), 0, 255)
    layer = Image.fromarray(output).resize((w, h), Image.Resampling.BILINEAR)
    canvas.alpha_composite(layer)


def _ink(colour, opacity):
    return (*colour[:3], round(colour[3] * min(1, max(0, opacity))))


def _ellipse(draw, x, y, rx, ry, **style):
    draw.ellipse((x - rx, y - ry, x + rx, y + ry), **style)


def drop_has_landed(age, drop_seconds):
    """Include an exact contact when binary time arithmetic undershoots by epsilon."""
    return age >= drop_seconds - 1e-9


def _crowns(canvas, bands, hits, palette, seed, lifetime, controls):
    w, h = canvas.size
    scale = min(w, h)
    low, mid, high = bands
    drop_seconds = controls["drop_seconds"]
    spread = controls["spread"]
    speed = controls["speed"]
    damping = controls["damping"]
    draw = ImageDraw.Draw(canvas)

    # Quiet pool plane; separate foreground contours provide the crown's
    # reflection cue but are not a substitute for the flight and impact.
    draw.polygon(
        [(w * 0.13, h * 0.39), (w * 0.87, h * 0.39), (w * 0.98, h * 0.94), (w * 0.02, h * 0.94)],
        fill=(14, 31, 48, 94),
        outline=(84, 137, 176, 100),
    )
    for j in range(7):
        d = j / 7
        y = h * (0.40 + d**1.6 * 0.50)
        inset = w * (0.14 - 0.10 * d)
        draw.line((inset, y, w - inset, y), fill=(123, 175, 199, 21 + j * 3))

    for axis, age, strength in hits:
        if age < 0 or strength <= 0:
            continue
        sx, sy = SITES[axis]
        x, y = w * sx, h * sy
        tint = palette[axis % len(palette)]
        if not drop_has_landed(age, drop_seconds):
            d = age / drop_seconds
            z = h * (0.16 + (sy - 0.16) * d * d)
            r = scale * (0.011 + strength * 0.023)
            tail = r * (0.32 + 2.1 * d)
            draw.polygon(
                [(x, z - r - tail), (x - r * 0.83, z), (x, z + r), (x + r * 0.83, z)],
                fill=_ink(tint, 0.88),
            )
            _ellipse(draw, x, z, r, r * 0.85, fill=_ink(tint, 0.98))
            _ellipse(draw, x - r * 0.2, z - r * 0.2, r * 0.33, r * 0.21, fill=(232, 250, 255, 208))
            continue

        elapsed = max(0.0, age - drop_seconds)
        wet_lifetime = lifetime - drop_seconds
        if elapsed >= wet_lifetime:
            continue
        impact_fade = (1 - elapsed / wet_lifetime) ** 1.24 * math.exp(-damping * elapsed)
        time = elapsed * speed
        splash_radius = scale * (0.015 + spread * time * (0.31 + strength * 0.09))
        for ring in range(2):
            rr = splash_radius * (1.16 + ring * 0.36)
            _ellipse(
                draw,
                x,
                y,
                rr,
                rr * 0.28,
                outline=_ink(tint, impact_fade * (0.69 - 0.23 * ring)),
                width=max(1, round(scale * (0.007 - ring * 0.002))),
            )
        if time > 0.57:
            continue

        # The crown starts at zero height at the instant the analytic fall
        # reaches the surface. It rises and closes on a ballistic arc.
        height = scale * (0.34 + 0.58 * strength) * max(0, time - 1.95 * time * time)
        prongs = 6 + round(high * 4)
        phase = (seed % 97) * 0.038 + axis * 1.07
        opacity = min(1, 0.39 + 2.1 * time) * impact_fade
        rim = []
        base = []
        for j in range(prongs * 2):
            a = phase + math.pi * j / prongs
            dx, dy = math.cos(a), math.sin(a)
            tip = j % 2 == 0
            radial = splash_radius * (1 if tip else 0.86)
            lift = height * (0.84 + 0.19 * math.sin(j * 2.8 + axis) if tip else 0.38)
            rim.append((x + dx * radial, y + dy * radial * 0.29 - lift))
            base.append((x + dx * radial * 0.64, y + dy * radial * 0.17))
        for j in sorted(range(len(rim)), key=lambda k: base[k][1]):
            m = (j + 1) % len(rim)
            facing = 0.43 + 0.37 * (math.sin(phase + j * math.pi / prongs) + 1) / 2
            draw.polygon((base[j], rim[j], rim[m], base[m]), fill=_ink(tint, opacity * facing))
        draw.line([*rim, rim[0]], fill=_ink(tint, opacity * 0.98), width=max(1, round(scale * 0.007)))
        for j in range(prongs):
            a = phase + j * math.tau / prongs
            t = max(0, time - 0.037 - 0.016 * (j % 3))
            if t <= 0:
                continue
            drift = scale * t * spread * (0.3 + 0.29 * strength + 0.16 * mid) * (1 + (j % 3) * 0.1)
            lift = scale * max(0, t * (0.85 + 0.61 * strength + 0.17 * (j % 3)) - 3 * t * t)
            if lift <= 0:
                continue
            cy = y + math.sin(a) * drift * 0.37 - lift
            rr = scale * (0.006 + high * 0.003 + strength * 0.004) * (1 - t * 0.72)
            _ellipse(draw, x + math.cos(a) * drift, cy, rr, rr * 0.85, fill=_ink(tint, 0.92 * impact_fade))


def draw_impacts(mode, canvas, bands, hits, now, palette, seed, lifetime, controls):
    """Render from immutable hit ages: arbitrary seeking has no warm-up step."""
    if min(canvas.size) < 8:
        return
    if mode == "ripple-pool":
        _ripple_pool(canvas, bands, hits, palette, lifetime, controls)
    elif mode == "droplet-crowns":
        _crowns(canvas, bands, hits, palette, seed, lifetime, controls)
    else:
        raise ValueError(f"Unknown fluid impact visualiser: {mode}")

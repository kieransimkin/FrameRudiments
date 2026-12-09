"""Seekable glass, fountain and viscous-droplet artwork."""

from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageDraw

from .sonic_fluid_impacts import drop_has_landed


_SITES = (
    (0.28, 0.62),
    (0.70, 0.65),
    (0.49, 0.46),
    (0.52, 0.83),
    (0.14, 0.77),
    (0.86, 0.52),
    (0.36, 0.82),
    (0.80, 0.85),
)


def _ink(tint, opacity):
    return (*tint[:3], round(tint[3] * min(1, max(0, opacity))))


def _oval(draw, x, y, rx, ry, **options):
    draw.ellipse((x - rx, y - ry, x + rx, y + ry), **options)


def _water_glass(canvas, bands, hits, palette, seed, lifetime, controls):
    w, h = canvas.size
    scale = min(w, h)
    draw = ImageDraw.Draw(canvas)
    low, mid, high = bands
    contact = controls["drop_seconds"]
    stroke = max(1, round(scale * 0.004))
    pane = [(w * 0.055, h * 0.08), (w * 0.95, h * 0.05), (w * 0.95, h * 0.89), (w * 0.055, h * 0.93)]
    draw.polygon(pane, fill=(13, 37, 60, 104))
    for j in range(9):
        px = w * (0.075 + j * 0.104)
        py = h * (0.92 - j * 0.0045)
        draw.line(
            (px, h * 0.09, px - w * 0.012, py), fill=_ink(palette[2], 0.085 + high * 0.10), width=stroke
        )
    for j in range(5):
        py = h * (0.14 + j * 0.17)
        draw.line(
            (w * 0.055, py, w * 0.95, py - h * 0.04), fill=_ink(palette[0], 0.17 + mid * 0.10), width=stroke
        )
    draw.line([*pane, pane[0]], fill=(121, 189, 219, 148), width=stroke)

    for axis, age, strength in hits:
        if age < 0 or strength <= 0:
            continue
        sx, sy = _SITES[axis]
        tint = palette[axis % len(palette)]
        r = scale * (0.014 + 0.031 * strength)
        x, y = w * sx, h * (sy * 0.69)
        slant = ((seed + axis) % 7 - 3) * 0.04 * w * controls["spread"]
        if not drop_has_landed(age, contact):
            phase = age / contact
            px = x + slant * (1 - phase)
            py = y - h * 0.29 * (1 - phase**1.7)
            draw.line((px + slant * 0.12, py - r * 2.5, px, py), fill=_ink(tint, 0.69), width=stroke)
            _oval(draw, px, py, r * 0.64, r, fill=_ink(tint, 0.88))
            continue
        elapsed = max(0.0, age - contact)
        if elapsed >= lifetime:
            continue
        decay = (1 - elapsed / lifetime) ** 0.72 * math.exp(-controls["damping"] * elapsed * 0.17)
        travel = min(h * 0.31, h * elapsed**1.25 * (0.24 + 0.20 * strength + 0.06 * low) * controls["speed"])
        px = x + min(travel, h * 0.16) * math.sin(axis * 1.18 + seed) * 0.22 * controls["spread"]
        py = y + travel
        # A thin retained track plus isolated older capillary beads.
        if travel > 0:
            draw.line((x, y, px, py), fill=_ink(tint, 0.47 * decay), width=max(1, round(r * 0.48)))
            for n in range(1, 5):
                f = n / 5
                rx = r * (0.115 + 0.14 * math.sin(axis + n * 2.31) ** 2)
                _oval(draw, x + (px - x) * f, y + travel * f, rx, rx * 1.4, fill=_ink(tint, 0.68 * decay))
        rx = r * (0.7 + 0.38 * math.exp(-elapsed * 17))
        ry = r * (0.9 + 0.52 * min(1, elapsed * 8))
        _oval(
            draw,
            px,
            py,
            rx,
            ry,
            fill=_ink(tint, 0.28 * decay),
            outline=_ink(tint, 0.87 * decay),
            width=stroke,
        )
        # Curved, slightly offset reflections read as a convex water lens.
        bounds = (px - rx * 0.78, py - ry * 0.84, px + rx * 0.78, py + ry * 0.83)
        draw.arc(
            bounds, 198, 290, fill=_ink((235, 252, 255, 255), (0.80 + high * 0.195) * decay), width=stroke
        )
        draw.arc(bounds, 16, 142, fill=_ink(palette[(axis + 1) % len(palette)], 0.72 * decay), width=stroke)
        draw.line(
            (px - rx * 0.49, py + ry * 0.14, px, py - ry * 0.38, px + rx * 0.32, py - ry * 0.42),
            fill=_ink((229, 248, 254, 255), (0.3 + 0.45 * mid) * decay),
            width=stroke,
        )


def _fountain(canvas, bands, hits, palette, seed, lifetime, controls):
    w, h = canvas.size
    scale = min(w, h)
    draw = ImageDraw.Draw(canvas)
    low, mid, high = bands
    stroke = max(1, round(scale * 0.004))
    contact = controls["drop_seconds"]
    emitter = w * 0.50, h * 0.82
    for j, (sx, _) in enumerate(_SITES):
        if j >= 4 and not any(axis == j for axis, _, _ in hits):
            continue
        x, y = w * sx, h * (0.74 + 0.065 * (j % 2))
        tint = palette[j % len(palette)]
        for half in (0.9, 1):
            _oval(
                draw,
                x,
                y,
                scale * 0.082 * half,
                scale * 0.029 * half,
                outline=_ink(tint, 0.24 + low * 0.15),
                width=stroke,
            )
    _oval(
        draw,
        *emitter,
        scale * 0.045,
        scale * 0.025,
        fill=(18, 48, 67, 134),
        outline=(107, 204, 218, 192),
        width=stroke,
    )

    for axis, age, strength in hits:
        if age < 0 or strength <= 0:
            continue
        tint = palette[axis % len(palette)]
        tx, ty = w * _SITES[axis][0], h * (0.74 + 0.065 * (axis % 2))
        reach = min(0.52, (0.25 + 0.20 * strength + 0.06 * low) * controls["spread"])
        if not drop_has_landed(age, contact):
            phase = age / contact

            def at(p):
                return (
                    emitter[0] + p * (tx - emitter[0]),
                    emitter[1] + p * (ty - emitter[1]) - h * reach * 4 * p * (1 - p),
                )

            # A short packet of beads follows the same launch parabola.
            for n in range(4, -1, -1):
                p = phase - n * 0.041
                if p < 0:
                    continue
                x, y = at(p)
                r = scale * (0.011 + 0.012 * strength) * (1 - n * 0.14)
                _oval(draw, x, y, r, r * 0.83, fill=_ink(tint, 0.97 - n * 0.12))
                if n == 0:
                    _oval(draw, x - r * 0.23, y - r * 0.31, r * 0.39, r * 0.27, fill=(233, 254, 255, 225))
            continue
        spent = max(0.0, age - contact)
        if spent >= lifetime:
            continue
        t = spent * controls["speed"]
        fade = (1 - spent / lifetime) * math.exp(-spent * controls["damping"])
        wave = scale * (0.019 + t * (0.14 + 0.16 * strength))
        _oval(draw, tx, ty, wave, wave * 0.28, outline=_ink(tint, fade * 0.84), width=stroke)
        for j in range(5 + round(3 * high)):
            a = j * 2.39996 + seed * 0.03
            lift = max(0, (0.35 + 0.30 * strength + 0.07 * (j % 3)) * t - 1.74 * t * t)
            if t > 0 and lift <= 0:
                continue
            dx = scale * t * (0.22 + 0.20 * mid) * math.cos(a) * controls["spread"]
            dy = scale * t * 0.09 * math.sin(a)
            radius = scale * (0.005 + strength * 0.005) * (1 - 0.4 * min(1, t))
            _oval(draw, tx + dx, ty + dy - scale * lift, radius, radius, fill=_ink(tint, 0.88 * fade))


@lru_cache(maxsize=8)
def _grid(width, height):
    return np.linspace(0, width - 1, width, dtype=np.float32), np.linspace(
        0, height - 1, height, dtype=np.float32
    )


def _merger(canvas, bands, hits, palette, lifetime, controls):
    w, h = canvas.size
    fit = min(1, 224 / max(canvas.size))
    iw, ih = max(8, round(w * fit)), max(8, round(h * fit))
    scale = min(iw, ih)
    x_axis, y_axis = _grid(iw, ih)
    contact = controls["drop_seconds"]
    low, mid, high = bands
    field = np.zeros((ih, iw), dtype=np.float32)
    tint_sum = np.zeros((ih, iw, 3), dtype=np.float32)

    def bead(x, y, rx, ry, tint, volume=1):
        # Compact radial kernels combine BEFORE the isosurface threshold.
        # Opposing lobes join smoothly instead of just overlaying circles.
        x0, x1 = np.searchsorted(x_axis, [x - rx, x + rx])
        y0, y1 = np.searchsorted(y_axis, [y - ry, y + ry])
        u = ((x_axis[None, x0:x1] - x) / rx) ** 2 + ((y_axis[y0:y1, None] - y) / ry) ** 2
        mass = np.maximum(0, 1 - u) ** 2 * volume
        field[y0:y1, x0:x1] += mass
        tint_sum[y0:y1, x0:x1] += mass[:, :, None] * np.asarray(tint[:3], dtype=np.float32)

    selected = {axis for axis, _, _ in hits}
    for axis, (sx, sy) in enumerate(_SITES):
        if axis < 4 or axis in selected:
            tint = palette[axis % len(palette)]
            bead(sx * iw, sy * ih, scale * 0.122, scale * 0.035, tint, 0.76)
    for axis, age, strength in hits:
        if age < 0 or strength <= 0:
            continue
        sx, sy = _SITES[axis]
        x, y = sx * iw, sy * ih
        tint = palette[axis % len(palette)]
        radius = scale * (0.029 + 0.052 * strength)
        if not drop_has_landed(age, contact):
            t = age / contact
            z = y - radius * 0.49 - ih * (sy - 0.10) * (1 - t * t)
            bead(x, z, radius, radius * (1.04 + t * 0.25), tint)
            continue
        elapsed = max(0.0, age - contact)
        if elapsed >= lifetime:
            continue
        t = elapsed * controls["speed"]
        fade = (1 - elapsed / lifetime) ** 0.9 * math.exp(-elapsed * controls["damping"] * 0.36)
        compression = math.sin(math.pi * min(1, t * 4))
        spread = controls["spread"]
        bead(
            x,
            y - radius * 0.49 * math.exp(-5.3 * t),
            radius * (1 + compression * (0.30 + low * 0.42) * spread),
            radius * max(0.40, 1.29 - 0.71 * compression),
            tint,
            fade,
        )
        # Lobes stretch from the same drop then recoil. Their field volumes
        # taper, preventing detached specks from persisting after the cause.
        shoulder = min(1, t * 10) * math.exp(-t * (2.4 + mid))
        for sign in (-1, 1):
            lift = max(0, (0.97 + 0.23 * strength + 0.09 * high) * (t - 0.09) - 3.4 * (t - 0.09) ** 2)
            bead(
                x + sign * radius * (0.25 + 1.32 * shoulder * spread),
                y - scale * lift * 0.34,
                radius * (0.47 + 0.34 * shoulder),
                radius * (0.24 + 0.24 * shoulder),
                tint,
                0.76 * fade * shoulder,
            )
    dy, dx = np.gradient(field)
    specular = np.clip((0.60 * dx + 0.84 * dy) * (4.6 + 2 * high), 0, 1)
    shadow = np.clip((-0.60 * dx - 0.84 * dy) * 3.6, 0, 1)
    pigment = tint_sum / np.maximum(1e-6, field[:, :, None])
    alpha = np.clip((field - 0.31) * 8, 0, 1)
    rgb = pigment * (0.75 + np.clip(field, 0, 2)[:, :, None] * 0.14 - shadow[:, :, None] * 0.34)
    rgb += 167 * specular[:, :, None] ** 1.67
    output = np.empty((ih, iw, 4), dtype=np.uint8)
    output[:, :, :3] = np.clip(rgb, 0, 255)
    output[:, :, 3] = np.round(238 * alpha)
    canvas.alpha_composite(Image.fromarray(output).resize(canvas.size, Image.Resampling.BILINEAR))


def draw_droplets(mode, canvas, bands, hits, now, palette, seed, lifetime, controls):
    """Render only from analytical age, with no mutable particle state."""
    if min(canvas.size) < 8:
        return
    if mode == "droplet-glass":
        _water_glass(canvas, bands, hits, palette, seed, lifetime, controls)
    elif mode == "droplet-fountain":
        _fountain(canvas, bands, hits, palette, seed, lifetime, controls)
    elif mode == "droplet-merger":
        _merger(canvas, bands, hits, palette, lifetime, controls)
    else:
        raise ValueError(f"Unknown droplet visualiser: {mode}")

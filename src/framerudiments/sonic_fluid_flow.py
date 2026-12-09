"""Source-timed pigment plumes and analytic vortex-warped tracer fields."""

from functools import lru_cache
from math import cos, exp, pi, sin, sqrt, tau
from random import Random

from PIL import Image, ImageDraw, ImageFilter

_VORTEX_EDGE = exp(-9)


def _pigment(tint, light, amount):
    rgb = tuple(round(channel + (252 - channel) * light) for channel in tint[:3])
    return rgb + (round(tint[3] * max(0, min(1, amount))),)


def _stroke(unit, fraction):
    return max(1, round(unit * fraction))


def _spot(draw, x, y, radius, fill):
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=fill)


@lru_cache(maxsize=128)
def _plume_seed(seed, axis):
    rng = Random(seed * 521 + axis * 10301)
    origin = (0.27 + 0.46 * rng.random(), 0.56 + 0.17 * rng.random())
    direction = rng.uniform(-0.9, 0.9)
    threads = tuple((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.5, 1)) for _ in range(21))
    return origin, direction, threads


def _ink(canvas, bands, hits, now, palette, seed, lifetime, controls):
    if not hits:
        return
    w, h = canvas.size
    unit = min(w, h)
    low, mid, high = bands
    speed, damping, spread = (controls[key] for key in ("speed", "damping", "spread"))
    # Select the strongest surviving drops; layer old blooms underneath newer cores.
    active = sorted(
        (
            (strength * (1 - min(1, age / lifetime)) ** (0.48 + damping * 0.74), axis, age, strength)
            for axis, age, strength in hits
        ),
    )
    active = sorted(active[-12:], key=lambda item: (-item[2], item[1]))
    # Diffuse pigment only needs a coarse surface; keep the marbling crisp
    # at the real resolution without allocating one 4K wash per active hit.
    ratio = min(1, 960 / max(w, h))
    wash_size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
    wash_w, wash_h = wash_size
    wash_unit = min(wash_w, wash_h)
    veil = Image.new("RGBA", wash_size)
    details = Image.new("RGBA", canvas.size)
    glint = ImageDraw.Draw(details)
    for density, axis, age, strength in active:
        if density < 0.002:
            continue
        tint = palette[axis % len(palette)]
        (u, v), lean, threads = _plume_seed(seed, axis)
        t = age / lifetime
        travel = 1 - exp(-t * speed * (1.55 + 1.10 * low))
        expansion = (0.026 + 0.13 * sqrt(travel)) * spread
        rise = (0.32 + 0.17 * mid) * travel
        # The winding direction depends on the injector, not the render order.
        direction = -1 if axis % 2 else 1
        curl = direction * travel * (1.1 + 4.55 * mid + 1.9 * high)
        vapor = Image.new("RGBA", wash_size)
        draw = ImageDraw.Draw(vapor)
        radius = wash_unit * (0.009 + 0.041 * travel * spread)
        _spot(draw, wash_w * u, wash_h * v, radius, _pigment(tint, 0.10, density * (0.78 - 0.49 * travel)))

        # A stem fans out, travels upward and curls at the end: parallel threads
        # trace the spread instead of relying on a fixed cloud sprite.
        for k, (side, wobble, amplitude) in enumerate(threads):
            points = []
            for j in range(25):
                q = j / 24
                roll = curl * q**1.65 + side * (0.46 + q * 1.45) + wobble * 0.32
                radius = q * expansion * amplitude * (0.62 + 0.38 * q)
                x = u + lean * 0.31 * travel * q + radius * sin(roll)
                x += 0.028 * sin(now * 0.56 + axis + 5 * q) * travel * q
                y = v - rise * q + radius * 0.74 * cos(roll)
                points.append((x, y))
            ink = _pigment(tint, 0.06, density * (0.24 + amplitude * 0.54))
            haze = (0.008 + 0.028 * max(0.18, travel) * (1.25 - abs(side))) * sqrt(spread)
            wash_points = [(x * wash_w, y * wash_h) for x, y in points]
            draw.line(wash_points, fill=ink, width=_stroke(wash_unit, haze), joint="curve")
            ex, ey = wash_points[-1]
            _spot(draw, ex, ey, wash_unit * haze, _pigment(tint, 0.12, density * 0.43 * amplitude))
            if not k % 2:
                glint.line(
                    [(x * w, y * h) for x, y in points[7:]],
                    fill=_pigment(tint, 0.22 + 0.35 * high, density * travel * (0.38 + 0.32 * high)),
                    width=_stroke(unit, 0.0012 + 0.0017 * strength),
                )

        veil.alpha_composite(vapor)
        core = unit * (0.004 + 0.010 * strength) * (1 - 0.65 * travel)
        _spot(glint, w * u, h * v, core, _pigment(tint, 0.43, density * (1 - 0.52 * travel)))
    haze = veil.filter(ImageFilter.GaussianBlur(wash_unit * (0.003 + 0.015 * spread)))
    # The blurred wash extends beyond the fine marbled threads.
    if wash_size != canvas.size:
        haze = haze.resize(canvas.size, Image.Resampling.BILINEAR)
    canvas.alpha_composite(haze)
    canvas.alpha_composite(details)


def _rotate(x, y, cx, cy, radius, curl, aspect):
    x0, y0 = (x - cx) * aspect, y - cy
    r2 = (x0 * x0 + y0 * y0) / (radius * radius)
    if r2 >= 9:
        return x, y
    angle = curl * (exp(-r2) - _VORTEX_EDGE)
    co, si = cos(angle), sin(angle)
    return cx + (x0 * co - y0 * si) / aspect, cy + x0 * si + y0 * co


def _tracers(canvas, bands, hits, now, palette, seed, lifetime, controls):
    w, h = canvas.size
    unit = min(w, h)
    low, mid, high = bands
    speed, damping, spread = (controls[key] for key in ("speed", "damping", "spread"))
    phase = tau * ((seed % 79) / 79)
    clock = now * speed
    aspect = w / h
    resistance = 0.62 + 0.38 * sqrt(damping)
    vortices = [
        (
            0.36 + 0.062 * sin(clock * 0.49 + phase),
            0.48 + 0.13 * sin(clock * 0.41),
            (0.079 + 0.19 * low) * spread,
            (0.30 + 4.04 * mid) / resistance,
        ),
        (
            0.67 + 0.047 * cos(clock * 0.54 + phase),
            0.52 + 0.16 * cos(clock * 0.63),
            (0.065 + 0.137 * mid) * spread,
            -(0.22 + 3.65 * low) / resistance,
        ),
    ]
    decay = min(lifetime, 0.38) / sqrt(damping)
    turbulence = sorted(
        ((strength * exp(-age / decay), axis, age) for axis, age, strength in hits), reverse=True
    )[:4]
    for strength, axis, age in turbulence:
        if strength > 0.015:
            x = 0.14 + 0.72 * ((0.71 + axis * 0.382 - 0.008 * (seed % 61)) % 1)
            y = 0.23 + 0.52 * ((0.29 + axis * 0.57) % 1)
            vortices.append(
                (
                    x + 0.070 * speed * age,
                    y,
                    spread * (0.036 + 0.094 * strength + 0.05 * age),
                    strength * (0.65 + 4.5 * high) * (-1 if axis % 2 else 1) / resistance,
                )
            )

    # This sheet of uniformly spaced tracers stays parallel upstream. Local
    # rotations displace it continuously and bend whole threads into vortices.
    draw = ImageDraw.Draw(canvas)
    threads, samples = 36, 152
    for lane in range(threads):
        baseline = 0.10 + 0.80 * lane / (threads - 1)
        points = []
        for i in range(samples + 1):
            x = i / samples
            y = baseline + (0.006 + 0.048 * mid) * sin(2 * tau * x - 1.2 * clock + phase)
            y += 0.018 * low * cos(x * tau + baseline * pi + clock)
            for cx, cy, radius, curl in vortices:
                x, y = _rotate(x, y, cx, cy, radius, curl, aspect)
            points.append((x * w, y * h))

        # Close filament spacing and restrained hues separate this from the three-band braid.
        tint = palette[0] if lane % 8 else palette[1]
        alpha = (0.15 + 0.20 * mid + 0.32 * high) * (0.64 + 0.36 * sin(baseline * pi))
        draw.line(points, fill=_pigment(tint, 0.18, alpha), width=_stroke(unit, 0.0015))
        if lane % 2:
            continue
        for i in range(4):
            pos = (i / 4 + 0.073 * clock + lane * 0.067) % 1
            at = round(pos * (samples - 4))
            tail = points[at : at + 4 + int(5 * high)]
            draw.line(
                tail,
                fill=_pigment(tint, 0.47 + 0.28 * high, 0.32 + 0.60 * high),
                width=_stroke(unit, 0.0025 + 0.0021 * high),
            )


def draw_flow(mode, canvas, bands, hits, now, palette, seed, lifetime, controls):
    """Draw a deterministic flow sample from already aligned motion inputs."""
    {"ink-eddies": _ink, "laminar-currents": _tracers}[mode](
        canvas, bands, hits, now, palette, seed, lifetime, controls
    )

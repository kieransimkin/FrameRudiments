"""Deterministic raster artwork for continuous-spectrum scenes."""

from math import cos, exp, pi, sin, tau
from random import Random

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _ink(colour, amount):
    return (*colour[:3], round(colour[3] * min(1, max(0, amount))))


def _stroke(scale, fraction):
    return max(1, round(scale * fraction))


def _path(points, draw, colour, width):
    draw.line(points, fill=colour, width=width, joint="curve")


def _flash(hits, window):
    return max((strength * exp(-age / window) for _, age, strength in hits), default=0.0)


def _caustics(canvas, bands, hits, now, palette, seed, lifetime):
    low, mid, high = bands
    width, height = canvas.size
    scale = min(width, height)
    flash = _flash((hit for hit in hits if hit[0] == 0), min(lifetime, 0.10))
    phase = (seed % 199) * tau / 199
    glow = Image.new("RGBA", canvas.size)
    gd, draw = ImageDraw.Draw(glow), ImageDraw.Draw(canvas)
    count = 72
    for index in range(19):
        lane = (index - 9) / 9
        tint = palette[0 if lane < -0.32 else 2 if lane > 0.32 else 1]
        light = (0.25 + 0.49 * (low if lane < -0.32 else high if lane > 0.32 else mid)) * (
            1 - 0.39 * abs(lane)
        )
        points = []
        for i in range(count + 1):
            u = i / count
            bow = sin(tau * (u * 0.87 - now * 0.24) + phase)
            fold = sin(tau * (1.73 * u + lane * 0.66 + now * 0.13) - phase)
            refract = sin(tau * (2.9 * u - now * 0.16) + lane * 2.12)
            y = (
                0.50
                + lane * (0.138 + 0.045 * low) * (1 - 0.72 * flash)
                + bow * (0.060 + 0.116 * low)
                + fold * (0.017 + 0.053 * mid)
                + refract * (0.003 + 0.024 * high) * abs(lane)
            )
            points.append((width * u, height * y))
        _path(points, gd, _ink(tint, 0.23 + 0.35 * light), _stroke(scale, 0.015 + 0.027 * (low + flash)))
        _path(points, draw, _ink(tint, light + 0.47 * flash), _stroke(scale, 0.002 + 0.003 * flash))
        if index % 3 == 1:
            for i in range(5 + index % 5, count, 16):
                x, y = points[i]
                local = 0.5 + 0.5 * sin(i * 1.7 + lane * 7 - now * 1.67)
                radius = scale * (0.002 + 0.007 * high * local + 0.006 * flash)
                alpha = (0.10 + 0.72 * high * local + 0.45 * flash) * light
                draw.ellipse(
                    (x - radius, y - radius, x + radius, y + radius), fill=_ink((235, 248, 255, 255), alpha)
                )
    # The glow underlies the bright hairlines, keeping their transient focus distinct.
    result = glow.filter(ImageFilter.GaussianBlur(scale * (0.012 - 0.007 * flash)))
    result.alpha_composite(canvas)
    canvas.paste(result)


def _cloud(draw, x, y, rx, ry, tint, density):
    draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=_ink(tint, density))


def _weather(canvas, bands, hits, now, palette, seed, lifetime):
    low, mid, high = bands
    width, height = canvas.size
    # Cloud silhouettes are deliberately soft: generate the air on a small grid, then upsample.
    w, h = min(width, 640), min(height, 640)
    unit = min(w, h)
    rng = Random(seed)
    fog = Image.new("RGBA", (w, h))
    storm = ImageDraw.Draw(fog)
    for i in range(44):
        j = (i / 44 + now * 0.032 + 0.09 * low) % 1.25 - 0.125
        swell = sin(j * 7.2 - now * 0.36) * (0.025 + 0.08 * low)
        y = (0.83 - 0.15 * low + rng.uniform(-0.072, 0.072) + swell) * h
        rx = (0.045 + 0.055 * low + rng.random() * 0.065) * w
        ry = (0.035 + 0.056 * low + rng.random() * 0.038) * h
        density = (0.11 + 0.51 * low) * rng.uniform(0.56, 1)
        _cloud(storm, w * j, y, rx, ry, palette[0], density)
    plumes = Image.new("RGBA", (w, h))
    pd = ImageDraw.Draw(plumes)
    for i in range(8):
        base = 0.075 + i * 0.126 + rng.uniform(-0.046, 0.046)
        bend = sin(now * 0.57 + i * 1.7) * 0.11
        for j in range(12):
            k = (j / 12 + now * 0.068) % 1
            x = base + k * bend + rng.uniform(-0.064, 0.064) * (0.4 + k)
            y = 0.82 - k * (0.22 + 0.50 * mid) + rng.uniform(-0.057, 0.057)
            opacity = (0.075 + mid * 0.34) * sin(pi * k) * rng.uniform(0.5, 1)
            _cloud(pd, w * x, h * y, w * (0.028 + 0.062 * k), h * (0.021 + 0.071 * k), palette[1], opacity)
    mist = Image.new("RGBA", (w, h))
    md = ImageDraw.Draw(mist)
    for i in range(56):
        at = rng.random()
        amplitude = h * (0.012 + 0.065 * high)
        x = (at + now * 0.019 + 0.042 * high) % 1
        y = (0.48 + 0.19 * sin(i * 1.09) - 0.17 * mid) * h + amplitude * sin(now * 0.83 + i + high * 0.45)
        stretch = (0.034 + 0.055 * high) * w
        ink = _ink(palette[2], (0.11 + 0.60 * high) * rng.uniform(0.45, 1))
        wind = sin(i * 2.04 + now * 0.71)
        points = []
        for j in range(12):
            t = j / 11
            ripple = sin(t * tau + i * 1.37 - now * 0.97)
            points.append(
                (
                    x * w + (2 * t - 1) * stretch,
                    y + (1 - t) ** 2 * h * (0.025 + 0.055 * wind) + h * 0.014 * high * ripple,
                )
            )
        _path(points, md, ink, _stroke(unit, 0.002 + 0.012 * high))
    clouds = fog.filter(ImageFilter.GaussianBlur(unit * 0.037))
    clouds.alpha_composite(plumes.filter(ImageFilter.GaussianBlur(unit * 0.016)))
    clouds.alpha_composite(mist.filter(ImageFilter.GaussianBlur(unit * 0.003)))
    # A transient opens a wind-sheared hole. Fade its strength rather than persisting state.
    if hits:
        transmission = Image.new("L", (w, h), 255)
        cut = ImageDraw.Draw(transmission)
        decay = min(0.28, lifetime * 0.4)
        tears = sorted((strength * exp(-age / decay), axis, age) for axis, age, strength in hits)
        for force, axis, age in tears[-10:]:
            if force < 0.045:
                continue
            x = (0.17 + 0.64 * ((axis * 0.371 + seed * 0.015) % 1) + age * 0.060) * w
            y = (0.60 - 0.061 * (axis % 4) - age * 0.052) * h
            rx, ry = (0.075 + force * 0.13) * w, (0.048 + force * 0.22) * h
            cut.polygon(
                [
                    (x - rx, y + ry),
                    (x - rx * 0.39, y - ry * 0.24),
                    (x + rx, y - ry),
                    (x + rx * 0.28, y + ry * 0.34),
                ],
                fill=round(255 * (1 - 0.90 * force)),
            )
        clouds.putalpha(
            ImageChops.multiply(
                clouds.getchannel("A"), transmission.filter(ImageFilter.GaussianBlur(unit * 0.020))
            )
        )
    if (w, h) != canvas.size:
        clouds = clouds.resize(canvas.size, Image.Resampling.BICUBIC)
    canvas.alpha_composite(clouds)


def _braid(canvas, bands, hits, now, palette, seed, lifetime):
    width, height = canvas.size
    scale = min(width, height)
    phase = (seed % 193) * tau / 193
    draw = ImageDraw.Draw(canvas)
    # Wide tails and a narrow, bright centre keep each strand legible when their paths cross.
    # The strongest band is painted last, so a dominant source actually owns the occlusion.
    sections = 96
    for strand in sorted(range(3), key=lambda i: (bands[i], i)):
        level, tint = bands[strand], palette[strand]
        individual = tuple(hit for hit in hits if hit[0] % 3 == strand)
        flash = _flash(individual, min(0.16, lifetime * 0.35))
        path = []
        half_width = []
        for i in range(sections + 1):
            u = i / sections
            carrier = (u * 1.48 - now * 0.16 + 0.057 * level) * tau + phase + strand * tau / 3
            y = 0.5 + sin(carrier) * (0.145 + 0.103 * level)
            y += cos(u * tau * 2.1 + phase - now * 1.22) * 0.043
            envelope = 0.75 + 0.25 * sin(u * pi) + 0.11 * cos(carrier * 2)
            path.append((u * width, y * height))
            half_width.append(scale * (0.007 + 0.089 * level + 0.018 * flash) * envelope)
        for bandshell in range(7):
            frac = 1 - bandshell * 0.138
            left = [(x, y - r * frac) for (x, y), r in zip(path, half_width)]
            right = [(x, y + r * frac) for (x, y), r in zip(reversed(path), reversed(half_width))]
            # Draw on a usable core without a dense per-pixel gradient.
            opacity = (0.20 + 0.62 * level) * (0.30 + 0.11 * bandshell)
            draw.polygon([*left, *right], fill=_ink(tint, opacity))
        _path(path, draw, _ink(tint, 0.43 + 0.5 * level + 0.4 * flash), _stroke(scale, 0.003 + 0.007 * flash))
        bright = tuple(round(v * 0.55 + 114) for v in tint[:3]) + (tint[3],)
        for i in range(5, sections, 11):
            u = (i / sections + now * 0.19 + 0.067 * level) % 1
            idx = int(u * sections)
            x, y = path[idx]
            r = scale * (0.0022 + 0.005 * level + 0.006 * flash)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=_ink(bright, 0.28 + 0.62 * level + flash))


def draw_spectral(mode, canvas, bands, hits, now, palette, seed, lifetime):
    """Draw one spectrum scene from immutable samples at the supplied source time."""
    {
        "spectral-caustics": _caustics,
        "frequency-weather": _weather,
        "band-braid": _braid,
    }[mode](canvas, bands, hits, now, palette, seed, lifetime)

"""Analytic nodal sand and translucent stereo fabric drawn without DSP."""

from array import array
from collections import defaultdict
from functools import lru_cache
from math import cos, floor, hypot, log2, pi, sin, sqrt, tau
from random import Random

from PIL import Image, ImageDraw, ImageFilter


_GRID = 105
# Same-frequency square-plate modes exchanged across the two axes. The mode
# ladder is an artistic frequency mapping, not a calibrated mechanical plate.
_MODES = (
    (1, 2, 1),
    (1, 2, -1),
    (1, 3, 1),
    (2, 3, -1),
    (1, 4, -1),
    (3, 4, 1),
    (2, 5, -1),
    (3, 5, 1),
    (4, 5, -1),
    (4, 6, 1),
    (3, 7, -1),
    (5, 7, 1),
    (5, 8, -1),
    (6, 8, 1),
    (5, 9, 1),
    (7, 9, -1),
    (6, 10, -1),
    (8, 10, 1),
    (7, 11, -1),
    (9, 11, 1),
)


def _colour(tint, alpha, sheen=0):
    rgb = tuple(round(channel + (250 - channel) * sheen) for channel in tint[:3])
    return rgb + (round(tint[3] * min(1, max(0, alpha))),)


@lru_cache(maxsize=len(_MODES))
def _standing_mode(index):
    m, n, sign = _MODES[index]
    a = [cos(m * pi * i / (_GRID - 1)) for i in range(_GRID)]
    b = [cos(n * pi * i / (_GRID - 1)) for i in range(_GRID)]
    return array("f", (0.5 * (a[x] * b[y] + sign * b[x] * a[y]) for y in range(_GRID) for x in range(_GRID)))


def _field(pitches):
    powers = defaultdict(float)
    for frequency, strength in pitches:
        if strength <= 0 or frequency <= 0:
            continue
        pos = min(len(_MODES) - 1, max(0, (log2(frequency / 40) + 0.16) * 2.85))
        base = floor(pos)
        off = pos - base
        blend = off * off * (3 - 2 * off)
        powers[base] += strength * (1 - blend)
        if blend:
            powers[base + 1] += strength * blend
    if not powers:
        return None, 0
    energy = sum(powers.values())
    a = [0.0] * (_GRID * _GRID)
    # Add signed displacement before estimating lines at zero. Overlaying
    # separate absolute fields would leave ghost lines that should cancel.
    for mode, weight in sorted(powers.items()):
        coefficient = weight / energy
        a = [old + value * coefficient for old, value in zip(a, _standing_mode(mode))]
    return a, min(1, energy)


def _bilinear(field, x, y):
    ix, iy = min(_GRID - 2, floor(x)), min(_GRID - 2, floor(y))
    tx, ty = x - ix, y - iy
    idx = iy * _GRID + ix
    a, b, c, d = field[idx], field[idx + 1], field[idx + _GRID], field[idx + _GRID + 1]
    top, bottom = a + (b - a) * tx, c + (d - c) * tx
    return top + (bottom - top) * ty, (b - a) * (1 - ty) + (d - c) * ty, bottom - top


@lru_cache(maxsize=12)
def _grains(seed):
    rng = Random(seed)
    return tuple(
        (
            rng.uniform(0.085, 0.915),
            rng.uniform(0.085, 0.915),
            rng.uniform(0.53, 1),
            rng.uniform(0, tau),
        )
        for _ in range(2_100)
    )


def _sand(canvas, now, palette, seed, data):
    field, energy = _field(data["pitches"])
    if field is None:
        return
    w, h = canvas.size
    size = max(1, int(min(w, h) * 0.89))
    plate = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(plate)
    draw.rounded_rectangle(
        (0, 0, size - 1, size - 1),
        radius=int(size * 0.036),
        fill=(14, 20, 33, round(104 * energy)),
        outline=_colour(palette[1], 0.24 * energy),
        width=max(1, size // 280),
    )
    gold = palette[2]
    inner = max(1, round(size * 0.86))
    inset = (size - inner) // 2
    wash = Image.new("RGBA", (_GRID, _GRID))
    # Close to a node the signed displacement is small relative to its
    # local slope. This faint wash follows the same plate as the grains.
    sand_rgb = gold[:3]
    pixels = [(*sand_rgb, 0)] * (_GRID * _GRID)
    wash_alpha = gold[3] * energy * 0.29
    for y in range(1, _GRID - 1):
        for x in range(1, _GRID - 1):
            i = y * _GRID + x
            dx = (field[i + 1] - field[i - 1]) * 0.5
            dy = (field[i + _GRID] - field[i - _GRID]) * 0.5
            level = abs(field[i]) / (0.020 + hypot(dx, dy))
            opacity = round(max(0, 1 - level * 0.56) * wash_alpha)
            pixels[i] = (*sand_rgb, opacity)
    wash.putdata(pixels)
    wash = wash.filter(ImageFilter.GaussianBlur(0.32)).resize((inner, inner), Image.Resampling.BILINEAR)
    plate.alpha_composite(wash, (inset, inset))
    grain_layer = Image.new("RGBA", plate.size)
    gd = ImageDraw.Draw(grain_layer)
    domain = _GRID - 1
    max_pos = domain - 0.9
    for base_x, base_y, weight, phase in _grains(seed):
        x = (base_x + 0.019 * cos(now * 1.04 + phase)) * domain
        y = (base_y + 0.023 * sin(now * 0.92 + phase)) * domain
        # Leave enough dust off the nodes to make accumulation visible. The
        # other grains take damped, bounded steps down the local field slope.
        if weight > 0.60:
            for _ in range(4):
                value, dx, dy = _bilinear(field, x, y)
                gradient = sqrt(0.0003 + dx * dx + dy * dy)
                step = max(-5.5, min(5.5, 0.83 * value / gradient)) / gradient
                x = min(max_pos, max(0.9, x - step * dx))
                y = min(max_pos, max(0.9, y - step * dy))
            _, dx, dy = _bilinear(field, x, y)
            slip = (1.1 + 1.1 * energy) * sin(now * 2.25 + phase) / max(0.012, hypot(dx, dy))
            x = min(max_pos, max(0.9, x - dy * slip))
            y = min(max_pos, max(0.9, y + dx * slip))
        value, dx, dy = _bilinear(field, x, y)
        proximity = max(0, 1 - abs(value) / max(0.035, 2.3 * hypot(dx, dy)))
        radius = max(0.52, size * (0.0010 + 0.00165 * proximity * weight))
        tx, ty = inset + inner * x / domain, inset + inner * y / domain
        tint = gold if weight > 0.67 else palette[0]
        light = (0.07 + 0.74 * proximity) * energy * (0.59 + 0.41 * weight)
        gd.ellipse(
            (tx - radius, ty - radius, tx + radius, ty + radius),
            fill=_colour(tint, light, 0.41 * proximity * weight),
        )
    plate.alpha_composite(grain_layer)
    canvas.alpha_composite(plate, ((w - size) // 2, (h - size) // 2))


def _silk(canvas, now, palette, seed, data):
    left, right = data["left"], data["right"]
    energy = max(left, right)
    if energy <= 0:
        return
    width, balance, correlation = (data[key] for key in ("width", "balance", "correlation"))
    phase = tau * ((seed % 107) / 107)
    w, h = canvas.size
    min_size = min(w, h)
    # Treat correlation as fold coherence, width as separation and balance as
    # a shared sideways pull. Level is independent of separation.
    spread = 0.009 + 0.172 * width
    pull = 0.105 * balance
    anti = (1 - correlation) / 2
    contours, sections = 35, 74
    for side, level, tint in sorted(((-1, left, palette[0]), (1, right, palette[1])), key=lambda row: row[1]):
        if level <= 0:
            continue
        ribbon = Image.new("RGBA", canvas.size)
        draw = ImageDraw.Draw(ribbon)
        edges = []
        level = sqrt(level)
        for band in range(contours + 1):
            v = 2 * band / contours - 1
            pts = []
            for i in range(sections + 1):
                u = i / sections
                envelope = sin(pi * u) ** 0.74
                wind = tau * (u * 1.08 - 0.18 * now) + phase
                differential = side * (0.13 + 1.78 * anti) * envelope
                rise = 0.105 * sin(wind + differential)
                curl = 0.046 * sin(2 * wind + 1.58 * v + differential)
                fold = sin(wind + v * 2.7 + differential)
                x = 0.075 + 0.85 * u + pull * envelope
                x += envelope * side * width * (0.027 + 0.031 * sin(wind + 0.8 * v))
                x += 0.017 * v * envelope * cos(wind + side * width)
                y = 0.49 + envelope * (rise + curl + side * spread)
                y += envelope * v * (0.036 + 0.100 * level) * (0.84 + 0.24 * fold)
                pts.append((x * w, y * h))
            edges.append(pts)

        for band, (first, second) in enumerate(zip(edges, edges[1:])):
            v = band / contours
            fold = 0.5 + 0.5 * cos(v * 3 * tau - now * 0.48 + side * (0.25 + anti))
            sheen = fold**5
            # A soft edge and moving raking light read as woven fabric instead
            # of an opaque extrusion or a display of waveforms.
            fade = sin(pi * (band + 0.5) / contours) ** 0.7
            opacity = level * fade * (0.24 + 0.43 * sheen)
            draw.polygon([*first, *reversed(second)], fill=_colour(tint, opacity, 0.62 * sheen))
        for index in (0, contours // 5, 2 * contours // 5, 3 * contours // 5, contours):
            draw.line(
                edges[index],
                fill=_colour(tint, level * (0.48 if index in (0, contours) else 0.22), 0.50),
                width=max(1, round(min_size * 0.0018)),
            )
        canvas.alpha_composite(ribbon)


def draw_fields(mode, canvas, now, palette, seed, data):
    """Render source-aligned display controls supplied by the owning layer."""
    {"standing-wave-sand": _sand, "stereo-silk": _silk}[mode](canvas, now, palette, seed, data)

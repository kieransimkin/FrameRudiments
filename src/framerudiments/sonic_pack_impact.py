"""Artwork treatments with deterministic envelopes on the source clock."""

from math import ceil, hypot, sin, tau
from random import Random

from PIL import Image, ImageChops, ImageDraw

IMPACT_MODES = ("spectral-caustics-artwork", "chromatic-shatter", "drop-iris")


def _ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _colour(palette, index):
    return tuple(palette[index % len(palette)][:3])


def _caustics(plate, seconds, bands, palette, seed, controls, pulse):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    amount, density = controls["amount"], controls["density"]
    low, mid, high = bands
    t = seconds * (0.65 + 2.8 * controls["speed"])
    phase = tau * ((seed % 997) / 997 + controls["phase"])
    ix = np.arange(w, dtype=np.float32)[None, :]
    x = ix / unit
    rate = 7 + 11 * density
    reach = unit * amount * (.004 + .035 * low + .025 * pulse)
    src = np.asarray(plate.convert("RGBa"))
    packed = np.empty_like(src)
    warm = np.array(_colour(palette, 0), dtype=np.float32) / 255
    cool = np.array(_colour(palette, 1), dtype=np.float32) / 255
    # Row batches bound scratch allocation, without restricting image size or
    # changing spatial coordinates, the sampling kernel or the effect's reach.
    for top in range(0, h, 64):
        bottom = min(top + 64, h)
        iy = np.arange(top, bottom, dtype=np.float32)[:, None]
        y = iy / unit
        a = rate * (x + .40 * y) + t + phase + 1.25 * np.sin(y * 6.5 - t * .81)
        b = rate * (y - .33 * x) - t * 1.3 - phase + 1.38 * np.cos(x * 6.9 + t)
        dx = np.sin(a) + .45 * np.sin(b + a * .73)
        dy = np.sin(b) - .36 * np.sin(a - b * .66)
        sx = np.clip(ix + reach * dx, 0, w - 1)
        sy = np.clip(iy + reach * dy, 0, h - 1)
        x0, y0 = sx.astype(np.intp), sy.astype(np.intp)
        x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
        u = (sx - x0.astype(np.float32))[..., None]
        v = (sy - y0.astype(np.float32))[..., None]
        mixed = ((src[y0, x0] * (1-u) + src[y0, x1] * u) * (1-v)
                 + (src[y1, x0] * (1-u) + src[y1, x1] * u) * v)
        ridge = np.exp(-np.square((np.sin(a) + np.sin(b)) / (.15 + .21 * low)))
        cross = np.exp(-np.square((np.cos(a + b * .7) + np.sin(b - a * .6)) / .24))
        glitter = (.5 + .5 * np.cos(a * 1.8 + b * 8 - t * 3.3)) ** 9
        illumination = ridge * (.20 + .3 * low + .36 * pulse) + cross * (.09 + .18 * mid)
        shimmer = high * glitter * (.13 + .33 * ridge)
        light = np.clip(amount * (illumination[..., None] * warm + shimmer[..., None] * cool), 0, 1)
        mixed[..., :3] += (mixed[..., 3:] - mixed[..., :3]) * light
        packed[top:bottom] = np.rint(np.clip(mixed, 0, 255)).astype(np.uint8)
    return Image.frombytes("RGBa", plate.size, packed.tobytes()).convert("RGBA")


def _shard_polygons(w, h, density, phase, rng):
    n = 2 + round(density * 4)
    cx = w * (.48 + .12 * sin(tau * phase))
    cy = h * (.51 - .13 * sin(tau * (phase + .18)))
    stops = []
    starts = ((0, 0), (w, 0), (w, h), (0, h))
    for j, (ax, ay) in enumerate(starts):
        bx, by = starts[(j + 1) % 4]
        for i in range(n):
            t = (i + rng.uniform(-.32, .32)) / n if i else 0
            stops.append((ax + (bx - ax) * t, ay + (by - ay) * t))
    inner = []
    for x, y in stops:
        t = rng.uniform(.28, .58)
        inner.append((cx + (x - cx) * t, cy + (y - cy) * t))
    for i, point in enumerate(stops):
        j = (i + 1) % len(stops)
        yield ((cx, cy), inner[i], inner[j]), cx, cy
        yield (inner[i], point, stops[j], inner[j]), cx, cy


def _shatter(plate, bands, palette, seed, controls, fracture):
    w, h = plate.size
    unit = min(w, h)
    rng = Random(seed)
    tint = _colour(palette, 1)
    abyss = Image.new("RGBA", plate.size, (*tuple(c // 10 for c in tint), 255))
    result = Image.blend(plate, abyss, .65 * fracture)
    result.putalpha(plate.getchannel("A"))
    for i, (poly, cx, cy) in enumerate(_shard_polygons(w, h, controls["density"], controls["phase"], rng)):
        mx = sum(p[0] for p in poly) / len(poly)
        my = sum(p[1] for p in poly) / len(poly)
        length = max(1, hypot(mx - cx, my - cy))
        reach = unit * rng.uniform(.057, .22) * fracture
        dx = round((mx - cx) * reach / length)
        dy = round((my - cy) * reach / length)
        left, top = max(0, int(min(p[0] for p in poly))), max(0, int(min(p[1] for p in poly)))
        right, bottom = min(w, ceil(max(p[0] for p in poly)) + 1), min(h, ceil(max(p[1] for p in poly)) + 1)
        size = (right - left, bottom - top)
        if min(size) < 1:
            continue
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).polygon([(x-left, y-top) for x, y in poly], fill=255)
        shard = plate.crop((left, top, right, bottom))
        alpha = ImageChops.multiply(shard.getchannel("A"), mask)
        colour = _colour(palette, i)
        tinted = Image.blend(shard, Image.new("RGBA", size, (*colour, 255)), .19 * fracture)
        tinted.putalpha(alpha)
        shift = round(unit * (.006 + .028 * bands[2]) * fracture)
        if shift:
            ghost = Image.new("RGBA", size, (*colour, 255))
            ghost.putalpha(alpha.point([round(v * .50 * fracture) for v in range(256)]))
            result.alpha_composite(ghost, (left + dx + shift, top + dy - shift))
        result.alpha_composite(tinted, (left + dx, top + dy))
    return result


def _iris(plate, palette, seed, controls, closure):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    x = (np.arange(w, dtype=np.float32)[None, :] + .5 - w * .5) / unit
    y = (np.arange(h, dtype=np.float32)[:, None] + .5 - h * .5) / unit
    r = np.hypot(x, y)
    angle = np.arctan2(y, x) + tau * (controls["phase"] + (seed % 113) / 113)
    blades = 5 + round(6 * controls["density"])
    swirl = angle + .62 * r / (r + .16)
    aperture = (1 - closure) * (hypot(w, h) / (1.8 * unit) + .05) + closure * .025
    edge = r - aperture * (1 + .10 * np.cos(blades * swirl))
    cover = np.clip(edge * unit * .85 + .5, 0, 1)
    seam = np.exp(-np.square(np.sin(blades * swirl * .5) / .085))
    brushed = (.5 + .5 * np.cos(r * 215 + blades * swirl)) * .032
    bevel = np.exp(-np.square(edge / .014)) * cover
    base = np.asarray(plate, dtype=np.float32) / 255
    dark = np.array(_colour(palette, 0), dtype=np.float32) / 255
    rim = np.array(_colour(palette, 1), dtype=np.float32) / 255
    metal = (.095 + brushed + .12 * seam)[..., None] * dark + .75 * bevel[..., None] * rim
    strength = (cover * controls["amount"])[..., None]
    base[..., :3] = base[..., :3] * (1-strength) + metal * strength
    return Image.fromarray(np.rint(np.clip(base, 0, 1) * 255).astype(np.uint8))


def render_impact(mode, size, plate, seconds, beat, bands, palette, seed, controls, timing):
    """Treat a lower composite crop; return unchanged RGBA at neutral endpoints."""
    if plate.size != size:
        raise ValueError("Impact artwork must match the requested size")
    if mode not in IMPACT_MODES:
        raise ValueError(f"Unknown impact renderer: {mode}")
    amount = controls["amount"]
    if amount <= 0:
        return plate
    phase, p, strength = ("off", 0, 0) if timing is None else (
        timing["phase"], timing["progress"], timing["strength"]
    )
    if mode == "spectral-caustics-artwork":
        attack = .18 * _ease(p) if phase == "lead" else (1 - _ease(p)) if phase == "tail" else 1
        # Source or continuous beat selects the wave phase along with seconds.
        return _caustics(plate, seconds + .06 * beat, bands, palette, seed, controls, strength * attack)
    if mode == "chromatic-shatter":
        pulse = {"off": 0, "lead": .26 * _ease(p), "impact": 1, "tail": (1 - _ease(p)) ** 1.2, "rejoin": 0}[phase]
        if phase == "tail" and timing.get("locked_rejoin"):
            pulse = .38 + .62 * pulse
        fracture = amount * strength * pulse
        return _shatter(plate, bands, palette, seed, controls, fracture) if fracture > 0 else plate
    # Close through the first half of the lead, hold, then retract so the
    # actual hit frame shows an entirely open aperture.
    closure = _ease(p / .52) * (1 - _ease((p - .83) / .17)) if phase == "lead" else 0
    return _iris(plate, palette, seed, controls, closure * strength) if closure > 0 and strength > 0 else plate

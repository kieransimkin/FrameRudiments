"""Artwork treatments with deterministic envelopes on the source clock."""

from math import ceil, cos, hypot, sin, tau
from random import Random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .sonic_artwork_encores import ENCORE_MODES, render_encore
from .sonic_artwork_studio import STUDIO_MODES, render_studio

IMPACT_MODES = (
    "spectral-caustics-artwork", "chromatic-shatter", "drop-iris", "light-relay", "accordion-fold",
    "orbital-squeeze", "relief-stamp", "darkroom-sweep", "prismatic-outline", "chromatic-refocus", "stained-glass", "contour-ink",
    "mirror-cascade", "photon-weave", "turbine-glass", "rain-glass", "risograph-bloom",
    "elastic-tiles", "orbit-imprints", "louver-flip", "pendulum-lens", "frost-bloom", "holographic-foil",
    "signal-stitches", "aurora-cutout", "gobo-orbit", "paper-shadow-stack", "collage-peel", "ink-drift",
    "tidal-mirror", "prism-current", "radial-punch", "tape-splice", "wire-relief", "facet-mosaic",
    "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts",
) + ENCORE_MODES + STUDIO_MODES


GRID_REJOIN_IMPACT_MODES = frozenset({"chromatic-shatter", "tape-splice"})

PULSE_IMPACT_MODES = frozenset({"turbine-glass", "elastic-tiles", "orbit-imprints", "louver-flip",
                                 "pendulum-lens", "holographic-foil", "aurora-cutout",
                                 "gobo-orbit", "paper-shadow-stack", "collage-peel", "ink-drift",
                                 "tidal-mirror", "prism-current", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse",
                                 "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print",
                                 "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts"}) | frozenset(ENCORE_MODES + STUDIO_MODES)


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


def _light_relay(plate, palette, controls, bands, phase, progress, strength):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    angle = tau * controls["phase"]
    nx, ny = cos(angle), sin(angle)
    extent = (abs(nx) * w + abs(ny) * h) / (2 * unit) + .15
    centre = {"lead": -extent * (1 - progress), "impact": 0., "tail": extent * progress}[phase]
    width = .025 + .09 * controls["density"] + .03 * bands[0]
    x = (np.arange(w, dtype=np.float32)[None, :] + .5 - w / 2) / unit
    result = np.array(plate)
    hue = [np.asarray(_colour(palette, i), dtype=np.float32) for i in range(3)]
    taper = {"lead": min(1., progress * 4), "impact": 1., "tail": min(1., (1 - progress) * 4)}[phase]
    light_amount = controls["amount"] * strength * taper
    # Evaluate the projected beam in row bands to keep temporaries local even
    # on a large plate. Phase turns the sweep without changing the hit time.
    for top in range(0, h, 64):
        bottom = min(top + 64, h)
        y = (np.arange(top, bottom, dtype=np.float32)[:, None] + .5 - h / 2) / unit
        d = (x * nx + y * ny - centre) / width
        along = y * nx - x * ny
        edge = np.exp(-np.square((d - 1.6) * 2.8))
        glow = np.exp(-d**2 * .32)
        filament = np.exp(-np.square(d * 3.8))
        streak = (.5 + .5 * np.cos(along * 72)) ** 6
        tint = (glow[..., None] * hue[0] * .33 + edge[..., None] * hue[1] * .21
                + filament[..., None] * hue[2] * (.48 + .36 * bands[2] * streak[..., None]))
        rgb = result[top:bottom, :, :3].astype(np.float32)
        result[top:bottom, :, :3] = np.rint(rgb + (255 - rgb) * np.clip(tint * (light_amount / 255), 0, 1)).astype(np.uint8)
    return Image.fromarray(result)


def _accordion_fold(plate, palette, controls, bands, depth):
    w, h = plate.size
    slats = min(w, 5 + round(controls["density"] * 15))
    dark = Image.new("RGBA", plate.size, (*tuple(v // 10 for v in _colour(palette, 0)), 255))
    result = Image.blend(plate, dark, .68 * depth)
    result.putalpha(plate.getchannel("A"))
    shear = min(w, h) * depth * (.08 + .1 * controls["speed"])
    rhythm = tau * controls["phase"]
    for i in range(slats):
        x0, x1 = w * i // slats, w * (i + 1) // slats
        strip = plate.crop((x0, 0, x1, h))
        slat_w = x1 - x0
        fold_axis = (-1) ** i
        tilt = (.76 + .24 * cos(rhythm + tau * i / slats)) * depth
        narrow = max(1, round(slat_w * (1 - .82 * tilt)))
        offset = (slat_w - narrow) // 2
        skew = fold_axis * shear * tilt
        # Inverse affine mapping keeps each slat tied to its own source pixels.
        mapped = strip.transform(
            (narrow, h), Image.Transform.AFFINE,
            (slat_w / narrow, 0., 0., skew / narrow, 1., -skew / 2),
            resample=Image.Resampling.BICUBIC,
        )
        tint = _colour(palette, 1 if i % 2 else 0)
        lit = Image.blend(mapped, Image.new("RGBA", mapped.size, (*tint, 255)), tilt * (.15 + .2 * bands[2]))
        lit.putalpha(mapped.getchannel("A"))
        result.alpha_composite(lit, (x0 + offset, 0))
    return result


def _orbital_squeeze(plate, palette, controls, bands, depth):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    side = tau * controls["phase"]
    cx, cy = (w - 1) / 2 + .12 * unit * cos(side), (h - 1) / 2 + .12 * unit * sin(side)
    radii = .24 + .17 * controls["density"]
    spin = .28 + 1.10 * controls["speed"]
    inner = .13 + .10 * bands[0]
    src = np.asarray(plate.convert("RGBa"))
    out = np.empty_like(src)
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / unit
    rim = np.asarray(_colour(palette, 0), dtype=np.float32) / 255
    reflection = np.asarray(_colour(palette, 1), dtype=np.float32) / 255
    for top in range(0, h, 64):
        bottom = min(top+64, h)
        y = (np.arange(top, bottom, dtype=np.float32)[:, None] - cy) / unit
        r = np.hypot(x, y)
        field = np.exp(-np.square(r / radii))
        angle = depth * spin * field
        c, s = np.cos(angle), np.sin(angle)
        pull = 1 + depth * (1.7 + bands[0]) * field
        px = np.clip(cx + unit * (x * c - y * s) * pull, 0, w-1)
        py = np.clip(cy + unit * (x * s + y * c) * pull, 0, h-1)
        i, j = px.astype(np.intp), py.astype(np.intp)
        u, v = (px-i.astype(np.float32))[..., None], (py-j.astype(np.float32))[..., None]
        i1, j1 = np.minimum(i+1, w-1), np.minimum(j+1, h-1)
        sample = ((src[j, i] * (1-u) + src[j, i1] * u) * (1-v)
                  + (src[j1, i] * (1-u) + src[j1, i1] * u) * v)
        specular = (.6 + .4 * np.cos(np.arctan2(y, x) * 2 - side)) * (.70 + .3 * bands[2])
        ring = np.exp(-np.square((r - radii) / .032)) * specular
        echo = np.exp(-np.square((r - radii + .051) / .018)) * .45
        shade = 1 - depth * (.24 * field + .38 * np.exp(-np.square(r / inner)))
        sample[..., :3] *= shade[..., None]
        sample[..., :3] += ((sample[..., 3:] - sample[..., :3]) * depth
                            * (ring[..., None] * rim * .73 + echo[..., None] * reflection))
        out[top:bottom] = np.rint(np.clip(sample, 0, 255)).astype(np.uint8)
    return Image.frombytes("RGBa", plate.size, out.tobytes()).convert("RGBA")


def _relief_stamp(plate, palette, controls, bands, depth):
    import numpy as np

    w, h = plate.size
    light_angle = tau * controls["phase"]
    distance = max(1, round(min(w, h) * (.006 + .018 * controls["density"])))
    # Treat alpha-weighted luma as height, without letting hidden RGB etch a
    # border into otherwise transparent source pixels.
    luma = ImageChops.multiply(plate.convert("L"), plate.getchannel("A"))
    height = np.asarray(luma.filter(ImageFilter.BoxBlur(max(1, distance // 2))))
    result = np.array(plate)
    gold = np.array(_colour(palette, 0), dtype=np.float32)
    shadow = np.array(_colour(palette, 1), dtype=np.float32)
    x = np.arange(w)
    left, right = np.maximum(x-distance, 0), np.minimum(x+distance, w-1)
    for top in range(0, h, 64):
        bottom = min(top+64, h)
        y = np.arange(top, bottom)
        t, b = np.maximum(y-distance, 0), np.minimum(y+distance, h-1)
        dx = height[y[:, None], right].astype(np.float32) - height[y[:, None], left]
        dy = height[b[:, None], x].astype(np.float32) - height[t[:, None], x]
        relief = np.tanh((dx * cos(light_angle) + dy * sin(light_angle)) / (25 + 40 * controls["speed"]))
        flash = np.clip(relief, 0, 1) * (.38 + .24 * bands[2])
        pit = np.clip(-relief, 0, 1) * .62
        engrave = (.5 + .5 * np.cos(x[None, :] * 1.45 + y[:, None] * 2.08)) * .036
        rgb = result[top:bottom, :, :3].astype(np.float32)
        # Preserve the design's tonal contrast below the pressed metal light.
        softer = (.095 + height[top:bottom].astype(np.float32) / 570)[..., None] * gold
        grade = rgb * .52 + softer * .48
        grade = grade * (1 - pit[..., None] - engrave[..., None]) + shadow * pit[..., None] * .32
        grade += (255 - grade) * flash[..., None] * (gold / 255)
        result[top:bottom, :, :3] = np.rint(np.clip(rgb * (1-depth) + grade * depth, 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _darkroom_sweep(plate, palette, controls, bands, reveal, strength):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    angle = tau * controls["phase"]
    nx, ny = cos(angle), sin(angle)
    extent = (abs(nx) * w + abs(ny) * h) / (2 * unit) + .25
    width = .065 + .04 * bands[0]
    x = (np.arange(w, dtype=np.float32)[None, :] + .5 - w / 2) / unit
    result = np.array(plate)
    ink, dye, edge = [np.asarray(_colour(palette, i), dtype=np.float32) / 255 for i in range(3)]
    for top in range(0, h, 64):
        bottom = min(top + 64, h)
        y = (np.arange(top, bottom, dtype=np.float32)[:, None] + .5 - h / 2) / unit
        along = nx * x + ny * y
        across = -ny * x + nx * y
        ripple = (.018 + .075 * controls["density"]) * np.sin(across * (9 + 16 * controls["speed"]))
        head = (along + ripple - (2 * reveal - 1) * extent) / width
        grade_mix = np.clip(.5 - head, 0, 1)[..., None] * strength
        rgb = result[top:bottom, :, :3].astype(np.float32) / 255
        luminance = rgb @ np.array((.2126, .7152, .0722), dtype=np.float32)
        inverted = (1 - luminance)[..., None]
        paper = .055 * dye + .82 * inverted**1.32 * ink + .17 * (1 - rgb)
        # Thin light leak travels with the wet edge and disappears at both ends.
        leak = (np.exp(-head**2 * 1.7) * (.19 + .22 * bands[2]) * strength)[..., None]
        mix = rgb + (paper - rgb) * grade_mix
        mix += (1 - mix) * leak * edge
        result[top:bottom, :, :3] = np.rint(np.clip(mix, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(result)


def _prismatic_outline(plate, palette, controls, bands, strength):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    px = np.arange(w)
    width = max(1, round(unit * (.004 + .014 * controls["density"])))
    spacing = unit * (.015 + .037 * controls["speed"] + .022 * bands[0]) * strength
    field = ImageChops.multiply(plate.convert("L"), plate.getchannel("A"))
    luma = np.asarray(field.filter(ImageFilter.BoxBlur(width // 2)))
    angle = tau * controls["phase"]
    offsets = tuple((round(spacing * cos(angle + k*tau/3)), round(spacing * sin(angle + k*tau/3)))
                    for k in range(3))
    colours = np.asarray([_colour(palette, k) for k in range(3)], dtype=np.float32)
    result = np.array(plate)
    for top in range(0, h, 64):
        bottom = min(top + 64, h)
        py = np.arange(top, bottom)
        highlights = np.zeros((bottom-top, w, 3), np.float32)
        for k, (dx, dy) in enumerate(offsets):
            x = np.clip(px - dx, 0, w-1)
            y = py - dy
            a, b = np.clip(x-width, 0, w-1), np.clip(x+width, 0, w-1)
            u, v = np.clip(y-width, 0, h-1), np.clip(y+width, 0, h-1)
            mids = np.clip(y, 0, h-1)
            gx = luma[mids[:, None], b].astype(np.float32) - luma[mids[:, None], a]
            gy = luma[v[:, None], x].astype(np.float32) - luma[u[:, None], x]
            relief = np.clip(np.hypot(gx, gy) / (48 - 22 * bands[2]), 0, 1)
            highlights += colours[k] * relief[..., None]
        glow = np.clip(highlights / 255, 0, 1) * strength
        rgb = result[top:bottom, :, :3].astype(np.float32) * (1 - .68 * strength)
        result[top:bottom, :, :3] = np.rint(np.clip(rgb + (255-rgb) * glow, 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _border_extended_plane(plane, scale, ox, oy):
    """Avoid hard rectangles where independently shifted lens planes meet the frame edge."""
    w, h = plane.size
    left, top = max(0, ceil(-ox) + 3), max(0, ceil(-oy) + 3)
    right = max(0, ceil(scale*w + ox - w) + 3)
    bottom = max(0, ceil(scale*h + oy - h) + 3)
    padded = Image.new("L", (left+w+right, top+h+bottom))
    padded.paste(plane, (left, top))
    if left:
        padded.paste(plane.crop((0, 0, 1, h)).resize((left, h)), (0, top))
    if right:
        padded.paste(plane.crop((w-1, 0, w, h)).resize((right, h)), (left+w, top))
    if top:
        padded.paste(padded.crop((0, top, padded.width, top+1)).resize((padded.width, top)), (0, 0))
    if bottom:
        end = top+h
        padded.paste(padded.crop((0, end-1, padded.width, end)).resize((padded.width, bottom)), (0, end))
    return padded.transform((w, h), Image.Transform.AFFINE,
                            (scale, 0, ox+left, 0, scale, oy+top), Image.Resampling.BICUBIC)


def _chromatic_refocus(plate, controls, bands, depth):
    w, h = plate.size
    unit = min(w, h)
    angle = tau * controls["phase"]
    nx, ny = cos(angle), sin(angle)
    cx, cy = (w - 1) / 2 + .13 * unit * nx, (h - 1) / 2 + .13 * unit * ny
    travel = unit * depth * (.036 + .085 * controls["speed"] + .04 * bands[0])
    radial = depth * (.075 + .26 * controls["density"])
    radius = unit * depth * (.004 + .022 * controls["density"] + .004 * bands[2])
    # A separate focal plane for each full colour channel. Luma bleed makes
    # the split readable even when the original art is mostly monochromatic.
    alpha = plate.getchannel("A")
    luma = plate.convert("L")
    channels = plate.convert("RGB").split()
    shifted = []
    for sign, channel in zip((-1, 0, 1), channels, strict=True):
        scale = 1 + sign * radial
        coated = Image.blend(channel, luma, (.25 if sign else .12) * depth)
        premul = ImageChops.multiply(coated, alpha)
        if sign:
            premul = _border_extended_plane(premul, scale, (1-scale)*cx - sign*travel*nx,
                                           (1-scale)*cy - sign*travel*ny)
        glow = premul.filter(ImageFilter.GaussianBlur(radius * (1 if sign else .3)))
        # The soft fringe keeps all three planes legible while the centre
        # channel retains a sharp registration reference.
        projected = Image.blend(premul, glow, .61 if sign else .22)
        shifted.append(Image.blend(channel, projected, min(1., depth * 1.25)))
    return Image.merge("RGBA", (*shifted, alpha))


def _stained_glass(plate, palette, seed, controls, bands, depth):
    w, h = plate.size
    unit = min(w, h)
    cell = unit / (6 + 14 * controls["density"])
    cols, rows = max(1, round(w / cell)), max(1, round(h / cell))
    rng = Random(seed)
    vertices = [
        [
            (w * (x + (rng.uniform(-.27, .27) if 0 < x < cols else 0)) / cols,
             h * (y + (rng.uniform(-.27, .27) if 0 < y < rows else 0)) / rows)
            for x in range(cols + 1)
        ]
        for y in range(rows + 1)
    ]
    stained = Image.new("RGBA", plate.size)
    pen = ImageDraw.Draw(stained)
    source = plate.load()
    grout = tuple(value // 10 for value in _colour(palette, 2))
    accent = 0.28 + .19 * controls["speed"] + .12 * bands[2]
    for y in range(rows):
        for x in range(cols):
            a, b = vertices[y][x:x+2]
            d, c = vertices[y+1][x:x+2]
            split = ((a, b, c), (a, c, d)) if rng.random() < .5 else ((a, b, d), (b, c, d))
            for index, triangle in enumerate(split):
                cx = sum(vertex[0] for vertex in triangle) / 3
                cy = sum(vertex[1] for vertex in triangle) / 3
                sx, sy = min(w-1, round(cx)), min(h-1, round(cy))
                src = source[sx, sy]
                hue = _colour(palette, x + 2*y + index + int(controls["phase"] * len(palette)))
                light = .28 + .72 * (sum(src[:3]) / 765) ** .65
                tint = tuple(round(s * (1-accent) + c * light * accent) for s, c in zip(src[:3], hue, strict=True))
                pen.polygon(triangle, fill=(*tint, 255), outline=(*grout, 255), width=max(1, round(cell * .055)))
    stained.putalpha(plate.getchannel("A"))
    return Image.blend(plate, stained, depth)


def _contour_ink(plate, palette, seed, controls, bands, depth):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    blur = .5 + unit * (.002 + .009 * (1-controls["density"]))
    luma = np.asarray(ImageChops.multiply(plate.convert("L"), plate.getchannel("A"))
                      .filter(ImageFilter.GaussianBlur(blur)))
    ink = np.asarray(palette, dtype=np.float32) / 255
    levels = 3 + round(9 * controls["density"])
    line_width = .025 + .10 * bands[2]
    sweep = tau * (controls["phase"] + (seed % 199) / 199)
    x = np.arange(w, dtype=np.float32)[None, :] / unit
    result = np.array(plate)
    for top in range(0, h, 64):
        bottom = min(top + 64, h)
        y = np.arange(top, bottom, dtype=np.float32)[:, None] / unit
        # Contrast classes follow the live image. A small keyed engraving
        # field catches broad flat areas without overriding their outline.
        waviness = np.sin((x * .7 + y) * (14 + 22 * controls["speed"]) + sweep)
        heights = np.clip((luma[top:bottom].astype(np.float32)/255) ** (.73 - .22*bands[0])
                          + waviness * (.019 + .017*bands[1]), 0, .99999)
        steps = heights * levels
        level = steps.astype(np.intp)
        coordinate = level * (len(ink)-1) / max(1, levels-1)
        lo = coordinate.astype(np.intp)
        mix = (coordinate-lo)[..., None]
        paints = (ink[lo] * (1-mix) + ink[np.minimum(lo+1, len(ink)-1)] * mix)
        local = steps - level
        edges = np.exp(-np.square(np.minimum(local, 1-local) / line_width))
        shade = .86 + .14 * local
        paints *= (shade - .32 * edges)[..., None]
        rgb = result[top:bottom, :, :3].astype(np.float32)
        result[top:bottom, :, :3] = np.rint(np.clip((1-depth)*rgb + depth*255*paints, 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _sample_artwork(source, sx, sy):
    """Bilinear sampling in premultiplied colour; no hidden transparent RGB."""
    import numpy as np

    h, w = source.shape[:2]
    sx, sy = np.clip(sx, 0, w-1), np.clip(sy, 0, h-1)
    ix, iy = sx.astype(np.intp), sy.astype(np.intp)
    jx, jy = np.minimum(ix+1, w-1), np.minimum(iy+1, h-1)
    fx, fy = (sx-ix).astype(np.float32)[..., None], (sy-iy).astype(np.float32)[..., None]
    top = source[iy, ix] * (1-fx) + source[iy, jx] * fx
    bottom = source[jy, ix] * (1-fx) + source[jy, jx] * fx
    return top * (1-fy) + bottom * fy


def _mirror_cascade(u, v, bands, controls, depth):
    """Fold a tilted strip field back on itself, with a glint at its hinges."""
    spacing = 1 / (3 + 12*controls["density"])
    slide = depth * (.18 + .51*controls["speed"] + .22*bands[0])
    q = (u + slide*v) / spacing
    repeat = q % 2
    folded = 1 - abs(repeat-1)
    # Gather several repetitions from a single moving strip of the live plate.
    mirrored = (folded-.5) * spacing * (2.4 + 2.2*bands[1])
    su = u + (mirrored-u) * depth
    sv = v + (folded-.5) * depth * spacing * (.65 + .8*bands[1])
    seam = (1 - (1 - abs(2*folded-1)) ** .22) ** 3
    return su, sv, seam * (.11 + .37*bands[2]), 0


def _photon_weave(u, v, bands, controls, depth):
    """Sample crossing artwork ribbons; alternate which strand is on top."""
    import numpy as np

    spacing = 1 / (7 + 18*controls["density"])
    bend = spacing * (.2 + .60*controls["speed"] + .5*bands[0])
    row = (v + bend*np.sin(tau*u*1.3)) / spacing
    col = (u + bend*np.sin(tau*v*1.3)) / spacing
    ry, cx = row % 1 - .5, col % 1 - .5
    warp_upper = (np.floor(row) + np.floor(col)) % 2 == 0
    # Soften the edges of each ribbon into the strand beneath instead of
    # snapping the donor address at a cell boundary.
    warp = np.clip((.5-abs(cx)) * 9, 0, 1)
    weft = np.clip((.5-abs(ry)) * 9, 0, 1)
    over = np.where(warp_upper, warp, 1-weft)
    su = u + (ry * spacing * 1.9 * (1-over) - cx * spacing * over) * depth
    sv = v + (cx * spacing * 1.9 * over - ry * spacing * (1-over)) * depth
    shine = np.where(warp_upper, (1-2*abs(cx))**4, (1-2*abs(ry))**4)
    return su, sv, (.09 + .33*bands[2]) * shine, np.where(warp_upper, 0, 2)


def _woven_artwork(mode, plate, palette, seed, bands, controls, depth):
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    angle = tau * controls["phase"]
    ca, sa = cos(angle), sin(angle)
    # A keyed shift leaves the repeat stable under holds, seeks and reseeding.
    rng = Random(seed)
    du, dv = rng.uniform(-.12, .12), rng.uniform(-.12, .12)
    mx, my = (w-1)/2, (h-1)/2
    x = (np.arange(w, dtype=np.float32)[None, :]-mx) / unit
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    accents = np.asarray(palette, dtype=np.float32)[:, :3]
    field = _mirror_cascade if mode == "mirror-cascade" else _photon_weave
    for top in range(0, h, 64):
        bottom = min(top+64, h)
        y = (np.arange(top, bottom, dtype=np.float32)[:, None]-my) / unit
        u, v = x*ca+y*sa+du, -x*sa+y*ca+dv
        su, sv, glint, tint = field(u, v, bands, controls, depth)
        sx = ((su-du)*ca-(sv-dv)*sa)*unit+mx
        sy = ((su-du)*sa+(sv-dv)*ca)*unit+my
        sample = _sample_artwork(source, sx, sy)
        rgb = result[top:bottom, :, :3]
        opacity = sample[..., 3:4] / 255
        # Where the displaced plate is transparent, keep the original pixel.
        # The original footage's silhouette and straight alpha never move.
        donor = sample[..., :3] + rgb * (1-opacity)
        light = (glint * opacity[..., 0])[..., None]
        treated = donor * (1-light) + accents[tint] * light
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _turbine_glass(plate, palette, seed, bands, controls, depth, pulse_phase):
    """Curved refractive blades advance exactly one cell per musical cycle."""
    import numpy as np

    w, h = plate.size
    scale = min(w, h)
    mx, my = (w-1)/2, (h-1)/2
    blades = 4 + round(11 * controls["density"])
    # The centre stays pinned. Twist and the cell root follow the same clock.
    root = controls["phase"] * blades + (seed % 317)/317 - pulse_phase
    curl = 1.0 + 2.2 * controls["speed"] + 1.1 * bands[0]
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    colours = np.asarray(palette, dtype=np.float32)[:, :3]
    x = (np.arange(w, dtype=np.float32)[None, :]-mx) / scale
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = (np.arange(start, end, dtype=np.float32)[:, None]-my) / scale
        radius = np.hypot(x, y)
        theta = np.arctan2(y, x)
        cell = tau * (theta * blades / tau + radius * curl + root)
        wave = np.sin(cell)
        edge = ((1 + np.cos(cell)) * .5) ** 11
        # Warp broad blades on the low band, with fine pale edges on highs.
        twist = depth * (radius / (.08 + radius)) * (.06 + .26*controls["speed"] + .14*bands[0])
        angle = theta + twist * (.58 + wave)
        r = radius * (1 + depth * (.07 + .16*bands[1]) * wave)
        sample = _sample_artwork(source, mx + r*np.cos(angle)*scale, my + r*np.sin(angle)*scale)
        opacity = sample[..., 3:4] / 255
        rgb = result[start:end, :, :3]
        donor = sample[..., :3] + rgb * (1-opacity)
        shade = (.13 * (1-wave) + edge * (.32 + .37*bands[2]))[..., None] * opacity
        accent = colours[0] + (colours[2]-colours[0]) * np.clip(radius[..., None], 0, 1)
        treated = donor + (accent-donor)*shade
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _rain_glass(plate, palette, seed, bands, controls, depth):
    """A seeded array of discrete water lenses over the current picture."""
    import numpy as np

    w, h = plate.size
    cell = min(w, h) / (6 + 17 * controls["density"])
    rng = Random(seed)
    # A guard column/row provides fixed, complete cells at the crop edges.
    shape = (ceil(h/cell)+1, ceil(w/cell)+1)
    jitter_x, jitter_y, radius = (
        np.asarray([rng.uniform(lo, hi) for _ in range(shape[0]*shape[1])],
                   dtype=np.float32).reshape(shape)
        for lo, hi in ((-.11, .11), (-.11, .11), (.24, .36))
    )
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    x = np.arange(w, dtype=np.float32)[None, :]
    col = (x / cell).astype(np.intp)
    angle = tau * controls["phase"] + .87
    hx, hy = cos(angle), sin(angle)
    tint = np.asarray(palette[0][:3], dtype=np.float32)
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = np.arange(start, end, dtype=np.float32)[:, None]
        row = (y / cell).astype(np.intp)
        dx = x/cell - col - .5 - jitter_x[row, col]
        dy = y/cell - row - .5 - jitter_y[row, col]
        radii = radius[row, col] * (.91 + .13 * bands[1])
        q = np.hypot(dx, dy) / radii
        lip = np.clip((1-q) * 14, 0, 1)
        bend = lip * np.maximum(0, 1-q*q) * (1.2 + 2.8 * controls["speed"] + .82 * bands[0])
        sample = _sample_artwork(source, x-dx*cell*bend, y-dy*cell*bend)
        opacity = sample[..., 3:4] / 255
        rgb = result[start:end, :, :3]
        donor = sample[..., :3] + rgb * (1-opacity)
        rim = np.exp(-((q-.82)/.12)**2) * lip
        gleam = np.clip((hx*dx + hy*dy)/radii, 0, 1)**2
        light = (rim * gleam * (.32 + .56 * bands[2]))[..., None] * opacity
        shade = (rim * (1-gleam) * .24)[..., None] * opacity
        wet = donor * (1-shade)
        treated = wet + (tint-wet)*light
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _risograph_bloom(plate, palette, seed, bands, controls, depth):
    """Print separate tilted dot screens, allowing local colour misregistration."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cell = max(2., unit / (14 + 45 * controls["density"]))
    mx, my = (w-1)/2, (h-1)/2
    angle = tau * controls["phase"]
    rng = Random(seed)
    offsets = tuple((rng.random(), rng.random()) for _ in range(3))
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    colours = np.asarray(palette[:4], dtype=np.float32)[:, :3] / 255
    x = (np.arange(w, dtype=np.float32)[None, :]-mx) / cell
    travel = depth * (.25 + 2.8 * controls["speed"] + 1.2 * bands[0])
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = (np.arange(start, end, dtype=np.float32)[:, None]-my) / cell
        rgb = result[start:end, :, :3]
        luma = (rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)) / 255
        paper = (.89 + .11*luma[..., None]) * colours[3]
        for index, rotation in enumerate((.24, -.46, .8)):
            ca, sa = cos(angle+rotation), sin(angle+rotation)
            ax, ay = offsets[index]
            shift = (index-1) * travel
            u, v = (x-shift)*ca+y*sa+ax, -(x-shift)*sa+y*ca+ay
            du, dv = u % 1 - .5, v % 1 - .5
            # A dot's coverage is constant across its cell, sampled at its centre.
            dot_x, dot_y = u-du-ax, v-dv-ay
            sample = _sample_artwork(source, (dot_x*ca-dot_y*sa)*cell+mx,
                                     (dot_x*sa+dot_y*ca)*cell+my)
            opacity = sample[..., 3] / 255
            ink = np.clip(sample[..., index] * (1.18/255), 0, 1)
            radius = (.52 + .15*bands[1]) * np.sqrt(ink)
            edge = (1.05 - .38*bands[2]) / cell
            mask = np.minimum(1., np.clip((radius - np.hypot(du, dv))/edge + .5, 0, 1)
                              * np.minimum(1., 9*ink)) * opacity
            paper *= 1 - (.84 * mask[..., None]) * (1-colours[index])
        rgb[:] = np.rint(np.clip(rgb + depth*(255*paper-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _elastic_tiles(plate, palette, seed, bands, controls, depth, pulse):
    """Send a diagonal, beat-phased wave through hinged image tiles."""
    import numpy as np

    w, h = plate.size
    cell = min(w, h) / (4 + 13*controls["density"])
    x = np.arange(w, dtype=np.float32)[None, :] / cell
    col = np.floor(x)
    dx = x-col-.5
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    accents = np.asarray(palette, dtype=np.float32)[:, :3]
    local_phase = (seed % 769) / 769 + controls["phase"]
    skew = .23 + .15*controls["speed"]
    force = depth * (.32 + .65*controls["speed"] + .31*bands[0])
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = np.arange(start, end, dtype=np.float32)[:, None] / cell
        row = np.floor(y)
        dy = y-row-.5
        tilt = np.sin(tau*(pulse + local_phase - skew*col - .17*row))
        angle = force * tilt
        ca, sa = np.cos(angle), np.sin(angle)
        compression = 1 + .54*force*np.abs(tilt) + .23*depth*bands[1]
        su, sv = dx*ca-dy*sa, (dx*sa+dy*ca)*compression
        sample = _sample_artwork(source, (col+.5+np.clip(su,-.48,.48))*cell,
                                 (row+.5+np.clip(sv,-.48,.48))*cell)
        rim_distance = .5-np.maximum(np.abs(su), np.abs(sv))
        face = np.clip(rim_distance*cell + .35, 0, 1)[..., None]
        rim = np.exp(-np.abs(rim_distance)*cell*.84)[..., None]
        rgb = result[start:end, :, :3]
        opacity = sample[..., 3:4] / 255
        donor = sample[..., :3] + rgb * (1-opacity)
        accent = accents[((col+row).astype(np.intp)) % len(accents)]
        glare = (.20 + .43*bands[2]) * opacity * rim
        tiled = donor * (.31 + .69*face)
        tiled += (accent - tiled) * glare
        rgb[:] = np.rint(np.clip(rgb + depth*(tiled-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _orbit_imprints(plate, palette, seed, bands, controls, depth, pulse):
    """Orbit coloured offset prints of the live frame, not a history buffer."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cx, cy = (w-1)/2, (h-1)/2
    radius = unit * depth * (.048 + .17*controls["speed"] + .075*bands[0])
    root = tau * (controls["phase"] + pulse + (seed % 349)/349)
    count = 2 + round(4*controls["density"])
    copies = []
    for i in range(count):
        # A staggered arc with a tight front copy and wider distant copies.
        part = i / max(1, count-1)
        angle = root - (.85 + 1.8*controls["speed"]) * part
        zoom = 1 + depth * (.07 + .14*bands[1]) * part
        copies.append((angle, zoom, radius * (.48 + .52*part), .74 - .33*part,
                       np.asarray(palette[i % len(palette)], dtype=np.float32)[:3]))
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    x = np.arange(w, dtype=np.float32)[None, :] - cx
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = np.arange(start, end, dtype=np.float32)[:, None] - cy
        rgb = result[start:end, :, :3]
        combined = rgb * (.56 + .10*bands[1])
        for angle, zoom, distance, weight, ink in copies:
            sx, sy = cx + (x-cos(angle)*distance)*zoom, cy + (y-sin(angle)*distance)*zoom
            # Let shifted copies fade at the crop edge instead of exposing a frame-shaped seam.
            edge_distance = np.minimum(np.minimum(sx, w-1-sx), np.minimum(sy, h-1-sy))
            fade = np.clip(edge_distance / max(1., .055*unit), 0, 1)
            sample = _sample_artwork(source, sx, sy)[..., :3] / 255
            # Screen the coloured imprints only where the shifted live plate has light.
            luma = sample @ np.array([.2126, .7152, .0722], dtype=np.float32)
            light = np.maximum(0, luma - .075)**.86
            opacity = weight * (.79 + .19*bands[2]) * light * fade
            combined += (255-combined) * (ink/255) * opacity[..., None]
        rgb[:] = np.rint(np.clip(rgb + depth*(combined-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _louver_flip(plate, palette, seed, bands, controls, depth, pulse):
    """Project hinged vertical artwork strips with distinct front and back faces."""
    import numpy as np

    w, h = plate.size
    pitch = max(2., min(w, h) / (5 + 15 * controls["density"]))
    x = np.arange(w, dtype=np.float32)[None, :] / pitch
    columns = np.floor(x)
    dx = x-columns-.5
    twist = (seed % 137) / 137
    angle = tau*(pulse+controls["phase"] + .08*np.sin(columns*.96+twist*tau))
    front = np.cos(angle)
    fold = np.sin(angle)
    width = .19 + .76*np.abs(front)
    half = width*.5
    # Two faces share one hinge and meet edge-on; the back reads in reverse.
    u = np.clip(dx/width, -.48, .48)
    sx = (columns+.5 + np.where(front >= 0, u, -u))*pitch
    face = np.clip((half-np.abs(dx))*pitch + .5, 0, 1)[..., None]
    rim = np.clip(1-np.abs(half-np.abs(dx))*pitch*.78, 0, 1)[..., None] * face
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    cold, warm = (np.asarray(palette[k], dtype=np.float32)[:3] for k in (0, 1))
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = np.arange(start, end, dtype=np.float32)[:, None]
        sy = y + (u * fold * pitch * (.34 + .73*controls["speed"] + .48*bands[0]))
        sample = _sample_artwork(source, sx, sy)
        rgb = result[start:end, :, :3]
        opacity = sample[..., 3:4] / 255
        donor = sample[..., :3] + rgb*(1-opacity)
        tone = np.clip(.21 + donor.max(axis=2, keepdims=True)*(.79/255), 0, 1)
        colour = np.where((front >= 0)[..., None], cold, warm)
        face_tint = np.where((front >= 0)[..., None], .16, .57)
        panel = donor + (colour*tone-donor) * face_tint * opacity
        panel *= (.67 + .33*np.abs(front) + .11*bands[1])[..., None]
        glint = rim * (.18 + .44*bands[2]) * opacity
        treated = rgb*.15*(1-face) + panel*face
        treated += (colour-treated)*glint
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _pendulum_lens(plate, palette, seed, bands, controls, depth, pulse):
    """Sweep a tilted strip of curved glass across the live artwork."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    phase = tau*(pulse + controls["phase"])
    reach = (.19 + .32*controls["speed"] + .11*bands[0]) * sin(phase)
    tilt = .23*cos(phase) + .06*((seed % 127)/127-.5)
    ca, sa = cos(tilt), sin(tilt)
    halfwidth = (.095 + .11*controls["density"] + .045*bands[1])
    cx, cy = (w-1)/2, (h-1)/2
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / unit
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    light = np.asarray(palette[0], dtype=np.float32)[:3]
    for start in range(0, h, 64):
        end = min(start+64, h)
        y = (np.arange(start, end, dtype=np.float32)[:, None] - cy) / unit
        local = (x-reach)*ca + y*sa
        along = -(x-reach)*sa + y*ca
        q = local/halfwidth
        q_abs = np.abs(q)
        body = np.clip((1-q_abs)*unit*halfwidth+.5, 0, 1)
        lens = np.clip(1-q*q, 0, 1) * body
        shift = lens * (.045 + .13*controls["speed"] + .09*bands[0])
        du = shift * np.clip(q, -1, 1)
        dv = shift * np.sin(tau*along*.68)
        sample = _sample_artwork(source, (x-du*ca+dv*sa)*unit+cx,
                                 (y-du*sa-dv*ca)*unit+cy)
        opacity = sample[..., 3:4] / 255
        rgb = result[start:end, :, :3]
        refracted = sample[..., :3] + rgb*(1-opacity)
        rim = np.exp(-((q_abs-.91)/.068)**2) * body
        glint = (rim * (.23 + .53*bands[2]) + .13*lens)[..., None] * opacity
        contrast = .74 + .26*body[..., None]
        treated = (rgb + (refracted-rgb)*body[..., None]) * contrast
        treated += (light-treated)*glint
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _frost_bloom(plate, palette, seed, bands, controls, depth):
    """Grow six-armed crystals with fine branches over the current plate."""
    import numpy as np

    w, h = plate.size
    spacing = max(5., min(w, h) / (3.5 + 8*controls["density"]))
    rng = Random(seed)
    shape = (ceil(h/spacing)+2, ceil(w/spacing)+2)

    def field(low, high):
        return np.asarray([rng.uniform(low, high) for _ in range(shape[0]*shape[1])],
                          dtype=np.float32).reshape(shape)

    rotation = field(0, tau/6)
    offsets_x, offsets_y = field(-.16, .16), field(-.10, .10)
    sizes = field(.34, .51)
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    cold = np.asarray(palette[0][:3], dtype=np.float32)
    white = np.asarray(palette[2][:3], dtype=np.float32)*.45 + 255*.55
    x = np.arange(w, dtype=np.float32)[None, :] / spacing
    angle = tau * controls["phase"]
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = np.arange(top, end, dtype=np.float32)[:, None] / spacing
        row = np.floor(y).astype(np.intp)
        # Stagger alternate rows to avoid a visible square repetition.
        u = x + (row % 2)*.5
        col = np.floor(u).astype(np.intp)
        dx = u-col-.5-offsets_x[row,col]
        dy = y-row-.5-offsets_y[row,col]
        radius = np.hypot(dx,dy)
        a = np.arctan2(dy,dx) - angle - rotation[row,col]
        a = (a+tau/12) % (tau/6) - tau/12
        along, across = radius*np.cos(a), radius*np.abs(np.sin(a))
        reach = sizes[row,col]*(.28+.67*depth+.16*bands[0])
        taper = np.clip((reach-radius)*spacing*.53, 0, 1)
        core = np.exp(-np.square(across * (22+27*controls["speed"])))
        branch_pitch = .079 + .035*(1-controls["speed"])
        branches = np.exp(-np.square((((along-.77*across) % branch_pitch)-branch_pitch*.5) * 94))
        feather = np.clip(1-across/(.16+.07*bands[1]),0,1)
        crystal = np.clip((.87*core+.65*branches*feather)*taper,0,1)
        px, py = x*spacing, y*spacing
        sample = _sample_artwork(source, px-dx*spacing*crystal*.20, py-dy*spacing*crystal*.20)
        rgb = result[top:end, :, :3]
        opacity = sample[..., 3:4] / 255
        donor = sample[..., :3] + rgb*(1-opacity)
        veil = (.038*taper + .29*crystal)[..., None] * opacity
        ice = rgb + (cold-rgb)*veil
        ink = (.47 + .45*bands[2])*crystal[..., None]*opacity
        lit = donor*.36 + white*.64
        treated = ice+(lit-ice)*ink
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(result)


def _holographic_foil(plate, palette, seed, bands, controls, depth, pulse):
    """Sweep diffractive colour across the live plate on the source pulse."""
    import numpy as np

    w, h = plate.size
    unit = min(w,h)
    angle = tau*(pulse+controls["phase"])
    ca, sa = cos(angle), sin(angle)
    x = (np.arange(w, dtype=np.float32)[None, :]-(w-1)/2)/unit
    accents = np.asarray(palette, dtype=np.float32)[:, :3]/255
    alpha = plate.getchannel("A")
    # Transparent hidden colour must not contribute to the apparent emboss.
    luma = ImageChops.multiply(plate.convert("L"),alpha)
    soft = np.asarray(luma.filter(ImageFilter.GaussianBlur(.7+unit*.012)), dtype=np.float32)/255
    sharp = np.asarray(luma, dtype=np.float32)/255
    result = np.array(plate)
    seed_phase = (seed % 257)/257
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:, None]-(h-1)/2)/unit
        u, v = x*ca+y*sa,-x*sa+y*ca
        groove = u*(3.8+15*controls["density"]) + .40*np.sin(tau*v*(.8+1.5*controls["speed"]))
        ridge = np.sin(tau*(groove+seed_phase))
        relief = np.clip(6*(sharp[top:end]-soft[top:end]),-.8,.8)
        spectrum = (groove*.18 + v*.73 + .22*ridge + .76*relief + .24*bands[0]) % 1
        t = spectrum * len(accents)
        index = t.astype(np.intp) % len(accents)
        blend = (t-np.floor(t))[..., None]
        tint = accents[index]*(1-blend)+accents[(index+1)%len(accents)]*blend
        sweep = np.exp(-np.square((u-.14*np.sin(angle)+.07*ridge)*3.3))
        highlights = np.clip(.32*sweep + .12*ridge + (.19+.33*bands[2])*np.maximum(0,relief),0,1)
        brightness = np.clip(.23 + .50*soft[top:end] + highlights,.16,1)
        metallic = brightness[..., None]*(.15+.85*tint)
        metallic += (1-metallic)*np.square(highlights[..., None])*.69
        rgb = result[top:end, :, :3]
        rgb[:] = np.rint(np.clip(rgb + depth*(255*metallic-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(result)


def _signal_stitches(plate, palette, seed, bands, controls, depth):
    """Transfer the live image into rows of soft, dyed satin stitches."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    pitch = max(2., unit/(18 + 41*controls["density"]))
    cx, cy = (w-1)/2, (h-1)/2
    theta = tau*controls["phase"]
    ca, sa = cos(theta), sin(theta)
    x = (np.arange(w, dtype=np.float32)[None, :] - cx)/pitch
    source = np.asarray(plate.convert("RGBa"))
    result = np.array(plate)
    fabric = np.asarray(palette[3][:3], dtype=np.float32)*.34
    gold = np.asarray(palette[2][:3], dtype=np.float32)
    seed_phase = (seed % 233)/233
    for top in range(0, h, 64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/pitch
        u, v = x*ca + y*sa + seed_phase, -x*sa+y*ca + seed_phase*.61
        row = np.floor(v)
        shift = .5*(row % 2)
        dx, dy = (u+shift)%1-.5, v%1-.5
        base_u = u-dx-seed_phase
        base_v = v-dy-seed_phase*.61
        dye = _sample_artwork(source, (base_u*ca-base_v*sa)*pitch+cx, (base_u*sa+base_v*ca)*pitch+cy)
        opacity = dye[..., 3:4]/255
        tone = np.max(dye[..., :3],axis=2)/255
        slope = .44*np.where(row%2, 1, -1)
        # Soft capsule stitches, long along the cloth grain and offset between rows.
        cross = dy + dx*slope
        ends = np.clip((.31 + .16*bands[1]-np.abs(dx))*pitch+.4,0,1)
        width = .079 + .11*bands[0] + .051*controls["speed"] + .10*tone
        stitch = np.clip((width-np.abs(cross))*pitch+.4,0,1)*ends
        grain = .82 + .13*np.cos(tau*u*3)*np.cos(tau*v*3)
        ground = fabric*grain[...,None]
        gleam = stitch*np.exp(-np.square((cross+.04)/(width*.48))) * (.18+.62*bands[2])
        thread = dye[..., :3] + gold*(.09 + .33*gleam[...,None])*opacity
        rgb = result[top:end, :, :3]
        toned = ground + (np.clip(thread,0,255)-ground)*stitch[...,None]
        # Modulate the fibre texture with the live tonal detail, but never its alpha.
        treated = toned*.82 + rgb*.18
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(result)


def _aurora_cutout(plate, palette, seed, bands, controls, depth, pulse):
    """Light up the edges of a live image with drifting, colour-graded aurora curtains."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    angle = tau * controls["phase"]
    ca,sa = cos(angle),sin(angle)
    x = (np.arange(w,dtype=np.float32)[None,:]-(w-1)/2)/unit
    phase = tau*(pulse+(seed%281)/281)
    colours = np.asarray(palette,dtype=np.float32)[:, :3]/255
    alpha = plate.getchannel("A")
    luma = ImageChops.multiply(plate.convert("L"),alpha)
    sharp = np.asarray(luma,dtype=np.float32)/255
    glow = np.asarray(luma.filter(ImageFilter.GaussianBlur(.68+unit*.027)),dtype=np.float32)/255
    result = np.array(plate)
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-(h-1)/2)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        flow = u + (.07+.21*controls["speed"]+.14*bands[0])*np.sin(tau*v+phase)
        drapes = .5+.5*np.cos(tau*flow*(3+12*controls["density"]) + .6*np.sin(6*v-phase))
        drapes = drapes**(1.9-.77*bands[0])
        edge = np.clip((sharp[top:end]-glow[top:end])*3.,0,1)
        gates = np.clip(glow[top:end]*(1.8+2.1*bands[1]) + edge*.7,0,1)
        hue = ((flow*.9-v*.49+.13*np.sin(phase))%1)*len(colours)
        index = hue.astype(np.intp)%len(colours)
        mix = (hue-np.floor(hue))[...,None]
        curtain = colours[index]*(1-mix)+colours[(index+1)%len(colours)]*mix
        fine = (.5+.5*np.sin(tau*(86*flow-12*v)))**5
        sparkle = edge*fine*drapes*(.08+.60*bands[2])
        emission = np.clip(.14*drapes + drapes*gates*.84,0,1)
        rgb = result[top:end, :, :3]
        ink = rgb*.45 + (255-rgb*.45)*curtain*emission[...,None]
        ink += (255-ink)*sparkle[...,None]
        rgb[:] = np.rint(np.clip(rgb + depth*(ink-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(result)


def _gobo_orbit(plate, palette, seed, bands, controls, depth, pulse):
    """Project a revolving cut-metal rosette over a live plate."""
    import numpy as np

    w, h = plate.size
    unit = min(w,h)
    angle = tau*(pulse+controls["phase"])
    drift = .07+.16*controls["speed"]
    cx, cy = (w-1)/2 + unit*drift*cos(angle), (h-1)/2 + unit*drift*.78*sin(angle)
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    blades = 4+round(8*controls["density"])
    keyed = (seed % 239)/239
    inner = np.asarray(palette[0][:3],dtype=np.float32)/255
    outer = np.asarray(palette[2][:3],dtype=np.float32)/255
    result = np.array(plate)
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        radius = np.hypot(x,y)
        theta = np.arctan2(y,x)-angle
        petals = np.cos(blades*theta + tau*keyed + radius*(5.7+5*controls["speed"]))
        radius_rows = 3.3+5.7*controls["density"]
        rings = np.cos(tau*(radius*radius_rows + .21*petals))
        aperture = np.maximum(petals*.60+rings*.40, .76-radius*3.8)
        cutoff = .38-.43*bands[0]
        softness = .075+.25*bands[1]+1.2/unit
        lit = np.clip((aperture-cutoff)/softness+.5,0,1)
        bloom = np.exp(-np.square((aperture-cutoff)/(2.8*softness))) * (.10 + .43*bands[2])
        falloff = 1/(1+5.2*radius**2)
        blend = np.minimum(1,radius*2.1)[...,None]
        hue = inner*(1-blend)+outer*blend
        rgb = result[top:end, :, :3]
        shadow = rgb*(.27+.73*lit[...,None])
        energy = ((.28+.61*falloff)*lit + bloom*falloff)[...,None]
        treated = shadow + (255-shadow)*hue*np.minimum(1,energy)
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(result)


def _paper_shadow_stack(plate, palette, seed, bands, controls, depth, pulse):
    """Build offset cut-paper relief from the plate's luma, not a depth model."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    rgba = np.array(plate)
    shape = ImageChops.multiply(plate.convert("L"), plate.getchannel("A"))
    raw = np.asarray(shape,dtype=np.float32)/255
    soft = np.asarray(shape.filter(ImageFilter.GaussianBlur(.45+unit*(.003+.004*bands[1]))),dtype=np.float32)/255
    x = np.arange(w,dtype=np.float32)[None,:]
    inks = np.asarray(palette,dtype=np.float32)[:,:3]
    angle = tau*(pulse+controls["phase"]+(seed%181)/181)
    reach = unit*depth*(.020+.056*controls["speed"]+.071*bands[0])
    relief = 3+round(5*controls["density"])
    for top in range(0,h,64):
        end = min(top+64,h)
        y = np.arange(top,end,dtype=np.float32)[:,None]
        here = raw[top:end]
        plate_height = np.minimum(1., np.floor(here*relief)/relief)
        sx = np.clip(np.rint(x-reach*cos(angle)),0,w-1).astype(np.intp)
        sy = np.clip(np.rint(y-reach*sin(angle)),0,h-1).astype(np.intp)
        cast = np.clip((soft[sy,sx]-here)*(2.2+.55*controls["speed"]),0,.89)
        nx = np.clip(np.rint(x-.14*reach*cos(angle)),0,w-1).astype(np.intp)
        ny = np.clip(np.rint(y-.14*reach*sin(angle)),0,h-1).astype(np.intp)
        bevel = np.clip((here-soft[ny,nx])*3.2,0,1) * (.17+.61*bands[2])
        t = plate_height*(len(inks)-1)
        i = t.astype(np.intp)
        fraction = (t-i)[...,None]
        paper = inks[i]*(1-fraction)+inks[np.minimum(i+1,len(inks)-1)]*fraction
        fibre = .94+.042*np.cos((x+y*.71)*2.87+(seed%103)) + .017*np.sin(y*2.11)
        rgb = rgba[top:end, :, :3]
        laid = (paper*.78+rgb*.22)*fibre[...,None]
        shaded = laid*(1-cast[...,None])
        treated = shaded + (255-shaded)*bevel[...,None]
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(rgba)


def _collage_peel(plate, palette, seed, bands, controls, depth, pulse):
    """Peel a torn collage edge back to reveal a differently printed layer."""
    import numpy as np

    w, h = plate.size
    unit = min(w,h)
    seed_phase = tau*(seed % 307)/307
    beat_angle = tau*pulse + seed_phase
    theta = tau*controls["phase"]-.31
    ca, sa = cos(theta), sin(theta)
    cx, cy = (w-1)/2, (h-1)/2
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    bright = np.asarray(palette[3],dtype=np.float32)[:3]
    stain = np.asarray(palette[1],dtype=np.float32)[:3]
    lift = depth*(.035+.105*controls["speed"]+.16*bands[0])
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        seam = .16*sin(beat_angle) + .033*np.sin(v*18+seed_phase) + .008*np.sin(v*79-seed_phase)
        seam += .0035*np.sin(v*(138+215*controls["density"])+beat_angle)
        gap = u-seam
        paper_mask = np.clip((gap-lift)*unit+.5,0,1)
        curl_width = .024+.082*bands[1]+.051*controls["speed"]
        curl = np.exp(-np.square(np.maximum(0,gap-lift)/curl_width))*paper_mask
        displacement = lift + curl*lift*.62
        sx = x - displacement*ca
        sy = y - displacement*sa
        rgb = out[top:end, :, :3]
        displaced = _sample_artwork(source,sx*unit+cx,sy*unit+cy)
        donor = displaced[..., :3] + rgb*(1-displaced[..., 3:4]/255)
        tone = rgb.max(axis=2,keepdims=True)/255
        lower = rgb*.62 + stain*(.11+.31*tone)
        shadow = np.exp(-np.square((gap-lift+.02)/(.025+lift*.54))) * (1-paper_mask)
        lower *= (1-.61*shadow[...,None])
        fibre = .50+.50*np.sin(v*382+seed_phase)
        fray = np.exp(-np.square((gap-lift)/(.004+.016*bands[2]))) * (paper_mask+.30*(1-paper_mask))
        rim = np.clip(curl*.18 + fray*(.23+.45*bands[2])*fibre,0,1)
        upper = donor + (bright-donor)*rim[...,None]
        treated = lower+(upper-lower)*paper_mask[...,None]
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


def _ink_drift(plate, palette, seed, bands, controls, depth, pulse):
    """Pull the live colours through a continuous marbled-ink flow field."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    theta = tau*controls["phase"]
    ca,sa = cos(theta),sin(theta)
    cx,cy = (w-1)/2,(h-1)/2
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    phase = tau*(pulse + (seed % 257)/257)
    travel = depth*(.042 + .095*controls["speed"]+.12*bands[0])
    pigments = np.asarray(palette,dtype=np.float32)[:,:3]
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        # Cross-coupled waves create folds, not a history buffer.
        wave_u = np.sin(tau*v*1.8+phase) + .36*np.sin(tau*(2.4*u-3.7*v)-phase)
        wave_v = np.cos(tau*u*1.4-phase) - .30*np.sin(tau*(3.2*u+2.7*v)+phase)
        sx = x+travel*(wave_u*ca-wave_v*sa)
        sy = y+travel*(wave_u*sa+wave_v*ca)
        sample = _sample_artwork(source,sx*unit+cx,sy*unit+cy)
        opacity = sample[..., 3:4]/255
        rgb = out[top:end, :, :3]
        donor = sample[..., :3] + rgb*(1-opacity)
        vein = np.sin((v+.22*wave_u+.12*wave_v)*(19+38*controls["density"]))
        widths = .18+.38*bands[1]
        wash = np.clip((vein+widths)/(2*widths),0,1)
        tone = np.clip(sample[..., :3].max(axis=2)/255,0,1)
        key = ((u*.38+wave_v*.11+.36*tone)%1)*len(pigments)
        i = key.astype(np.intp)%len(pigments)
        mix = (key-np.floor(key))[...,None]
        dye = pigments[i]*(1-mix)+pigments[(i+1)%len(pigments)]*mix
        strength = (.14+(.23+.35*tone)*wash)[...,None]*opacity
        ink = donor + (dye-donor)*strength
        shine = np.exp(-np.square(vein*6.))*wash*bands[2]*.39
        treated = ink+(255-ink)*shine[...,None]*opacity
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


def _tidal_mirror(plate, palette, seed, bands, controls, depth, pulse):
    """Reflect the upper plate below a waterline with a perspective ripple field."""
    import numpy as np

    w, h = plate.size
    unit = min(w,h)
    theta = tau*controls["phase"]
    ca,sa = cos(theta),sin(theta)
    cx,cy = (w-1)/2,(h-1)/2
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    phase = tau*(pulse+(seed%251)/251)
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    water = np.asarray(palette[1],dtype=np.float32)[:3]
    foam = np.asarray(palette[0],dtype=np.float32)[:3]
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        tide = -.118+.035*np.sin(tau*u*1.4+phase)
        below = np.maximum(0,v-tide)
        field = np.clip((v-tide)*unit*.58+.5,0,1)
        frequency = 6+21*controls["density"]
        # Ripples spread further apart toward the foreground.
        wave = np.sin(tau*(frequency*np.log1p(2.7*below)/2.7 + .62*u)+phase)
        ripples = wave*(1-np.exp(-below*12))*(.012+.041*controls["speed"]+.058*bands[0])
        reflected_u = u+ripples
        reflected_v = tide-below*(.72+.28*bands[1])+.29*ripples
        sx,sy = reflected_u*ca-reflected_v*sa,reflected_u*sa+reflected_v*ca
        sample = _sample_artwork(source,sx*unit+cx,sy*unit+cy)
        rgb = out[top:end,:, :3]
        opacity = sample[..., 3:4]/255
        donor = sample[..., :3]+rgb*(1-opacity)
        distance = (1-np.exp(-below*(1.25+.35*bands[1])))[...,None]
        reflected = donor + (water-donor)*(.17+.69*distance)
        caustic = np.clip(wave,0,1)**6
        shine = caustic * np.exp(-below*2.3) * (.074+.44*bands[2])
        seam = np.exp(-np.square((v-tide)*unit/2.3))*(.21+.14*bands[2])
        ink = rgb+(reflected-rgb)*field[...,None]
        glint = (shine*field+seam)[...,None]
        ink += (foam-ink)*glint
        rgb[:] = np.rint(np.clip(rgb + depth*(ink-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


def _prism_current(plate, palette, seed, bands, controls, depth, pulse):
    """Disperse live colour channels along local, flowing refractive currents."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    theta = tau*controls["phase"]
    ca,sa = cos(theta),sin(theta)
    cx,cy = (w-1)/2,(h-1)/2
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    phase = tau*(pulse+(seed%277)/277)
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    crest = np.asarray(palette[2],dtype=np.float32)[:3]
    motion = depth*(.017+.045*controls["speed"]+.066*bands[0])
    spread = depth*(.012+.061*bands[1])
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        current = tau*(v*(2+6*controls["density"]) + .17*np.sin(tau*u*2.9+phase))+phase
        bend = np.sin(current)
        cross = .45*np.cos(tau*(u*2.7+.38*v)-phase)
        rgb = out[top:end,:, :3]
        channels = []
        # Unlike a global RGB split, opposite colours spread on opposite sides of each local crest.
        for j,sign in enumerate((-1,0,1)):
            du = motion*bend + sign*spread*np.cos(current)
            dv = motion*cross + sign*spread*.40*bend
            sx = x+du*ca-dv*sa
            sy = y+du*sa+dv*ca
            sample = _sample_artwork(source,sx*unit+cx,sy*unit+cy)
            channels.append(sample[...,j]+rgb[...,j]*(1-sample[...,3]/255))
        dispersed = np.stack(channels,axis=2)
        line = np.exp(-np.square(np.sin(current+.29)*(5+12*controls["density"])))
        energy = (.055+.37*bands[2])*line*(.24+.76*dispersed.max(axis=2)/255)
        treated = dispersed + (crest-dispersed)*energy[...,None]
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


def _wire_relief(plate, palette, seed, bands, controls, depth, pulse):
    """Draw a lit wire grid whose apparent height comes from live artwork luma."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    theta = tau * controls["phase"]
    ca, sa = cos(theta), sin(theta)
    x = (np.arange(w, dtype=np.float32)[None, :] - (w - 1) / 2) / unit
    # Blur premultiplied luma so hidden RGB never raises a wire.
    visible = Image.frombytes("RGBA", plate.size, plate.convert("RGBa").tobytes())
    heightmap = np.asarray(visible.convert("L").filter(ImageFilter.GaussianBlur(max(0.5, unit * .006))))
    out = np.array(plate)
    deep, valley, wire, spark = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    pitch = max(3.5, unit / (13 + 25 * controls["density"]))
    clock = tau * (pulse + (seed % 257) / 257)
    rise = depth * (.055 + .15 * bands[0])
    for top in range(0, h, 64):
        end = min(top + 64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None] - (h - 1) / 2) / unit
        u, v = ca*x + sa*y, -sa*x + ca*y
        height = heightmap[top:end] / np.float32(255)
        elevation = height * rise
        row = (v + elevation) * unit / pitch
        col = (u - .36 * elevation) * unit / (pitch * 1.55)
        row_dist = np.abs(row - np.floor(row + .5)) * pitch
        col_dist = np.abs(col - np.floor(col + .5)) * pitch * 1.55
        primary = np.clip(1.05 + .85 * bands[1] - row_dist, 0, 1)
        cross = .56 * np.clip(1.08 - col_dist, 0, 1)
        grid = np.maximum(primary, cross)
        # Move the light, not the whole lattice, inside each beat cycle.
        beam = (.5 + .5*np.cos(tau*(u*(1.2 + controls["speed"])-v*.56) - clock))**5
        rgb = out[top:end, :, :3]
        base = rgb*.20 + deep*.26 + valley*.30*height[..., None]
        material = wire*.57 + rgb*.43
        glint = (.20+.65*bands[2]) * beam * (.23+.77*height)
        material += (spark-material)*glint[..., None]
        sculpt = base + (material-base)*grid[..., None]
        weight = min(1., depth*1.03) * (out[top:end, :, 3:4] > 0)
        rgb[:] = np.rint(np.clip(rgb + (sculpt-rgb)*weight, 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _facet_mosaic(plate, palette, seed, bands, controls, depth, pulse):
    """Reconstruct the live plate from triangular glass facets lit on the beat."""
    import numpy as np

    w, h = plate.size
    pitch = max(3.5, min(w, h) / (8 + 15 * controls["density"]))
    theta = tau * controls["phase"]
    ca, sa = cos(theta), sin(theta)
    cx, cy = (w - 1) / 2, (h - 1) / 2
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / pitch
    phase = tau * (pulse + (seed % 283) / 283)
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    grout, warm, cool, light = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    for top in range(0, h, 64):
        end = min(top + 64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None] - cy) / pitch
        g, k = ca*x + sa*y, -sa*x + ca*y
        i, j = np.floor(g), np.floor(k)
        u, v = g - i, k - j
        mirrored = (i + j) % 2 != 0
        uu = np.where(mirrored, 1-u, u)

        def centre(cu, cv):
            p = i + np.where(mirrored, 1-cu, cu)
            q = j + cv
            return _sample_artwork(source, (ca*p-sa*q)*pitch+cx, (sa*p+ca*q)*pitch+cy)

        diagonal = uu-v
        part = np.clip(.5 + diagonal*pitch*.70, 0, 1)[..., None]
        sample = centre(1/3, 2/3)*(1-part) + centre(2/3, 1/3)*part
        rgb = out[top:end, :, :3]
        opacity = sample[..., 3:4] / 255
        donor = sample[..., :3] + rgb*(1-opacity)
        tint = warm*(1-part) + cool*part
        wave = .5 + .5*np.sin((.45+.35*controls["speed"])*i-.37*j-phase)
        turn = (.26+.38*bands[0])*(.35+.65*wave)
        sheen = wave**5 * (.12+.62*bands[2])
        facet = donor + (tint-donor)*turn[..., None]*opacity
        facet += (light-facet)*sheen[..., None]*opacity
        rim = np.minimum.reduce([u, 1-u, v, 1-v, np.abs(diagonal)*.7071])*pitch
        seams = np.clip(1.18+.68*bands[1]-rim, 0, 1)[..., None] * .53
        facet += (grout-facet)*seams*opacity
        rgb[:] = np.rint(np.clip(rgb + depth*(facet-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _polar_artwork(mode, plate, palette, seed, bands, controls, depth, pulse):
    """Treat the live image in polar coordinates without storing prior frames."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cx, cy = (w-1)/2, (h-1)/2
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / unit
    turn = tau * (pulse + (seed % 277) / 277)
    angle = tau * controls["phase"]
    tunnel = mode == "spiral-tunnel"
    source = np.asarray(plate.convert("RGBa")) if tunnel else None
    ink, warm, cool, highlight = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    out = np.array(plate)
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None] - cy) / unit
        radius = np.hypot(x, y)
        theta = np.arctan2(y, x)
        rgb = out[top:end, :, :3]
        if tunnel:
            # Integer angular winding keeps the spiral continuous at the
            # atan2 seam. Log radius packs more turns towards the centre.
            spiral = theta + tau*(1.3+2.2*controls["density"])*np.log1p(radius*5) - turn + angle
            wall = .5 + .5*np.cos(spiral)
            lead = controls["speed"] * (.29+.63*bands[0])
            bearing = theta + lead*np.sin(spiral) + angle
            donor_radius = .045 + (.29+.11*bands[0]) * wall
            sample = _sample_artwork(source, cx+unit*donor_radius*np.cos(bearing),
                                     cy+unit*donor_radius*np.sin(bearing))
            opacity = sample[..., 3:4]/255
            donor = sample[..., :3] + rgb*(1-opacity)
            inner = np.clip(radius/.25, 0, 1)[..., None]
            tint = warm*(1-inner) + cool*inner
            wall_shade = .46+.54*wall
            colour = donor*wall_shade[..., None] + (ink*.15+tint*.12)*(1-wall_shade[..., None])*opacity
            edge = (.5+.5*np.cos(spiral+.48))**(9-5*bands[1])
            colour += (highlight-colour)*((.09+.52*bands[2])*edge[..., None])*opacity
            # The angular mapping is singular at the centre; close it with a
            # dim aperture instead of taking an arbitrary donor at atan2(0,0).
            opening = np.clip((radius-.018) * 28, 0, 1)[..., None]
            treated = ink*.18 + (colour-ink*.18)*opening
        else:
            pitch = max(5.5, unit/(8.5+14*controls["density"]))
            ring = radius*unit/pitch
            ring_index = np.floor(ring+.5)
            radial = np.abs(ring-ring_index)
            direction = np.where(ring_index%2 == 0, 1., -1.)
            segments = 3 + round(3*controls["speed"])
            travel = segments*(theta-angle) - direction*turn + .74*ring_index
            # Phase-shifted gaps rotate in opposite directions on adjacent rings.
            arc = np.cos(travel)
            radial_edge = (.19+.20*bands[1])-radial
            angular_edge = arc - (.18-.76*bands[0])
            ring_mask = np.clip(.5+pitch*radial_edge, 0, 1)
            soft_arc = np.clip(.5+angular_edge*np.maximum(1.,radius*unit/(segments*1.6)), 0, 1)
            coverage = (ring_mask*soft_arc)[..., None]
            tint = np.where((direction > 0)[..., None], warm, cool)
            umbra = rgb*.54 + ink*.21
            plate_colour = rgb*.62+tint*.32
            border = np.exp(-np.square(radial_edge*pitch/1.15))
            rim = (.25+.61*bands[2])*border*soft_arc
            treated = umbra + (plate_colour-umbra)*coverage
            treated += (highlight-treated)*rim[..., None]
            centre = np.clip(radius*unit/(pitch*.48), 0, 1)[..., None]
            treated = rgb + (treated-rgb)*centre
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _gravity_melt(plate, palette, seed, bands, controls, depth, pulse):
    """Stretch the live plate into staggered, gravity-aligned liquid runs."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cx, cy = (w-1)/2, (h-1)/2
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / unit
    tilt = tau*controls["phase"]
    ca, sa = cos(tilt), sin(tilt)
    pitch = 1/(8+15*controls["density"])
    drop_span = pitch*(3.1+controls["speed"]*1.4)
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    ink, toast, cool, light = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    seed_phase = (seed%509)/509
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None] - cy) / unit
        u, v = ca*x+sa*y, -sa*x+ca*y
        lane = np.floor(u/pitch + .5)
        lateral = u/pitch-lane
        fall = v/drop_span + .39*np.sin(lane*2.4+tau*seed_phase)
        row = np.floor(fall)
        local = fall-row
        age = (pulse + .618*lane + .347*row + seed_phase) % 1
        # Individual tips move in the gravity direction and fade before
        # wrapping. The sampling field has no dependence on frame order.
        head = .19 + (.50+.25*bands[0])*age**1.7
        width = .19+.19*bands[1]
        channel = np.clip(1-(lateral/width)**2, 0, 1)
        round_tip = head-.19*(1-channel)
        strength = np.sin(np.pi*age)**2
        mouth = np.clip((local-.008)*12, 0, 1)
        body = np.clip((round_tip-local)*20, 0, 1)
        wet = channel*mouth*body*strength
        displaced_v = v-depth*wet*drop_span*(.55+.52*bands[0])*local
        donor_u = u-depth*wet*lateral*pitch*.42
        sample = _sample_artwork(source, cx+unit*(ca*donor_u-sa*displaced_v),
                                 cy+unit*(sa*donor_u+ca*displaced_v))
        rgb = out[top:end, :, :3]
        opacity = sample[..., 3:4]/255
        donor = sample[..., :3]+rgb*(1-opacity)
        stain = toast*(1-channel[..., None])+cool*channel[..., None]
        runoff = donor + (stain-donor)*(.48*wet[..., None])*opacity
        # A light meniscus and narrower shadow follow the same rounded tip.
        rim = np.exp(-np.square((local-round_tip+.011)*48))*wet
        shadow = np.exp(-np.square((local-round_tip-.028)*40))*channel*mouth*strength
        runoff += (ink-runoff)*(.30*shadow[..., None])*opacity
        runoff += (light-runoff)*((.19+.64*bands[2])*rim[..., None])*opacity
        rgb[:] = np.rint(np.clip(rgb + depth*(runoff-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _comet_bloom(plate, palette, seed, bands, controls, depth, pulse):
    """Fan bright details into tapered light tails within the current frame."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    # One sweep per musical cycle; speed changes its reach rather than
    # changing the clock or introducing a discontinuity at the cycle boundary.
    turn = tau*(pulse+(seed%281)/281)
    tilt = tau*controls["phase"] + (.36 + .74*controls["speed"])*sin(turn)
    ca, sa = cos(tilt), sin(tilt)
    x = np.arange(w, dtype=np.float32)[None, :]
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    shadow, near, far, white = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    reach = unit*(.083+.14*controls["speed"]+.22*bands[0])*(.88+.12*cos(turn))
    spread = .095+.30*bands[1]
    threshold = .67-.31*controls["density"]
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = np.arange(top, end, dtype=np.float32)[:, None]
        accumulated = np.zeros((end-top, w, 3), dtype=np.float32)
        energy = np.zeros((end-top, w), dtype=np.float32)
        for forward, sideways, weight in ((0, 0, .94), (.12, 0, .85), (.32, -.56, .62), (.32, .56, .62),
                                          (.54, 0, .66), (.74, -.82, .44), (.74, .82, .44), (1, 0, .35)):
            dx = reach*(ca*forward-sa*sideways*spread)
            dy = reach*(sa*forward+ca*sideways*spread)
            sample = _sample_artwork(source, x-dx, y-dy)[..., :3]/255
            visible = (sample[..., 0]*.2126+sample[..., 1]*.7152+sample[..., 2]*.0722)
            glow = weight*np.clip((visible-threshold)/(1-threshold), 0, 1)**1.2
            tint = near*(1-forward)+far*forward
            accumulated += glow[..., None]*(sample*.52+tint*.48/255)
            energy += glow
        rgb = out[top:end, :, :3]
        hot = np.clip(energy*.53, 0, 1)[..., None]
        glow = np.clip(accumulated*(.84+1.45*bands[2]) + white*(hot**3)*.39/255, 0, 1)
        # Screen the light into the same frame, tinting only pixels touched
        # by a bright donor. The destination alpha is unchanged.
        lifted = rgb + (255-rgb)*glow
        treated = lifted + (shadow-lifted)*(.15*hot*(1-glow))
        rgb[:] = np.rint(np.clip(rgb + depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _paper_impression(mode, plate, palette, seed, bands, controls, depth, pulse):
    """Treat the current image as a crosshatched or mottled print on paper."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    px = np.arange(w, dtype=np.float32)[None, :]
    x = (px-(w-1)/2)/unit
    clock = tau*(pulse+(seed%503)/503)
    theta = tau*controls["phase"]
    ca, sa = cos(theta), sin(theta)
    paper_press = mode == "crosshatch-press"
    dark, mid, warm, paper = np.asarray([_colour(palette, j) for j in range(4)], dtype=np.float32)
    pitch = max(3.1, unit/(24+47*controls["density"]))
    out = np.array(plate)
    for top in range(0, h, 64):
        end = min(top+64, h)
        py = np.arange(top, end, dtype=np.float32)[:, None]
        y = (py-(h-1)/2)/unit
        u, v = ca*x+sa*y, -sa*x+ca*y
        rgb = out[top:end, :, :3]
        luma = (rgb[...,0]*.2126+rgb[...,1]*.7152+rgb[...,2]*.0722)/255
        grain = (np.sin((px*12.9898+py*78.233)+(seed%991)) * 4375.8545) % 1
        reveal = .5+.5*np.cos(clock-tau*(u*(.61+controls["speed"])+.17*v))
        if paper_press:
            # Ink follows local image tone, not just one spectrum value
            # across an entire screen. The crossing set starts in shadows.
            shade = (1-luma)**1.8
            row_a = (u*.7071+v*.7071)*unit/pitch
            row_b = (u*.7071-v*.7071)*unit/(pitch*1.21)
            wobble = (.06+.18*controls["speed"])*np.sin(tau*v*9+clock)
            row_a += wobble
            row_b -= .65*wobble
            dist_a = np.abs(row_a-np.floor(row_a+.5))
            dist_b = np.abs(row_b-np.floor(row_b+.5))
            spread = (.13+.17*bands[0])*(.40+.60*shade)
            hatch = np.clip(.5+(spread-dist_a)*pitch, 0, 1) * shade
            crossing = np.clip(.5+(.78*spread-dist_b)*pitch, 0, 1)
            crossing *= np.clip((shade-.30+.22*bands[1])*1.9, 0, 1)
            ink = np.maximum(hatch, crossing*(.45+.40*reveal))
            ground = warm+(paper-warm)*(.48+.52*luma[..., None])
            ground *= (.91+.10*grain)[..., None]
            body = mid+(dark-mid)*shade[..., None]
            treated = ground+(body-ground)*np.clip(
                (.22+.43*shade+.46*ink-.18*bands[2]*reveal)[..., None], 0, 1)
            treated = .82*treated+.18*rgb
        else:
            # The broad mottling and the fixed fine grain are separate
            # from the beat-driven exposure sweeping through the sheet.
            density = controls["density"]
            cloud = (.60*np.sin(tau*(u*(2.8+6*density)+v*1.3)+seed%59)
                     *np.cos(tau*(v*(3.6+4*density)-u*1.9)-seed%113)
                     +.25*np.sin(tau*(u*15.1+v*8.3)+seed%67))
            exposure = (luma**(.82+.34*bands[0]) + .20*(reveal-.35)
                        + cloud*(.10+.18*bands[1])*(.46+.54*reveal))
            exposure = np.clip(.06+.94*exposure, 0, 1)
            toe = np.clip(2.6*exposure, 0, 1)[..., None]
            shoulder = np.clip((exposure-.34)*1.51, 0, 1)[..., None]
            fixed = dark+(mid-dark)*toe
            fixed += (warm-fixed)*shoulder
            paper_mix = np.clip((exposure-.58)*2.38, 0, 1)[..., None]
            fixed += (paper-fixed)*paper_mix
            pitting = np.clip((grain-.83)*5.88, 0, 1)*(.19+.81*exposure)
            crystals = pitting*(.10+.45*bands[2])*reveal
            treated = fixed+(paper-fixed)*crystals[..., None]
            treated *= (.92+.16*grain)[..., None]
            treated = .90*treated+.10*rgb
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _axial_artwork(mode, plate, palette, seed, bands, controls, depth, pulse):
    """Part a painted seam or curl the live plate around a rotating drum."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cx, cy = (w-1)/2, (h-1)/2
    x = (np.arange(w, dtype=np.float32)[None, :] - cx) / unit
    theta = tau*controls["phase"]
    ca, sa = cos(theta), sin(theta)
    half_width = (abs(ca)*(w-1)+abs(sa)*(h-1))/(2*unit)
    half_height = (abs(sa)*(w-1)+abs(ca)*(h-1))/(2*unit)
    cycle = (pulse+(seed%293)/293) % 1
    clock = tau*cycle
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    shadow, warm, cool, highlight = np.asarray([_colour(palette, i) for i in range(4)], dtype=np.float32)
    zipper = mode == "zipper-split"
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None] - cy) / unit
        u, v = ca*x+sa*y, -sa*x+ca*y
        if zipper:
            slider = half_height*(.16+(.37+.40*controls["speed"])*sin(clock+.6))
            opening = np.clip((slider-v)*8, 0, 1)
            tooth_rate = 16+31*controls["density"]
            seam = .018*np.sin(tau*v*1.9 + sin(clock))
            du = u-seam
            side = np.where(du < 0, -1., 1.)
            gap = opening*(.016+.13*bands[0]+.047*controls["speed"])
            donor_u = u-side*gap
            donor_v = v+side*gap*.17
        else:
            radius = max(1/unit, half_width*(.63+.27*bands[0]))
            lateral = (u-.042*sin(clock))/radius
            angle = np.arcsin(np.clip(lateral, -1, 1))
            # Reflect the donor at both ends of its angular wrap so neither
            # end produces a full-width jump as the cylinder rolls.
            roll = (angle/np.pi+2*cycle+.23*controls["speed"]*sin(clock)+.5) % 2
            face = 1-np.abs(roll-1)
            donor_u = (2*face-1)*half_width*.95
            donor_v = v*(.90+.1*np.cos(angle))-.031*np.sin(angle+clock)
        sample = _sample_artwork(source, cx+unit*(ca*donor_u-sa*donor_v),
                                 cy+unit*(sa*donor_u+ca*donor_v))
        rgb = out[top:end, :, :3]
        opacity = sample[..., 3:4]/255
        donor = sample[..., :3]+rgb*(1-opacity)
        if zipper:
            edge = np.abs(du)-gap
            backing = rgb*.22+shadow*.54
            separation = np.clip(.5+edge*unit, 0, 1)[..., None]
            scene = backing+(donor-backing)*separation
            row = (v+side*.13/tooth_rate)*tooth_rate
            tooth = np.clip((.64 - np.abs(row-np.floor(row+.5))*1.6)*2.6, 0, 1)
            rail = np.maximum(.65, unit*(.004+.010*bands[1]))
            stitch = np.exp(-np.square(edge*unit/rail))*tooth
            tooth_tint = np.where((side < 0)[..., None], warm, cool)
            scene += (tooth_tint-scene)*(.72*stitch[..., None])
            handle = np.exp(-np.square(du*unit/4.5)-np.square((v-slider)*unit/7.5))
            glint = (stitch*(.12+.55*bands[2]) + .78*handle)[..., None]
            treated = scene+(highlight-scene)*np.clip(glint, 0, 1)
        else:
            coverage = np.clip(.5+(1-np.abs(lateral))*radius*unit, 0, 1)[..., None]
            contrast = .44+.53*np.cos(angle)
            finish = (.5+.5*np.cos(angle*(6+17*controls["density"])+clock))**6 * .16
            sheen = np.exp(-np.square((lateral+.38)/(.13+.22*bands[1])))
            material = donor*(contrast+finish)[..., None]
            material += (warm-material)*(.13+.16*(1-face[..., None]))*opacity
            material += (highlight-material)*((.12+.56*bands[2])*sheen[..., None])*opacity
            surround = rgb*.36+shadow*.32+cool*.18
            treated = surround+(material-surround)*coverage
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb), 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _chroma_dial(plate, palette, seed, bands, controls, depth, pulse):
    """Rotate a palette through existing colours without lifting neutral tones."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    x = (np.arange(w, dtype=np.float32)[None, :]-(w-1)/2)/unit
    origin = (pulse+controls["phase"]+(seed%317)/317) % 1
    weights = np.array((.2126, .7152, .0722), dtype=np.float32)
    colours = np.asarray(palette, dtype=np.float32)[:, :3]
    # Zero-luma palette vectors allow a gamut fit without per-channel
    # clipping, which would otherwise brighten some source hues.
    chroma = colours-(colours @ weights)[:, None]
    n = len(colours)
    out = np.array(plate)
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = (np.arange(top, end, dtype=np.float32)[:, None]-(h-1)/2)/unit
        rgb = out[top:end, :, :3]
        r, g, b = np.moveaxis(rgb.astype(np.float32), -1, 0)
        luma = (r*weights[0]+g*weights[1]+b*weights[2])[..., None]
        hue = np.arctan2(1.7320508*(g-b), 2*r-g-b)/tau
        sweep = np.cos(tau*(x*(.72+2.6*controls["density"])+y*.42-origin))
        phase = hue+origin+sweep*(.07+.18*controls["speed"]+.16*bands[0])
        swatch = (phase % 1)*n
        i = np.floor(swatch).astype(np.intp)
        t = (swatch-i).astype(np.float32)[..., None]
        vector = chroma[i%n]*(1-t)+chroma[(i+1)%n]*t
        scale = np.minimum(luma / np.maximum(.01, -vector.min(axis=2, keepdims=True)),
                           (255-luma) / np.maximum(.01, vector.max(axis=2, keepdims=True)))
        result = luma+vector*np.minimum(scale, .85+.89*bands[2])
        source_chroma = (np.maximum(np.maximum(r,g),b)-np.minimum(np.minimum(r,g),b))/255
        saturated = np.clip(source_chroma*(2.7+1.6*bands[1]), 0, 1)
        blend = depth*saturated[..., None]
        rgb[:] = np.rint(np.clip(rgb+(result-rgb)*blend, 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _lens_ghosts(plate, palette, seed, bands, controls, depth, pulse):
    """Reflect bright parts of the live image as coloured internal lens ghosts."""
    import numpy as np

    w, h = plate.size
    unit = min(w, h)
    cx, cy = (w-1)/2, (h-1)/2
    # Build one luminance mask from premultiplied pixels so invisible RGB
    # cannot cast a ghost into an opaque part of the destination.
    visible = Image.frombytes("RGBA", plate.size, plate.convert("RGBa").tobytes()).convert("L")
    threshold = .61-.34*controls["density"]
    emission = visible.point([round(255*max(0,(i/255-threshold)/(1-threshold))**1.18) for i in range(256)])
    haze = emission.filter(ImageFilter.GaussianBlur(max(.5, unit*(.004+.015*bands[1]))))
    source = np.stack((np.asarray(emission), np.asarray(haze)), axis=-1)
    out = np.array(plate)
    tints = np.asarray([_colour(palette, j) for j in range(4)], dtype=np.float32)/255
    turn = tau*(pulse+(seed%307)/307)
    angle = tau*controls["phase"]+.34*sin(turn)
    ca, sa = cos(angle), sin(angle)
    orbit = unit*(.105+.08*cos(turn))
    throw = unit*(.11+.24*controls["speed"]+.14*bands[0])
    x = np.arange(w, dtype=np.float32)[None, :]-cx
    for top in range(0, h, 64):
        end = min(top+64, h)
        y = np.arange(top, end, dtype=np.float32)[:, None]-cy
        u, v = ca*x+sa*y, -sa*x+ca*y
        light = np.zeros((end-top, w, 3), dtype=np.float32)
        for j, (shift, zoom, width, weight) in enumerate(((-.42, .86, 1.38, .45), (.55, 1.17, .87, .61),
                                                           (1.23, 1.64, .71, .49), (-1.08, 2.16, .58, .43))):
            p = orbit-zoom*(u-throw*shift)
            q = -zoom*v/width
            sx, sy = cx+ca*p-sa*q, cy+sa*p+ca*q
            valid = (sx >= 0)&(sx <= w-1)&(sy >= 0)&(sy <= h-1)
            tap = _sample_artwork(source, sx, sy)/255
            glow = valid*(tap[...,0]*(.58-.22*bands[1])+tap[...,1]*(.65+.95*bands[1]))
            light += glow[..., None]*tints[j]*weight
        rgb = out[top:end, :, :3]
        glow = np.clip(light*(1.20+1.75*bands[2]), 0, 1)
        rgb[:] = np.rint(np.clip(rgb + depth*(255-rgb)*glow, 0, 255)).astype(np.uint8)
    return Image.fromarray(out)


def _radial_punch(plate, palette, seed, bands, controls, depth):
    """Drive the image into a close focus with outward live-frame streaks."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    turn = tau*(controls["phase"] + (seed%353)/353)
    cx,cy = (w-1)/2+.14*unit*cos(turn),(h-1)/2+.14*unit*sin(turn)
    x = np.arange(w,dtype=np.float32)[None,:]-cx
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    colour = np.asarray(palette[0],dtype=np.float32)[:3]
    zoom = depth*(.18+.41*controls["speed"]+.20*bands[0])
    length = depth*(.17+.42*bands[1])
    rays = 11+round(32*controls["density"])
    for top in range(0,h,64):
        end = min(top+64,h)
        y = np.arange(top,end,dtype=np.float32)[:,None]-cy
        radius = np.hypot(x,y)/unit
        rgb = out[top:end, :, :3]
        mixed = 0.
        # Each tap is from this frame, with a shorter trail near the focus.
        for along,weight in ((0,.61),(.40,.24),(1,.15)):
            scale = (1-along*length*np.minimum(1,radius))/(1+zoom)
            sample = _sample_artwork(source,cx+x*scale,cy+y*scale)
            mixed += weight*(sample[..., :3]+rgb*(1-sample[...,3:4]/255))
        ray = np.clip(np.cos(rays*(np.arctan2(y,x)-turn))*.5+.5,0,1)**6
        outskirts = np.clip((radius-.15)*2.8,0,1)
        sheen = ray*outskirts*(.032+.26*bands[2])*np.clip(mixed.max(axis=2)/170,0,1)
        treated = mixed+(colour-mixed)*sheen[...,None]
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


def _tape_splice(plate, palette, seed, bands, controls, depth):
    """Displace short scan bands around a visible splicing seam."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    theta = tau*controls["phase"]
    ca,sa = cos(theta),sin(theta)
    cx,cy = (w-1)/2,(h-1)/2
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    key = (seed%691)/691
    source = np.asarray(plate.convert("RGBa"))
    out = np.array(plate)
    glint = np.asarray(palette[2],dtype=np.float32)[:3]
    throw = depth*(.025+.10*controls["speed"]+.13*bands[0])
    spacing = 11+37*controls["density"]
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = x*ca+y*sa,-x*sa+y*ca
        cells = v*spacing+key
        band = np.floor(cells)
        centre = -.04+.17*cos(tau*key)
        distance = v-centre
        coverage = .27 + .73*np.exp(-np.square(distance/(.13+.20*bands[1])))
        # Each narrow band has a repeatable displacement and a contrasting thin edge.
        displacement = throw*np.sin(tau*(band*.3819+key))*coverage
        sx,sy = x+displacement*ca,y+displacement*sa
        donor = _sample_artwork(source,sx*unit+cx,sy*unit+cy)
        rgb = out[top:end, :, :3]
        shifted = donor[..., :3]+rgb*(1-donor[...,3:4]/255)
        edge = np.exp(-np.square((cells%1-.13)*21))
        seam = np.exp(-np.square(distance*unit/2.4))
        glare = np.clip(edge*coverage*.25+seam*.59,0,1)*(.19+.55*bands[2])
        grain = .93+.07*np.sin(tau*(u*119+band*.17+key))
        ink = shifted*grain[...,None]
        treated = ink+(glint-ink)*glare[...,None]
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)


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
        timing["phase"], timing.get("render_progress", timing["progress"]), timing["strength"]
    )
    if phase == "clear":
        phase, p, strength = "off", 0, 0
    if phase == "release":
        phase = "tail"
    if phase == "hold":
        # Hold the geometry/pose, not the source image underneath it.
        phase = "impact"
    if mode in PULSE_IMPACT_MODES or mode in ("mirror-cascade", "photon-weave", "rain-glass", "risograph-bloom", "frost-bloom", "signal-stitches"):
        envelope = {"off": 0., "lead": _ease(p), "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        depth = envelope * amount * strength
        if not depth:
            return plate
        pulse = timing.get("render_pulse_phase", timing.get("pulse_phase", 0.))
        if mode == "turbine-glass":
            return _turbine_glass(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "rain-glass":
            return _rain_glass(plate, palette, seed, bands, controls, depth)
        if mode == "risograph-bloom":
            return _risograph_bloom(plate, palette, seed, bands, controls, depth)
        if mode == "elastic-tiles":
            return _elastic_tiles(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "orbit-imprints":
            return _orbit_imprints(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "louver-flip":
            return _louver_flip(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "pendulum-lens":
            return _pendulum_lens(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "frost-bloom":
            return _frost_bloom(plate, palette, seed, bands, controls, depth)
        if mode == "holographic-foil":
            return _holographic_foil(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "signal-stitches":
            return _signal_stitches(plate, palette, seed, bands, controls, depth)
        if mode == "aurora-cutout":
            return _aurora_cutout(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "gobo-orbit":
            return _gobo_orbit(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "paper-shadow-stack":
            return _paper_shadow_stack(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "collage-peel":
            return _collage_peel(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "ink-drift":
            return _ink_drift(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "tidal-mirror":
            return _tidal_mirror(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "prism-current":
            return _prism_current(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "wire-relief":
            return _wire_relief(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "facet-mosaic":
            return _facet_mosaic(plate, palette, seed, bands, controls, depth, pulse)
        if mode in ("spiral-tunnel", "halo-eclipse"):
            return _polar_artwork(mode, plate, palette, seed, bands, controls, depth, pulse)
        if mode == "gravity-melt":
            return _gravity_melt(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "comet-bloom":
            return _comet_bloom(plate, palette, seed, bands, controls, depth, pulse)
        if mode in ("crosshatch-press", "salt-print"):
            return _paper_impression(mode, plate, palette, seed, bands, controls, depth, pulse)
        if mode in ("zipper-split", "cylinder-roll"):
            return _axial_artwork(mode, plate, palette, seed, bands, controls, depth, pulse)
        if mode == "chroma-dial":
            return _chroma_dial(plate, palette, seed, bands, controls, depth, pulse)
        if mode == "lens-ghosts":
            return _lens_ghosts(plate, palette, seed, bands, controls, depth, pulse)
        if mode in ENCORE_MODES:
            return render_encore(mode, plate, palette, seed, bands, controls, depth, pulse, _sample_artwork)
        if mode in STUDIO_MODES:
            return render_studio(mode, plate, palette, seed, bands, controls, depth, pulse, _sample_artwork)
        return _woven_artwork(mode, plate, palette, seed, bands, controls, depth)
    if mode == "contour-ink":
        envelope = {"off": 0., "lead": _ease(p), "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        depth = envelope * amount * strength
        return _contour_ink(plate, palette, seed, controls, bands, depth) if depth else plate
    if mode == "stained-glass":
        envelope = {"off": 0., "lead": _ease(p), "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        depth = envelope * amount * strength
        return _stained_glass(plate, palette, seed, controls, bands, depth) if depth else plate
    if mode == "chromatic-refocus":
        envelope = {"off": 0., "lead": _ease(p), "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        depth = envelope * amount * strength
        return _chromatic_refocus(plate, controls, bands, depth) if depth else plate
    if mode in ("darkroom-sweep", "prismatic-outline"):
        envelope = {"off": 0., "lead": _ease(p), "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        if not envelope or not strength:
            return plate
        if mode == "darkroom-sweep":
            return _darkroom_sweep(plate, palette, controls, bands, envelope, amount * strength)
        return _prismatic_outline(plate, palette, controls, bands, envelope * amount * strength)
    if mode in ("orbital-squeeze", "relief-stamp"):
        envelope = {"off": 0., "lead": _ease(p) ** 1.25, "impact": 1.,
                    "tail": 1 - _ease(p), "rejoin": 0.}[phase]
        depth = amount * strength * envelope
        if not depth:
            return plate
        if mode == "orbital-squeeze":
            return _orbital_squeeze(plate, palette, controls, bands, depth)
        return _relief_stamp(plate, palette, controls, bands, depth)
    if mode == "spectral-caustics-artwork":
        attack = .18 * _ease(p) if phase == "lead" else (1 - _ease(p)) if phase == "tail" else 1
        # Source or continuous beat selects the wave phase along with seconds.
        return _caustics(plate, seconds + .06 * beat, bands, palette, seed, controls, strength * attack)
    if mode in GRID_REJOIN_IMPACT_MODES:
        pulse = {"off": 0, "lead": .26 * _ease(p), "impact": 1, "tail": (1 - _ease(p)) ** 1.2, "rejoin": 0}[phase]
        if phase == "tail" and timing.get("locked_rejoin"):
            pulse = .38 + .62 * pulse
        fracture = amount * strength * pulse
        if not fracture:
            return plate
        if mode == "tape-splice":
            return _tape_splice(plate, palette, seed, bands, controls, fracture)
        return _shatter(plate, bands, palette, seed, controls, fracture)
    if mode == "radial-punch":
        envelope = {"off": 0., "lead": .40*_ease(p)**1.7, "impact": 1.,
                    "tail": (1-_ease(p))**1.35, "rejoin": 0.}[phase]
        depth = envelope * amount * strength
        return _radial_punch(plate, palette, seed, bands, controls, depth) if depth else plate
    if mode == "light-relay":
        if phase in ("off", "rejoin") or not strength:
            return plate
        return _light_relay(plate, palette, controls, bands, phase, progress=p * (1 - controls["speed"]) + _ease(p) * controls["speed"], strength=strength)
    if mode == "accordion-fold":
        depth = {"off": 0., "lead": _ease(p) ** 1.4, "impact": 1.,
                 "tail": 1 - _ease(p), "rejoin": 0.}[phase] * amount * strength
        return _accordion_fold(plate, palette, controls, bands, depth) if depth else plate
    # Close through the first half of the lead, hold, then retract so the
    # actual hit frame shows an entirely open aperture.
    closure = _ease(p / .52) * (1 - _ease((p - .83) / .17)) if phase == "lead" else 0
    return _iris(plate, palette, seed, controls, closure * strength) if closure > 0 and strength > 0 else plate

"""Original procedural light overlays and two-plate transitions, evaluated without history."""

import math
from PIL import Image, ImageFilter

EDGES = {
    "electric_rim": (0.12, 0.56, 1.0),
    "rose_rim": (1, 0.12, 0.52),
    "spectrum_rim": None,
    "ember_rim": (1, 0.36, 0.035),
    "violet_rim": (0.64, 0.21, 1),
    "aurora_rim": (0.14, 0.94, 0.94),
}
WAVES = {"dot_meter", "capsule_meter", "braided_wave"}
PARTICLES = {"bubble_hearts", "pearl_bubbles", "pink_fireflies", "gilded_dust", "gold_rain"}
MODES = {m: "amount phase size frequency" for m in EDGES.keys() | WAVES}
MODES.update(
    {
        m: "amount phase size"
        for m in PARTICLES
        | {"silk_ribbons", "prismatic_streaks", "ink_streaks", "cobalt_plasma", "amber_plasma"}
    }
)
MODES = dict(sorted(MODES.items()))
JOINS = {
    "blackout_glitch",
    "quick_push",
    "velvet_fade",
    "luma_erase",
    "silk_warp",
    "amber_blast",
    "speed_dissolve",
    "cosine_fade",
    "black_hold",
} | set(
    "heart_tunnel violet_shock crimson_shock powder_burst powder_drift spin_zoom focus_snap lens_push flash_push rgb_tears channel_echo grain_fade fade_through_smoke cross_zoom whirl_in whirl_out".split()
)


def _hues(u):
    import numpy as np

    return np.stack([0.54 + 0.46 * np.cos(math.tau * (u + j / 3)) for j in range(3)], axis=-1)


def _light(m, x, y, aspect, t, size, frequency):
    import numpy as np

    s = 0.35 + 1.3 * size
    if m in EDGES or m in WAVES:
        u = x * math.tau * frequency
        if m in EDGES:
            edge = 0.5 - abs(y)
            if m == "electric_rim":
                wave = (0.5 + 0.5 * np.cos(u * 2.5 + t * 3)) ** 8 * (0.5 + 0.5 * np.sin(u * 0.31 - 3 * t))
            elif m == "rose_rim":
                wave = abs(np.sin(u * 0.4 + t) * np.cos(u * 0.8 - 3 * t))
            elif m == "spectrum_rim":
                wave = 0.25 + 0.25 * np.sin(u + 4 * t)
            elif m == "ember_rim":
                wave = 0.3 + 0.24 * np.sin(u * 0.53 - 4 * t) + 0.12 * np.cos(u * 1.2 + t)
            elif m == "violet_rim":
                wave = (0.5 + 0.5 * np.sin(u * 0.63 + t * 4)) ** 6
            else:
                wave = 0.2 + 0.35 * abs(np.sin(u * 2 + t) + np.sin(u * 5.1 - t * 3))
            gap = abs(edge - s * (0.012 + 0.094 * wave))
            power = np.exp(-gap * 185 / s) + 0.55 * np.exp(-gap * 40 / s) + 0.35 * np.exp(-edge * 30 / s)
            colour = _hues(x * 1.3 + 0.15 * t) if EDGES[m] is None else np.asarray(EDGES[m], dtype="f")
            return power[..., None] * colour
        pitch = 1 / (12 + frequency * 3)
        col = np.floor(x / pitch)
        wave = (0.5 + 0.5 * np.cos(col * 1.33 + t * 5)) * (0.6 + 0.4 * np.sin(col * 0.4 - 3 * t))
        height = s * (0.015 + 0.2 * wave)
        if m == "braided_wave":
            centre = 0.12 * s * np.sin(u * 0.42 + t * 4) * np.cos(u * 0.22 - t * 2)
            gap = abs(abs(y) - abs(centre * np.cos(u * 1.7 + t)))
            return (np.exp(-gap * 160) + 0.3 * np.exp(-gap * 38))[..., None] * np.array(
                [0.1, 1, 0.89], dtype="f"
            )
        dx = ((x / pitch) % 1 - 0.5) * pitch * aspect
        if m == "dot_meter":
            dy = (y / (pitch * aspect) + 0.5) % 1 - 0.5
            radius = np.hypot(dx / (pitch * aspect), dy)
            power = np.clip((0.42 - radius) * 12, 0, 1) * np.clip((height - abs(y)) * 150, 0, 1)
        else:
            gap = np.hypot(dx, np.maximum(abs(y) - height, 0))
            power = np.clip((pitch * aspect * 0.36 - gap) * 230, 0, 1)
        return power[..., None] * _hues(x * 0.85 + t * 0.08)
    if m in PARTICLES:
        # Hash neighbours in an aspect-correct grid. Cell identities persist during vertical travel.
        xx = x * aspect * 5 / s
        yy = y * 5 / s + t * (-2.4 if m == "gold_rain" else 0.56)
        power = np.zeros((y.shape[0], x.shape[1]), dtype="f")
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                ix = np.floor(xx) + i
                iy = np.floor(yy) + j
                z = np.sin(ix * 12.73 + iy * 71.1) * 45.21
                dx = xx - ix - 0.5 - 0.25 * np.sin(z + t)
                dy = yy - iy - 0.5 - 0.25 * np.cos(z)
                r = 0.055 + 0.14 * (0.5 + 0.5 * np.sin(z * 3))
                if m == "gilded_dust" or m == "gold_rain":
                    glow = np.exp(-1900 * (dx**2 + (dy * (0.26 if m == "gold_rain" else 1)) ** 2))
                    glow *= 0.35 + (0.65 * abs(2 * y) if m == "gilded_dust" else 0.6)
                else:
                    if m != "pearl_bubbles":
                        dy = dy + 0.65 * abs(dx) - 0.25 * r
                    dist = np.hypot(dx, dy)
                    glow = np.exp(-75 * abs(dist - r)) * (0.5 + 0.45 * np.sin(z + t * 2)) + 0.55 * np.exp(
                        -520 * ((dx + r * 0.6) ** 2 + (dy + r * 0.55) ** 2)
                    )
                    if m == "pink_fireflies":
                        glow = np.exp(-dist * 10) + 0.68 * np.clip((r - dist) * 35, 0, 1)
                power += glow
        colour = (
            (1, 0.69, 0.27)
            if m in ("gold_rain", "gilded_dust")
            else (1, 0.36, 0.68)
            if m == "pink_fireflies"
            else (0.85, 0.78, 1)
        )
        return power[..., None] * np.array(colour, dtype="f")
    if m == "silk_ribbons":
        bend = y - 0.48 * x - 0.075 * np.sin(6 * x + t)
        gap = abs(abs(bend) - 0.28)
        return (np.exp(-gap * 95 / s) + 0.38 * np.exp(-gap * 14 / s) * (1 + np.cos(142 * gap + t)))[
            ..., None
        ] * np.array([1, 0.79, 0.32], dtype="f")
    angle = np.arctan2(y, x * aspect)
    r = np.hypot(x * aspect, y)
    if m in ("prismatic_streaks", "ink_streaks"):
        rays = (0.5 + 0.5 * np.sin(131 * angle + 4 * t + np.sin(angle * 47))) ** 4
        power = np.clip((np.hypot(x, y) - 0.44 + 0.19 * rays) * 8 * s, 0, 1)
        return power[..., None] * (_hues(angle + t * 0.1) if m == "prismatic_streaks" else 1)
    ring = 0.35 * s + 0.046 * np.sin(8 * angle + t * 3) + 0.017 * np.cos(23 * angle - t * 7)
    gap = abs(r - ring)
    return (np.exp(-gap * 91) + 0.35 * np.exp(-gap * 17))[..., None] * np.array(
        [0.12, 0.53, 1] if m == "cobalt_plasma" else [1, 0.49, 0.08], dtype="f"
    )


def _screen(im, light):
    import numpy as np

    rgb = np.array(im.convert("RGB"), dtype="f")
    out = Image.fromarray(np.uint8(np.rint(rgb + (255 - rgb) * np.clip(light, 0, 1))))
    out.putalpha(im.getchannel("A"))
    return out


def render(im, c, t):
    import numpy as np
    from .optics import base

    strength = base(c, "optic_mix") * base(c, "optic_amount")
    if strength == 0:
        return im.copy()
    w, h = im.size
    out = Image.new("RGBA", im.size)
    for top in range(0, h, 96):
        end = min(h, top + 96)
        y, x = np.ogrid[top:end, :w]
        light = _light(
            c["optic"],
            (x.astype("f") + 0.5) / w - 0.5,
            (y.astype("f") + 0.5) / h - 0.5,
            w / h,
            t + base(c, "optic_phase"),
            base(c, "optic_size"),
            base(c, "optic_frequency"),
        )
        out.paste(_screen(im.crop((0, top, w, end)), strength * light), (0, top))
    return out


def _travel(im, style, p, envelope):
    import numpy as np
    from .effect_graph_spatial import render_mapped_with_alpha

    w, h = im.size

    def inverse(x, y, _):
        u = x + 0.5 - w * 0.5
        v = y + 0.5 - h * 0.5
        r = np.hypot(u, v) / math.hypot(w, h)
        angle = 0.0
        scale = 1.0
        if style in ("whirl_in", "whirl_out"):
            angle = (1 if style == "whirl_in" else -1) * envelope * 4 * np.maximum(0, 1 - r * 2) ** 2
        elif style == "spin_zoom":
            angle = envelope * (p - 0.5) * 3
            scale = 1 - 0.43 * envelope
        elif style == "lens_push":
            scale = 1 - 0.58 * envelope / (1 + 6 * r * r)
        elif style == "cross_zoom":
            scale = 1 - 0.75 * envelope * np.exp(-np.minimum(abs(u), abs(v)) / max(1, 0.13 * h))
        else:
            scale = 1 - 0.66 * envelope**3
        return (
            (u * np.cos(angle) - v * np.sin(angle)) * scale + w * 0.5 - 0.5,
            (v * np.cos(angle) + u * np.sin(angle)) * scale + h * 0.5 - 0.5,
        )

    return render_mapped_with_alpha(im, inverse, border="mirror")[0]


def join(left, right, style, p):
    import numpy as np

    if p <= 0:
        return left.copy()
    if p >= 1:
        return right.copy()
    a = math.sin(math.pi * p)
    w, h = left.size
    first, second = left.convert("RGBa"), right.convert("RGBa")

    def blend(q):
        return Image.blend(first, second, q).convert("RGBA")

    if style == "cosine_fade":
        return blend(0.5 - 0.5 * math.cos(p * math.pi))
    if style == "black_hold":
        image = left if p < 0.5 else right
        gain = max(0, 1 - min(p, 1 - p) * 2.5)
        rgb = image.convert("RGB").point(lambda v: v * gain)
        rgb.putalpha(Image.blend(left.getchannel("A"), right.getchannel("A"), p))
        return rgb
    if style == "velvet_fade":
        return blend(p**3 * (10 - 15 * p + 6 * p * p))
    if style == "speed_dissolve":
        return blend(p * p / (p * p + (1 - p) ** 2))
    if style == "quick_push":
        return _travel(blend(p), "quick_push", p, a**2)
    if style == "blackout_glitch":
        tile = join(left, right, "rgb_tears", p)
        rgb = tile.convert("RGB").point(lambda v: v * (1 - 0.96 * a**7))
        rgb.putalpha(tile.getchannel("A"))
        return rgb
    if style == "silk_warp":
        from .effect_graph_spatial import render_mapped_with_alpha

        def inverse(x, y, _):
            return x + 0.085 * w * a * np.sin(7 * y / h + p * 7), y + 0.045 * h * a * np.sin(
                9 * x / w - p * 4
            )

        return render_mapped_with_alpha(blend(p), inverse, border="mirror")[0]
    if style in ("spin_zoom", "lens_push", "flash_push", "cross_zoom", "whirl_in", "whirl_out"):
        im = _travel(blend(p * p * (3 - 2 * p)), style, p, a)
        if style == "flash_push":
            return _screen(im, 0.87 * a**10)
        if style == "spin_zoom":
            return im.convert("RGBa").filter(ImageFilter.GaussianBlur(0.018 * h * a**6)).convert("RGBA")
        return im
    if style == "focus_snap":
        return (
            Image.blend(first, second, np.clip((p - 0.36) / 0.28, 0, 1))
            .filter(ImageFilter.GaussianBlur(0.055 * h * a**9))
            .convert("RGBA")
        )
    if style == "fade_through_smoke":
        return _screen(blend(p * p * (3 - 2 * p)), 0.29 * a * a)
    out = Image.new("RGBA", left.size)
    rng = np.random.default_rng(7193)
    for top in range(0, h, 128):
        end = min(top + 128, h)
        box = (0, top, w, end)
        outgoing, incoming = first.crop(box), second.crop(box)
        yy, xx = np.ogrid[top:end, :w]
        x = (xx.astype("f") + 0.5) / w - 0.5
        y = (yy.astype("f") + 0.5) / h - 0.5
        u = x * w / h
        radius = np.hypot(u, y)
        theta = np.arctan2(y, u)

        def reveal(field):
            weight = np.clip(0.5 + (p - field) * 16, 0, 1)
            weight = p + a * a * (weight - p)
            return Image.composite(incoming, outgoing, Image.fromarray(np.uint8(255 * weight))).convert(
                "RGBA"
            )

        if style == "luma_erase":
            tile = reveal(
                0.65 * (x + 0.5) + 0.35 * np.asarray(outgoing.convert("RGBA").convert("L"), dtype="f") / 255
            )
        elif style == "amber_blast":
            field = np.hypot(x, y) * 1.38
            rays = (0.5 + 0.5 * np.cos(29 * theta + 4 * p)) ** 5
            tile = _screen(
                reveal(field),
                a
                * np.exp(-abs(field - p) * 6)[..., None]
                * (0.5 + rays[..., None])
                * np.array([1, 0.52, 0.07], dtype="f"),
            )
        elif style == "grain_fade":
            tile = reveal(rng.random((end - top, w), dtype="f"))
        elif style in ("rgb_tears", "channel_echo"):
            shift = 0.055 * w * a
            if style == "rgb_tears":
                shift = shift * np.sin(np.floor(y * 58) * 36 + 19 * p) ** 9 * 2
            tile = Image.blend(outgoing, incoming, p)
            rgba = np.asarray(tile, dtype="f")
            channels = []
            for k in range(3):
                sx = np.clip(xx + shift * (k - 1), 0, w - 1)
                ix = sx.astype(int)
                f = sx - ix

                def sample(channel):
                    line = rgba[..., channel]
                    return (1 - f) * line[yy - top, ix] + f * line[yy - top, np.minimum(ix + 1, w - 1)]

                alpha = sample(3)
                channels.append(np.divide(255 * sample(k), alpha, out=np.zeros_like(alpha), where=alpha > 0))
            tile = Image.fromarray(
                np.uint8(np.clip(np.rint(np.stack([*channels, rgba[..., 3]], axis=-1)), 0, 255))
            )
        elif style == "heart_tunnel":
            d = np.hypot(u, y + 0.61 * abs(u) - 0.09)
            field = d / max(0.8, w / h * 0.75)
            rings = (0.5 + 0.5 * np.cos(96 * d - 25 * p)) ** 5
            dim = Image.blend(outgoing, incoming, p).convert("RGBA")
            rgb = np.asarray(dim.convert("RGB"), dtype="f") * (1 - 0.89 * a**4)
            tile = Image.fromarray(np.uint8(rgb))
            tile.putalpha(dim.getchannel("A"))
            tile = _screen(
                tile,
                a**3
                * np.exp(-abs(field - 0.29) * 7)[..., None]
                * rings[..., None]
                * np.array([1, 0.14, 0.88], dtype="f"),
            )
        elif style in ("violet_shock", "crimson_shock"):
            edge = (
                radius / (0.5 * math.hypot(w / h, 1))
                + 0.033 * np.sin(21 * theta + 8 * p)
                + 0.02 * np.cos(49 * theta - 9 * p)
            )
            if style == "crimson_shock":
                edge += 0.063 * np.cos(9 * theta - 5 * p) + 0.021 * np.sin(67 * theta)
            gap = abs(edge - p)
            tint = [0.62, 0.15, 1] if style == "violet_shock" else [1, 0.11, 0.04]
            tile = _screen(
                reveal(edge),
                a * (np.exp(-gap * 35) + 0.36 * np.exp(-gap * 5))[..., None] * np.array(tint, dtype="f"),
            )
        else:
            cloud = (
                0.5
                + 0.22 * np.sin(13 * x + np.sin(y * 17) + p * 6)
                + 0.18 * np.cos(19 * y - 4 * p + np.cos(14 * x))
                + 0.07 * np.sin(55 * x + 28 * y)
            )
            if style == "powder_burst":
                field = np.hypot(x, y) * 1.34 + 0.33 * (cloud - 0.5)
                hue = theta / math.tau + 0.21 * cloud
            else:
                field = x + 0.5 + 0.55 * (cloud - 0.5)
                hue = cloud + 0.34 * p
            tile = _screen(reveal(field), a**3 * (0.36 + 0.64 * cloud[..., None]) * _hues(hue))
        out.paste(tile, (0, top))
    return out

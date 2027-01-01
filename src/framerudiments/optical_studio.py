"""Additional CPU optical operators, addressed by output time."""

import math

from . import optical_textures, optical_variants, optical_mattes
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

MODES = {
    "tilt_circle": "size x y softness",
    "tilt_band": "size x y softness angle",
    "edge_blur": "size softness",
    "box_blur": "size",
    "grain_blur": "size phase",
    "bokeh": "size phase",
    "zoom_focus": "size softness x y",
    "anamorphic": "x y angle spread softness size",
    "sun_rays": "x y spread phase",
    "vortex_rings": "frequency phase size angle softness",
    "pendulum": "angle frequency phase",
    "vcr": "phase spread",
    "scanlines": "phase frequency",
    "grain": "phase",
    "gradient": "angle spread",
    "strobe": "phase frequency",
    "expose": "",
    "duotone": "angle",
    "sepia": "",
    "blue_tint": "",
    "cartoon": "size",
    "pencil": "size",
    "oil": "size",
    "metal": "angle",
    "poster": "size",
    "emboss": "",
    "mirror_x": "",
    "mosaic": "size",
    "mirror_tile": "size",
    "perspective_tile": "size x y",
    "fisheye": "size x y",
    "magnify": "size x y",
    "kaleido": "size angle",
    "twist_blur": "size angle phase",
    "liquid_split": "phase spread",
    "rgb_shadow": "x y",
    "rgb_stroke": "spread",
    "rgb_sweep": "phase angle spread",
    "flash_zoom": "phase frequency",
    "breathe": "phase frequency",
    "swing_zoom": "phase frequency angle",
    "arc_slide": "phase angle",
    "film_roll": "phase",
    "fly_out": "phase angle",
    "vertical_stretch": "phase frequency",
    "shock_ring": "phase size softness",
    "lightning": "phase x y",
    "sparkles": "phase size sparkle_density",
    "petals": "phase size",
    "snow": "phase size",
    "fog": "phase size",
    "audio_bars": "phase frequency",
    "vignette": "size softness",
    "split_focus": "size angle",
    "colour_focus": "angle spread",
    "light_trail": "phase angle spread",
    "halftone": "size angle",
    "checker": "size",
    "film_bars": "size",
    "progress_bar": "size",
    "crosshatch": "size angle",
}
MODES = {k: ("amount " + v).strip() for k, v in MODES.items()}
MODES.update(optical_textures.MODES)
MODES.update(optical_variants.MODES)
MODES.update(optical_mattes.MODES)
JOINS = optical_variants.JOINS | set(
    "colour_distance random_dissolve glitch_dissolve double_zoom flashback fast_blur_zoom glitter holi neon_mosaic phantom_in phantom_out phantom_up push_pull rgb_bloom rgb_spin shake_zoom wormhole doorway pinwheel pixel_steps roll_clockwise skew_split reverse_black colour_violet evaporate shutter slide_push drop_in round_pull spiral_wipe light_pass shape_split".split()
)


def grid(w, h, c):
    import numpy as np

    yy, xx = np.ogrid[:h, :w]
    return (xx.astype("f") + 0.5) / w - 0.5 - c.get("optic_x", 0), (yy.astype("f") + 0.5) / h - 0.5 - c.get(
        "optic_y", 0
    )


def mask(v):
    import numpy as np

    return Image.fromarray(np.uint8(np.clip(v * 255, 0, 255)))


def render(im, c, t):
    import numpy as np
    from .effect_graph_spatial import render_mapped_with_alpha
    from .optics import base

    def value(k):
        return base(c, "optic_" + k)

    m = c["optic"]
    if m in optical_mattes.MODES:
        return optical_mattes.render(im, c, t)
    if m in optical_variants.MODES:
        return optical_variants.render(im, c, t)
    if m in optical_textures.MODES:
        return optical_textures.render(im, c, t)
    a = value("amount")
    mix = value("mix")
    if not mix or not a or (m=="sparkles" and not value("sparkle_density")):
        return im.copy()
    w, h = im.size
    t += value("phase")
    freq = value("frequency")
    size = value("size")
    soft = value("softness")
    spread = value("spread")
    theta = math.radians(value("angle"))
    co, si = math.cos(theta), math.sin(theta)
    x, y = grid(w, h, c)
    u = x * co + y * si
    v = y * co - x * si
    r = np.hypot(x * w / h, y)
    src = im.convert("RGBa")
    rgb = src.convert("RGBA").convert("RGB")

    def blend(out, strength=a):
        return Image.blend(src, out, mix * strength).convert("RGBA")

    def colour(out):
        out.putalpha(im.getchannel("A"))
        return blend(out.convert("RGBa"))

    def light(power, tint):
        return colour(
            ImageChops.screen(
                rgb, Image.composite(Image.new("RGB", im.size, tint), Image.new("RGB", im.size), mask(power))
            )
        )

    def blur(p, s):
        return p.filter(ImageFilter.GaussianBlur(min(100, s)))

    if m in ("tilt_circle", "tilt_band", "edge_blur", "zoom_focus", "split_focus"):
        d = {
            "tilt_circle": r,
            "tilt_band": abs(v),
            "edge_blur": np.maximum(abs(x), abs(y)),
            "zoom_focus": r,
            "split_focus": u + 0.5,
        }[m]
        field = mask((d - size * 0.5) / (0.002 + soft * 0.4))
        p = blur(src, 0.024 * w * a)
        if m == "zoom_focus":
            from .optics import render as optic

            p = optic(p.convert("RGBA"), dict(optic="mini_zoom", optic_amount=a * 0.35)).convert("RGBa")
        return blend(Image.composite(p, src, field))
    if m in (
        "vcr",
        "fisheye",
        "magnify",
        "kaleido",
        "mirror_tile",
        "perspective_tile",
        "liquid_split",
        "twist_blur",
        "shock_ring",
        "vertical_stretch",
        "film_roll",
        "arc_slide",
        "fly_out",
        "pendulum",
        "swing_zoom",
        "breathe",
        "flash_zoom",
    ):

        def inverse(xx, yy, field):
            cx, cy = c.get("optic_x", 0), c.get("optic_y", 0)
            dx = (xx + 0.5) / w - 0.5 - cx
            dy = (yy + 0.5) / h - 0.5 - cy
            dist = np.hypot(dx * w / h, dy)
            osc = math.sin(math.tau * t * freq)
            if m == "vcr":
                dx += a * (
                    0.003 * np.sin(yy * 0.78 + t * 37) + 0.075 * np.exp(-400 * (dy + 0.5 - t % 1) ** 2)
                )
            elif m == "liquid_split":
                dx += a * spread * 0.14 * np.sin(dy * 22 + t * 6)
                dy += a * spread * 0.06 * np.cos(dx * 15 + t * 4)
            elif m in ("fisheye", "magnify", "shock_ring"):
                if m == "shock_ring":
                    scale = 1 + 0.2 * a * np.exp(
                        -(((dist - (t % 1) * (0.4 + size)) / (0.01 + soft * 0.2)) ** 2)
                    )
                else:
                    fall = np.clip(1 - dist / (0.04 + size), 0, 1)
                    scale = 1 - 0.72 * a * (fall**2 if m == "fisheye" else fall * fall * (3 - 2 * fall))
                dx *= scale
                dy *= scale
            elif m in ("mirror_tile", "perspective_tile"):
                factor = 1 + size * 6
                if m == "perspective_tile":
                    factor /= np.maximum(0.12, 1 + cx * dx + cy * dy)
                dx *= factor
                dy *= factor
            elif m == "kaleido":
                sector = math.pi / (2 + int(12 * size))
                phi = abs((np.arctan2(dy, dx * w / h) + theta + sector) % (2 * sector) - sector)
                dx, dy = dist * np.cos(phi) * h / w, dist * np.sin(phi)
            elif m == "vertical_stretch":
                dy /= 1 + 0.55 * a * osc
            elif m == "film_roll":
                dy += t
            elif m in ("arc_slide", "fly_out"):
                f = (t % 1) if m == "fly_out" else 1 - t % 1
                dx -= f * co
                dy -= f * si + (0.32 * math.sin(math.pi * f) if m == "arc_slide" else 0)
            else:
                spin = 0
                zoom = 1
                if m == "twist_blur":
                    spin = a * (theta + 2) * np.exp(-dist / (size + 0.02)) * math.sin(3 * t)
                if m in ("pendulum", "swing_zoom"):
                    spin = (theta or 0.32) * a * osc
                if m in ("swing_zoom", "breathe", "flash_zoom"):
                    zoom += a * (1 + osc) * 0.3
                dx, dy = (
                    (dx * np.cos(spin) + dy * h / w * np.sin(spin)) / zoom,
                    (dy * np.cos(spin) - dx * w / h * np.sin(spin)) / zoom,
                )
            return (dx + 0.5 + cx) * w - 0.5, (dy + 0.5 + cy) * h - 0.5

        border = (
            "transparent"
            if m in ("arc_slide", "fly_out")
            else "repeat"
            if m in ("film_roll", "vcr")
            else "mirror"
        )
        moved = render_mapped_with_alpha(im, inverse, border=border)[0]
        if m == "twist_blur":
            moved = blur(moved.convert("RGBa"), w * 0.009 * a).convert("RGBA")
        if m == "flash_zoom":
            moved = Image.blend(
                moved,
                Image.new("RGBA", im.size, "white"),
                a * (0.5 + 0.5 * math.sin(math.tau * t * freq)) ** 6,
            )
        if m in ("vcr", "liquid_split"):
            from .optics import render as optic

            moved = optic(moved, dict(optic="rgb_split", optic_spread=spread * a * 0.25))
            if m == "vcr":
                moved = render(moved, dict(optic="scanlines", optic_amount=a * 0.42), t)
        return blend(
            moved.convert("RGBa"),
            a
            if m in ("mirror_tile", "perspective_tile", "kaleido", "film_roll", "arc_slide", "fly_out")
            else 1,
        )
    if m == "mirror_x":
        return blend(ImageOps.mirror(src))
    if m == "box_blur":
        return blend(src.filter(ImageFilter.BoxBlur(w * size * 0.04)))
    if m == "mosaic":
        step = 1 + int(w * 0.08 * size)
        return blend(
            src.resize((max(1, w // step), max(1, h // step)), Image.Resampling.BOX).resize(
                (w, h), Image.Resampling.NEAREST
            )
        )
    if m in ("grain", "grain_blur", "fog"):
        rng = np.random.default_rng(math.floor(t * 60) % 2**32 if m != "fog" else 35)
        if m == "fog":
            n = Image.fromarray(rng.integers(0, 256, (18, 32), dtype="uint8")).resize(
                im.size, Image.Resampling.BICUBIC
            )
            return light(
                np.asarray(blur(ImageChops.offset(n, int(w * t * 0.05), 0), w * (0.01 + size * 0.08))) / 290,
                (210, 225, 255),
            )
        noise = Image.fromarray(rng.integers(0, 256, (h, w), dtype="uint8")).convert("RGB")
        return colour(
            ImageChops.add(blur(rgb, w * size * 0.012) if m == "grain_blur" else rgb, noise, 1, -128)
        )
    if m in ("sepia", "blue_tint", "duotone", "metal"):
        grey = rgb.convert("L")
        if m == "metal":
            grey = grey.point([int(127 + 120 * math.cos(i * 0.075 + theta)) for i in range(256)])
        tint = {"sepia": (255, 226, 163), "blue_tint": (100, 185, 255), "metal": (219, 234, 255)}.get(
            m, tuple(round(150 + 100 * math.cos(theta + j * 2.094)) for j in range(3))
        )
        return colour(ImageOps.colorize(grey, (18, 10, 17), tint))
    if m == "colour_focus":
        hch = rgb.convert("HSV").getchannel(0)
        keep = hch.point(
            [
                255 if abs((i / 256 - theta / math.tau + 0.5) % 1 - 0.5) <= spread * 0.5 else 0
                for i in range(256)
            ]
        )
        return colour(Image.composite(rgb, rgb.convert("L").convert("RGB"), keep))
    if m == "emboss":
        return colour(rgb.filter(ImageFilter.EMBOSS))
    if m == "oil":
        return colour(rgb.filter(ImageFilter.ModeFilter(3 + 2 * int(3 * size))))
    if m in ("pencil", "cartoon", "poster"):
        edge = rgb.convert("L").filter(ImageFilter.FIND_EDGES)
        if m == "pencil":
            return colour(ImageOps.invert(edge.point(lambda n: n * (1 + size * 5))).convert("RGB"))
        out = ImageOps.posterize(rgb, 1 + int(6 * size))
        if m == "cartoon":
            out.paste((0, 0, 0), mask=edge.point(lambda n: 255 if n > 45 else 0))
        return colour(out)
    if m in ("rgb_shadow", "rgb_stroke", "rgb_sweep"):
        d = int(w * 0.03 * spread)
        if m == "rgb_shadow":
            dx, dy = round(w * value("x")), round(h * value("y"))
            red, green, blue = rgb.split()
            return colour(
                Image.merge("RGB", (ImageChops.offset(red, dx, dy), green, ImageChops.offset(blue, -dx, -dy)))
            )
        edge = rgb.convert("L").filter(ImageFilter.FIND_EDGES)
        stroke = Image.merge("RGB", (ImageChops.offset(edge, d, 0), edge, ImageChops.offset(edge, -d, 0)))
        if m == "rgb_sweep":
            stroke = Image.composite(
                stroke, Image.new("RGB", im.size), mask(np.exp(-abs(u + 0.5 - t % 1) * 12))
            )
        return colour(ImageChops.screen(rgb, stroke))
    if m == "vignette":
        return colour(
            Image.composite(Image.new("RGB", im.size), rgb, mask((r - size * 0.55) / (0.01 + soft * 0.6)))
        )
    if m in ("strobe", "expose"):
        # Bounded, low-contrast exposure variation.
        return colour(
            rgb.point(lambda n: n * (1.8 if m == "expose" else 1 + 0.16 * math.sin(t * freq * math.tau)))
        )
    if m == "scanlines":
        return colour(
            Image.composite(
                rgb,
                Image.new("RGB", im.size),
                mask(0.55 + 0.45 * np.cos((y * h + t * 24) * math.tau / (2 + freq * 0.05)) + 0 * x),
            )
        )
    if m == "gradient":
        return colour(ImageOps.colorize(mask(0.5 + u / (0.01 + spread)), (12, 9, 60), (255, 135, 65)))
    if m == "anamorphic":
        return light(
            np.exp(-abs(v) / (0.001 + 0.024 * soft) - abs(u) / (0.03 + spread))
            + np.exp(-r / (0.01 + 0.1 * size)),
            (100, 190, 255),
        )
    if m == "sun_rays":
        return light(
            np.maximum(0, np.sin(np.arctan2(y, x) * (6 + spread * 34) + t)) ** 4 * np.exp(-r * 3),
            (255, 229, 180),
        )
    if m == "vortex_rings":
        return light(
            np.maximum(0, np.cos(r * freq * 8 + theta * np.arctan2(y, x) - 6 * t)) ** (1 + 10 * (1 - soft))
            * np.exp(-r / (0.05 + size)),
            (105, 214, 255),
        )
    if m == "light_trail":
        return light(np.exp(-abs(v - 0.23 * np.sin(u * 9 + t * 4)) / (0.003 + spread * 0.07)), (255, 118, 30))
    if m in ("halftone", "checker", "crosshatch"):
        z = 3 + size * 18
        b = np.sin(u * w / z * math.tau)
        d = np.sin(v * h / z * math.tau)
        if m == "checker":
            return colour(Image.composite(rgb, Image.new("RGB", im.size), mask(b * d > 0)))
        lum = np.asarray(rgb.convert("L")) / 255
        return colour(
            mask(lum > ((b + d + 2) / 4 if m == "halftone" else np.minimum(abs(b), abs(d)))).convert("RGB")
        )
    if m in ("film_bars", "progress_bar"):
        out = rgb.copy()
        draw = ImageDraw.Draw(out)
        if m == "film_bars":
            pad = round(h * 0.4 * size)
            if pad:
                for y0 in (0, h - pad):
                    draw.rectangle((0, y0, w, y0 + pad - 1), "black")
        else:
            draw.rectangle((0, h - max(1, int(h * 0.1 * size)), int(w * a), h), "white")
            out.putalpha(im.getchannel("A"))
            return blend(out.convert("RGBa"), 1)
        return colour(out)
    layer = Image.new("RGB", im.size)
    draw = ImageDraw.Draw(layer)
    rng = np.random.default_rng(392)
    if m == "lightning":
        points = [
            (
                w * (0.5 + value("x") + math.sin(i * 31 + math.floor(t * 15)) * 0.05 + i / 30 * value("y")),
                i * h / 30,
            )
            for i in range(31)
        ]
        draw.line(points, "white", max(1, w // 400))
    elif m == "audio_bars":
        for j in range(32):
            amp = 0.16 + 0.7 * abs(math.sin(t * freq + j * 0.25))
            draw.rectangle((j * w / 32, h * (1 - amp), (j + 0.8) * w / 32, h), (44, 211, 255))
    elif m in ("sparkles", "snow", "petals", "bokeh"):
        for i, (px, py, s) in enumerate(rng.random((round(120*value("sparkle_density")) if m=="sparkles" else 120, 3))):
            xx = (px + 0.035 * math.sin(i + t)) % 1 * w
            yy = ((py + t * (0.04 + 0.16 * s)) % 1) * h
            radius = 1 + size * w * 0.022 * s
            if m == "sparkles":
                radius *= 0.5 + 0.5 * math.sin(i + 7 * t)
                draw.line((xx - radius, yy, xx + radius, yy), "white")
                draw.line((xx, yy - radius, xx, yy + radius), "white")
            elif m == "petals":
                draw.ellipse(
                    (xx - radius, yy - radius * 0.45, xx + radius, yy + radius * 0.45), (255, 80, 136)
                )
            else:
                radius *= 0.25 if m == "snow" else 2
                draw.ellipse(
                    (xx - radius, yy - radius, xx + radius, yy + radius),
                    "white" if m == "snow" else (116, 87, 47),
                )
    else:
        raise ValueError("unsupported studio mode")
    return colour(
        ImageChops.screen(
            blur(rgb, w * 0.013 * size) if m == "bokeh" else rgb, ImageChops.add(layer, blur(layer, w * 0.01))
        )
    )


def join(left, right, style, p):
    import numpy as np
    from .optics import render as apply

    if style in optical_variants.JOINS:
        return optical_variants.join(left, right, style, p)

    w, h = left.size
    a = math.sin(math.pi * p)

    def fx(im, m, **kwargs):
        return apply(im, {"optic": m, "optic_amount": a, **{"optic_" + k: v for k, v in kwargs.items()}}, p)

    def blend(first, second, t):
        return Image.blend(first.convert("RGBa"), second.convert("RGBa"), t).convert("RGBA")

    if style in (
        "colour_distance",
        "random_dissolve",
        "glitter",
        "holi",
        "neon_mosaic",
        "doorway",
        "pinwheel",
        "skew_split",
        "evaporate",
        "shutter",
    ):
        x, y = grid(w, h, {})
        rng = np.random.default_rng(55)
        if style == "colour_distance":
            diff = ImageChops.difference(left.convert("RGBa"), right.convert("RGBa"))
            field = np.linalg.norm(np.asarray(diff, dtype="f"), axis=-1) / 510
            # Keep the reveal monotonic for every distance, even on flat plates.
            weight = p + p * (1 - p) * (1 - 2 * field)
            return Image.composite(right.convert("RGBa"), left.convert("RGBa"), mask(weight)).convert("RGBA")
        elif style == "doorway":
            field = abs(2 * x) + 0 * y
        elif style == "pinwheel":
            field = (np.arctan2(y, x) * 4 / math.tau) % 1
        elif style == "skew_split":
            field = np.clip(abs(x + 0.28 * y) * 1.55, 0, 1)
        elif style == "shutter":
            field = ((x + 0.5) * 10) % 1 + 0 * y
        elif style == "evaporate":
            field = 0.8 * (0.5 - y) + 0.2 * rng.random((h, w), dtype="f")
        elif style == "holi":
            field = np.clip(
                np.hypot(x, y) + 0.24 * np.sin(x * 12 + y * 6) + 0.2 * rng.random((h, w), dtype="f"), 0, 1
            )
        elif style == "neon_mosaic":
            field = np.asarray(
                Image.fromarray(rng.random((12, 20), dtype="f")).resize((w, h), Image.Resampling.NEAREST)
            )
        else:
            field = rng.random((h, w), dtype="f")
        d = 1.12 * p - 0.06 - field
        out = Image.composite(right.convert("RGBa"), left.convert("RGBa"), mask(0.5 + d * 10)).convert("RGBA")
        if style in ("glitter", "neon_mosaic", "holi"):
            tint = {"glitter": "#ffd55b", "neon_mosaic": "cyan", "holi": "#ff3377"}[style]
            layer = Image.new("RGBA", out.size, tint)
            layer.putalpha(out.getchannel("A"))
            out = Image.composite(layer, out, mask(a * np.exp(-abs(d) * 29)))
        return out
    if style in ("slide_push", "drop_in"):

        def translate(image, f):
            return (
                image.convert("RGBa")
                .transform(
                    left.size,
                    Image.Transform.AFFINE,
                    (1, 0, w * f if style == "slide_push" else 0, 0, 1, -h * f if style == "drop_in" else 0),
                    Image.Resampling.BILINEAR,
                )
                .convert("RGBA")
            )

        return Image.alpha_composite(translate(left, p), translate(right, p - 1))
    if style in ("round_pull", "spiral_wipe", "shape_split", "light_pass"):
        x, y = grid(w, h, {})
        r = np.hypot(x, y)
        if style == "light_pass":
            field = x + 0.5 + 0 * y
        elif style == "shape_split":
            field = abs(x) + abs(y)
        elif style == "round_pull":
            field = 1 - r * 1.414
        else:
            field = (np.arctan2(y, x) / math.tau + r * 1.5) % 1
        dist = p * 1.1 - 0.05 - field
        if style == "round_pull":
            left = fx(left, "transform", scale_x=1 - 0.6 * p, scale_y=1 - 0.6 * p, x=0, y=0)
        out = Image.composite(right.convert("RGBa"), left.convert("RGBa"), mask(0.5 + 10 * dist)).convert(
            "RGBA"
        )
        if style == "light_pass":
            glow = Image.new("RGBA", left.size, "#ffe2a3")
            glow.putalpha(out.getchannel("A"))
            return Image.composite(glow, out, mask(a * np.exp(-20 * abs(dist))))
        return out
    if style == "reverse_black":
        side = left if p < 0.5 else right
        return blend(fx(side, "invert"), Image.new("RGBA", left.size, "black"), a**4)
    if style in (
        "phantom_in",
        "phantom_out",
        "phantom_up",
        "double_zoom",
        "push_pull",
        "flashback",
        "roll_clockwise",
        "rgb_spin",
        "shake_zoom",
        "fast_blur_zoom",
        "wormhole",
    ):

        def turn(im, t):
            z = 1 + abs(t) * 0.85
            angle = 0
            dx = dy = 0
            if style == "phantom_out":
                z = 1 / (1 + abs(t) * 0.5)
            if style == "phantom_up":
                dy = -t * 0.35
            if style == "double_zoom":
                z = 1 + 0.7 * abs(math.sin(math.tau * t))
            if style == "push_pull":
                dx = -t * 0.4
            if style in ("roll_clockwise", "rgb_spin"):
                angle = t * 360
            if style == "shake_zoom":
                dx = 0.06 * math.sin(t * 45) * a
            return fx(im, "transform", scale_x=z, scale_y=z, x=dx, y=dy, angle=angle)

        left, right = turn(left, p), turn(right, p - 1)
    out = blend(left, right, p)
    if style == "pixel_steps":
        return fx(out, "mosaic", size=a)
    if style == "glitch_dissolve":
        return fx(out, "vcr")
    if style == "rgb_spin":
        return fx(out, "rgb_split", spread=a)
    if style == "fast_blur_zoom":
        return fx(out, "zoom_blur")
    if style == "wormhole":
        return fx(fx(out, "vortex"), "vortex_rings")
    if style == "flashback":
        return fx(fx(out, "sepia"), "expose")
    if style == "rgb_bloom":
        return fx(fx(out, "highlight"), "chromatic_zoom")
    if style == "colour_violet":
        layer = Image.new("RGBA", out.size, "#b842ed")
        layer.putalpha(out.getchannel("A"))
        return blend(out, layer, 0.72 * a**4)
    if style.startswith("phantom_"):
        return fx(out, "ghost", x=0.11 * a, y=-0.05 * a)
    return out

"""Alpha-driven cutout, texture and illustration operators. No segmentation inference."""

import math
from .color_correction import CONTROLS
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

MODES = {
    "plane": "pitch yaw angle size x y",
    "point_light": "size x y softness warmth",
    "frame_border": "size angle",
    "engraving": "size frequency angle",
    "selective_colour": "size x y softness",
    "light_balance": "shadows highlights",
    "grade": "contrast saturation exposure warmth gamma",
    "color_correction": " ".join(CONTROLS),
    "swap_rb": "",
    "channel_blur": "red_blur green_blur blue_blur",
    "tone_curves": "",
    "hue_curves": "",
    "sharpen": "sharpness",
    "color_wheels": "",
    "zone_grade": "",
    "cube_strip": "size",
    "auto_levels": "size",
    "equalize": "",
    "mono": "",
    "clarity": "size",
    "smooth_skin": "size softness",
    "denoise": "size softness",
    "blinds": "size angle",
    "ribbon": "phase size angle",
    "disc": "size angle",
    "diamonds": "size angle",
    "scales": "size angle",
    "bubbles": "phase size",
    "planet": "x y size phase",
    "neon_outline": "size softness phase",
    "ember_outline": "size phase",
    "paper_outline": "size phase",
    "rainbow_outline": "size phase",
    "ink_outline": "size phase",
    "stacked_outline": "size",
    "silhouette": "",
    "thermal": "phase",
    "neon_shadow": "size phase x y",
    "split_light": "angle",
    "afterglow": "spread phase",
    "disperse": "spread phase",
    "shadow_echo": "spread phase",
    "colour_echo": "spread phase",
    "depth_haze": "size",
    "depth_focus": "size softness",
    "stained_glass": "size",
    "ascii": "size",
    "woven": "size angle",
    "jigsaw": "size",
    "frost": "size phase",
    "ink": "size",
    "waveform_ring": "frequency phase size",
    "rain": "phase size",
    "gradient_wash": "phase angle",
    "burst_lines": "phase size",
    "film_scratches": "phase size",
    "spotlight": "size softness x y",
    "tunnel": "phase size angle",
    "lens_facets": "size angle",
    "lightning_edge": "phase size",
    "rose_shower": "phase size",
    "crystal": "size angle",
    "wind_smear": "size angle",
    "heart_iris": "size",
    "halos": "size phase",
    "prism_flares": "size angle phase",
    "rolling_shutter": "phase frequency",
    "colour_bands": "angle frequency phase",
    "palette_cycle": "phase frequency",
}
MODES = {name: ("amount " + controls).strip() for name, controls in MODES.items()}


def render(im, c, t):
    import numpy as np
    from .optics import base
    from .optical_studio import grid, mask
    from .effect_graph_spatial import render_mapped_with_alpha

    def v(k):
        return base(c, "optic_" + k)

    m = c["optic"]
    a = v("amount") * v("mix")
    if not a:
        return im.copy()
    if m == "swap_rb":
        r, g, b, alpha = im.split()
        swapped = Image.merge("RGBA", (b, g, r, alpha))
        return swapped if a == 1 else Image.blend(im, swapped, a)
    if m == "channel_blur":
        # Convolve premultiplied channel and coverage together; normalize
        # independent RGB radii without smearing hidden RGB into visible pixels.
        radii = [v(k) for k in ("red_blur", "green_blur", "blue_blur")]
        if not any(radii):
            return im.copy()
        alpha=im.getchannel("A")
        channels=[]
        for name,radius in zip("RGB",radii,strict=True):
            original=im.getchannel(name)
            if not radius:
                channels.append(original)
                continue
            with ImageChops.multiply(original,alpha) as premul, premul.filter(ImageFilter.GaussianBlur(radius)) as blurred, alpha.filter(ImageFilter.GaussianBlur(radius)) as coverage:
                av=np.asarray(coverage,dtype=np.float32)
                cv=np.asarray(blurred,dtype=np.float32)
                prior=np.asarray(original,dtype=np.float32)
                resolved=np.divide(cv*255,av,out=prior.copy(),where=av>0)
                result=np.uint8(np.rint(np.clip(prior*(1-a)+resolved*a,0,255)))
                result=np.where(np.asarray(alpha)>0,result,np.asarray(original))
                channels.append(Image.fromarray(result))
            original.close()
        output=Image.merge("RGBA",(*channels,alpha))
        for channel in (*channels,alpha):
            channel.close()
        return output
    if m == "color_correction":
        from .color_correction import color_correction
        return color_correction(im, {k: v(k) for k in CONTROLS}, mix=a)
    if m == "tone_curves":
        from .tone_curves import ToneCurves
        return ToneCurves(c["optic_curves"]).apply(im,mix=a) if "optic_curves" in c else im.copy()
    if m == "zone_grade":
        from .zone_grade import zone_grade
        return zone_grade(im, c.get("optic_zone_grade", {}), mix=a)
    if m == "color_wheels":
        from .color_wheels import color_wheels
        return color_wheels(im, c.get("optic_color_wheels", {}), mix=a)
    if m == "sharpen":
        from .sharpen import sharpen
        return sharpen(im, {"strength": v("sharpness") * a})
    if m == "hue_curves":
        from .hue_curves import HueCurves
        return HueCurves(c["optic_hue_curves"]).apply(im,mix=a) if "optic_hue_curves" in c else im.copy()
    t += v("phase")
    w, h = im.size
    s = v("size")
    rad = 1 + int(min(15, s * w * 0.009))
    alpha = im.getchannel("A")
    src = im.convert("RGBa")
    rgb = src.convert("RGBA").convert("RGB")
    grey = rgb.convert("L")
    x, y = grid(w, h, c)
    theta = math.radians(v("angle"))
    co, si = math.cos(theta), math.sin(theta)
    u = x * co + y * si
    z = y * co - x * si
    r = np.hypot(x * w / h, y)

    def finish(p):
        if p.mode == "RGB":
            p.putalpha(alpha)
        return Image.blend(src, p.convert("RGBa"), a).convert("RGBA")

    def palette(f):
        return Image.merge("RGB", tuple(mask(0.5 + 0.5 * np.cos(f + j * 2.094)) for j in range(3)))

    def shifted(p, dx, dy):
        return (
            p.convert("RGBa")
            .transform(
                im.size, Image.Transform.AFFINE, (1, 0, -dx * w, 0, 1, -dy * h), Image.Resampling.BILINEAR
            )
            .convert("RGBA")
        )

    def behind(light, matte):
        light.putalpha(matte)
        return finish(Image.alpha_composite(light, im))

    if m.endswith("_outline") or m == "lightning_edge":
        border = alpha.filter(ImageFilter.MaxFilter(2 * rad + 1))
        if m == "stacked_outline":
            layer = Image.new("RGBA", im.size)
            for j, col in [(3, "#e63494"), (2, "#341c78"), (1, "#19d7ee")]:
                band = Image.new("RGBA", im.size, col)
                band.putalpha(alpha.filter(ImageFilter.MaxFilter(2 * min(21, j * rad) + 1)))
                layer = Image.alpha_composite(layer, band)
            return finish(Image.alpha_composite(layer, im))
        phase = t * 5
        if m in ("ink_outline", "paper_outline"):
            noise = np.random.default_rng(int(t * 12) % 2**32).integers(0, 256, (h, w), dtype="uint8")
            border = ImageChops.multiply(border, Image.fromarray(np.maximum(noise, 110)))
            return behind(Image.new("RGB", im.size, "ivory" if m == "paper_outline" else "#27212d"), border)
        if m == "ember_outline":
            border = ImageChops.lighter(border, shifted(border.convert("RGBA"), 0, -0.02).getchannel(0))
            tint = ImageOps.colorize(
                mask(0.55 + 0.45 * np.sin(60 * x + 10 * y + phase)), "#cf1c03", "#fff667"
            )
        elif m == "lightning_edge":
            tint = Image.new("RGB", im.size, "#81ebff")
            border = ImageChops.multiply(border, mask(0.65 + 0.35 * np.sin(85 * x + 127 * y + phase)))
        else:
            tint = (
                palette(phase + 9 * u)
                if m == "rainbow_outline"
                else Image.new("RGB", im.size, (50, 180 + int(60 * math.sin(phase)), 255))
            )
            if m == "neon_outline":
                border = border.filter(ImageFilter.GaussianBlur(rad * v("softness")))
        return behind(tint, border)
    if m == "silhouette":
        return finish(Image.new("RGB", im.size, "#10091e"))
    if m == "thermal":
        return finish(palette(4 * np.asarray(grey, dtype="f") / 255 + t))
    if m == "neon_shadow":
        tint = palette(u * 3 + t * 4)
        tint.putalpha(alpha.filter(ImageFilter.GaussianBlur(rad)))
        return finish(Image.alpha_composite(shifted(tint, v("x"), v("y")), im))
    if m == "split_light":
        return finish(ImageChops.screen(rgb, ImageOps.colorize(mask(0.5 + u), "#402199", "#c48a11")))
    if m in ("afterglow", "disperse", "colour_echo", "shadow_echo"):
        out = Image.new("RGBA", im.size)
        for j in range(5, 0, -1):
            d = v("spread") * 0.12 * j
            dx = -d * (1 + 0.3 * math.sin(t * 4))
            dy = 0
            if m == "disperse":
                dx, dy = d * math.cos(j * 2.4 + t), d * math.sin(j * 2.4 + t)
            ghost = rgb.copy()
            if m == "colour_echo":
                ghost = ImageOps.colorize(grey, "black", ("#ff0077", "#66fffa", "#ffb23e")[j % 3])
            if m == "shadow_echo":
                ghost = Image.new("RGB", im.size, "#110826")
            if m == "afterglow":
                ghost = ImageChops.screen(ghost, ghost).filter(ImageFilter.GaussianBlur(j))
            ghost.putalpha(alpha.point(lambda n: n * (6 - j) / 7))
            out = Image.alpha_composite(out, shifted(ghost, dx, dy))
        return finish(Image.alpha_composite(out, im))
    if m in ("depth_haze", "depth_focus"):
        # Luma proxy unless a true depth matte is supplied by a parent graph.
        field = np.asarray(c.get("_depth", grey), dtype="f") / 255
        if m == "depth_haze":
            return finish(Image.composite(Image.new("RGB", im.size, "#b9d9eb"), rgb, mask((1 - field) * s)))
        return finish(
            Image.composite(
                src.filter(ImageFilter.GaussianBlur(w * 0.015)),
                src,
                mask(abs(field - s) / (0.02 + v("softness"))),
            ).convert("RGBA")
        )
    if m == "grade":
        from PIL import ImageEnhance

        # Signed controls around a neutral factory setting.
        out = ImageEnhance.Contrast(rgb).enhance(1 + v("contrast"))
        out = ImageEnhance.Color(out).enhance(1 + v("saturation"))
        gain = 2 ** v("exposure")
        warm = v("warmth")
        table = [
            round(255 * gain * factor * (n / 255) ** (2 ** (-v("gamma"))))
            for factor in (1 + 0.35 * warm, 1, 1 - 0.35 * warm)
            for n in range(256)
        ]
        return finish(out.point(table))
    if m == "cube_strip":
        # Flattened RGB cube, red fastest. A source plate can carry the strip
        # at any graph resolution. Use the centres of the cells.
        reference = c.get("_reference")
        if reference is None:
            raise ValueError("cube_strip requires a second input")
        n = round(2 + 30 * s)
        if w < n * n or h < n:
            raise ValueError("cube_strip needs at least N*N by N pixels")
        table = reference.convert("RGB").resize((n * n, n), Image.Resampling.NEAREST)
        lut = np.asarray(table).reshape(n, n, n, 3).transpose(1, 0, 2, 3).reshape(-1, 3)
        return finish(rgb.filter(ImageFilter.Color3DLUT(n, (lut / 255).ravel().tolist())))
    if m == "auto_levels":
        return finish(ImageOps.autocontrast(rgb, cutoff=5 * s, mask=alpha))
    if m == "equalize":
        return finish(ImageOps.equalize(rgb, mask=alpha))
    if m == "mono":
        return finish(grey.convert("RGB"))
    if m == "clarity":
        return finish(rgb.filter(ImageFilter.UnsharpMask(radius=1 + s * 4, percent=140, threshold=3)))
    if m == "smooth_skin" or m == "denoise":
        smooth = src.filter(ImageFilter.GaussianBlur(0.5 + 4 * s)).convert("RGBA").convert("RGB")
        delta = np.asarray(ImageChops.difference(rgb, smooth).convert("L"), dtype="f")
        weight = np.exp(-delta / (1 + v("softness") * 70))
        if m == "smooth_skin":
            _, cb, cr = rgb.convert("YCbCr").split()
            weight *= np.exp(
                -(((np.asarray(cb, dtype="f") - 108) / 23) ** 2)
                - ((np.asarray(cr, dtype="f") - 151) / 22) ** 2
            )
        return finish(Image.composite(smooth, rgb, mask(weight)))
    if m == "blinds":
        return finish(ImageChops.multiply(rgb, mask(0.5 + 0.5 * np.cos(z * h / (1 + 8 * s))).convert("RGB")))
    if m == "ribbon":
        wave = np.sin(12 * u + t * 3) * (0.08 + 0.22 * s)
        return finish(
            ImageChops.screen(
                rgb,
                ImageChops.multiply(palette(10 * u + t), mask(np.exp(-65 * abs(z - wave))).convert("RGB")),
            )
        )
    if m in ("disc", "diamonds", "scales"):
        f = 3 + s * 24
        dx = (u * w / f) % 1 - 0.5
        dy = (z * h / f) % 1 - 0.5
        if m == "diamonds":
            shape = abs(dx) + abs(dy)
        elif m == "disc":
            shape = np.hypot(dx, dy)
        else:
            shape = np.hypot(dx, dy + 0.25)
        return finish(
            ImageChops.multiply(rgb, mask(0.25 + 0.75 * np.clip((0.5 - shape) * 12, 0, 1)).convert("RGB"))
        )
    if m == "bubbles":
        layer = Image.new("RGB", im.size)
        draw = ImageDraw.Draw(layer)
        for px, py, sz in np.random.default_rng(43).random((45, 3)):
            xi = w * (px + 0.03 * math.sin(2 * t + sz * 30))
            yi = h * ((py - t * (0.05 + 0.12 * sz)) % 1)
            radius = 2 + sz * s * h * 0.12
            rect = (xi - radius, yi - radius, xi + radius, yi + radius)
            draw.ellipse(rect, outline="#50869a")
            draw.arc(rect, 200, 260, fill="white", width=2)
        return finish(ImageChops.screen(rgb, layer))
    if m == "planet":
        # A procedural, keyable prop. Hand occlusion requires a separate matte.
        radius = 0.02 + 0.45 * s
        nx, ny = x * w / h / radius, y / radius
        nz = np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1))
        field = np.sin(14 * ny + 1.5 * np.sin(4 * nx + 3 * nz + t * 2) + 0.4 * np.cos(37 * ny))
        planet = ImageOps.colorize(mask(0.5 + 0.5 * field), "#523099", "#ffbf65")
        lit = ImageChops.multiply(planet, mask(0.25 + 0.7 * nz - 0.3 * nx - 0.3 * ny).convert("RGB"))
        lit.putalpha(mask((radius - r) * h + 0.5))
        return finish(Image.alpha_composite(im, lit))
    if m == "plane":
        # Intersect the viewing ray with the rotated image plane. Use a
        # common physical unit on both axes so a square stays square.
        pitch, yaw, roll = (math.radians(v(k) * v("amount")) for k in ("pitch", "yaw", "angle"))
        cp, sp = math.cos(pitch), math.sin(pitch)
        cy, sy = math.cos(yaw), math.sin(yaw)
        cr, sr = math.cos(roll), math.sin(roll)
        horizontal = np.array([cr * cy, sr * cy, -sy])
        vertical = np.array([cr * sy * sp - sr * cp, sr * sy * sp + cr * cp, cy * sp])
        normal = np.cross(horizontal, vertical)
        focal = max(w, h) * (1 + s * 3)

        def inverse(xx, yy, field):
            dx = xx + 0.5 - w * (0.5 + v("x") * v("amount"))
            dy = yy + 0.5 - h * (0.5 + v("y") * v("amount"))
            den = normal[0] * dx + normal[1] * dy + normal[2] * focal
            k = np.divide(normal[2] * focal, den, out=np.zeros_like(xx), where=abs(den) > 1e-8)

            def project(axis, span):
                point = k * (axis[0] * dx + axis[1] * dy) + axis[2] * focal * (k - 1)
                return np.where(k > 0, point + span / 2 - 0.5, -10)

            return project(horizontal, w), project(vertical, h)

        return render_mapped_with_alpha(im, inverse, border="transparent", mix=v("mix"))[0]
    if m == "point_light":
        power = (1 + (r / (0.02 + s)) ** 2) ** (-1 - v("softness") * 3)
        tint = tuple(int(255 * max(0, min(1, 1 + v("warmth") * k))) for k in (0.6, 0, -0.6))
        light = Image.composite(Image.new("RGB", im.size, tint), Image.new("RGB", im.size), mask(power))
        return finish(ImageChops.screen(rgb, light))
    if m == "selective_colour":
        return finish(
            Image.composite(grey.convert("RGB"), rgb, mask((r - s * 0.6) / (0.001 + 0.3 * v("softness"))))
        )
    if m == "engraving":
        field = np.asarray(grey, dtype="f") / 255
        lines = 0.5 + 0.5 * np.sin(6.28 * (z * h / (2 + 10 * s) + field * v("frequency") * 0.2))
        return finish(ImageOps.colorize(mask(field > lines), "#102f21", "#e3eccf"))
    if m == "frame_border":
        edge = np.maximum(abs(x) * w - w / 2, abs(y) * h - h / 2)
        return finish(
            Image.composite(
                Image.new(
                    "RGB", im.size, tuple(int(128 + 125 * math.cos(theta + k * 2.094)) for k in range(3))
                ),
                rgb,
                mask(edge + 1 + s * h * 0.1),
            )
        )
    if m == "light_balance":
        levels = np.asarray(grey, dtype="f") / 255
        gain = (1 - levels) ** 2 * v("shadows") + levels**2 * v("highlights")
        return finish(
            Image.fromarray(np.uint8(np.clip(np.asarray(rgb, dtype="f") + gain[..., None] * 125, 0, 255)))
        )
    if m == "ink":
        q = grey.filter(ImageFilter.GaussianBlur(1 + 5 * s))
        return finish(
            ImageChops.subtract(grey, q, 1, 128).point(lambda n: 255 if n > 118 else 0).convert("RGB")
        )
    if m == "ascii":
        from PIL import ImageFont

        n = 10 + int(25 * s)
        try:
            font = ImageFont.load_default(size=n)
        except TypeError:
            font = ImageFont.load_default()
        chars = " .:-=+*#%@"
        tile = grey.resize((max(1, w // max(1, n // 2)), max(1, h // n)), Image.Resampling.BOX)
        out = Image.new("RGB", im.size)
        draw = ImageDraw.Draw(out)
        for j in range(tile.height):
            line = "".join(chars[tile.getpixel((i, j)) * len(chars) // 256] for i in range(tile.width))
            for i, ch in enumerate(line):
                draw.text((i * (n // 2), j * n), ch, font=font, fill="#9deec9")
        return finish(out)
    if m in ("crystal", "lens_facets", "frost", "tunnel", "rolling_shutter", "wind_smear"):

        def inverse(xx, yy, field):
            dx = (xx + 0.5) / w - 0.5
            dy = (yy + 0.5) / h - 0.5
            if m == "rolling_shutter":
                return xx + w * 0.045 * np.sin(t * 5 + dy * v("frequency")), yy
            if m == "wind_smear":
                off = w * s * 0.12 * np.sin(dy * 162 + dx * 57)
                return xx + co * off, yy + si * off
            if m == "frost":
                offset = w * 0.03 * s * np.sin(xx * 31 + yy * 17 + t * 4)
                return xx + offset, yy + offset * 0.57
            if m == "tunnel":
                radius = np.maximum(0.002, np.hypot(dx, dy))
                return w * (np.arctan2(dy, dx) / math.tau + theta / math.tau), h * (
                    np.log(radius) * (0.2 + s) + t * 0.3
                )
            side = 4 + s * w * 0.15
            a1 = (xx * co + yy * si) % side - side / 2
            a2 = (yy * co - xx * si) % side - side / 2
            factor = np.where(a1 > a2, 0.7, -0.7) if m == "crystal" else -0.65
            return xx + factor * a1, yy + factor * a2

        return finish(render_mapped_with_alpha(im, inverse, border="repeat")[0])
    if m == "heart_iris":
        dx = x * w / h / (0.08 + 0.6 * s)
        dy = -y / (0.08 + 0.6 * s)
        heart = (dx * dx + dy * dy - 1) ** 3 - dx * dx * dy**3
        out = im.copy()
        out.putalpha(ImageChops.multiply(alpha, mask(0.5 - heart * 80)))
        return finish(out)
    if m == "woven":
        p = 3 + s * 28
        thread = np.where(
            (np.floor(u * w / p) + np.floor(z * h / p)) % 2,
            np.sin(6.28 * u * w / p),
            np.sin(6.28 * z * h / p),
        )
        return finish(ImageChops.multiply(rgb, mask(0.75 + 0.25 * thread).convert("RGB")))
    if m in ("jigsaw", "stained_glass"):
        step = 8 + s * w * 0.15
        dx = (x * w + np.sin(y * h / step * math.pi) * step * 0.21) % step
        dy = (y * h + np.sin(x * w / step * math.pi) * step * 0.21) % step
        if m == "stained_glass":
            rgb = ImageOps.posterize(rgb, 3)
            dx = np.minimum(dx, abs(dx - dy))
        return finish(
            Image.composite(rgb, Image.new("RGB", im.size, "#201329"), mask(np.minimum(dx, dy) - 0.5))
        )
    if m == "spotlight":
        return finish(
            ImageChops.multiply(rgb, mask(1 - (r - 0.5 * s) / (0.01 + v("softness"))).convert("RGB"))
        )
    if m == "palette_cycle":
        from .optics import render as apply

        return finish(apply(im, dict(optic="hue", optic_amount=(t * v("frequency")) % 1)))
    if m in ("gradient_wash", "colour_bands"):
        return finish(
            ImageChops.screen(rgb, palette(u * (v("frequency") if m == "colour_bands" else 3) + t * 4))
        )
    if m in ("waveform_ring", "halos", "burst_lines", "prism_flares"):
        phi = np.arctan2(y, x * w / h)
        if m == "waveform_ring":
            power = np.exp(
                -130 * abs(r - 0.3 * s - 0.08 - 0.04 * np.sin(phi * round(v("frequency")) + t * 7))
            )
        if m == "halos":
            power = np.maximum(0, np.cos((r - s * 0.4) * 45 - t * 5)) ** 16 * np.exp(-7 * abs(r - s * 0.4))
        if m == "burst_lines":
            power = np.maximum(0, np.cos(61 * phi + 4 * t)) ** 12 * np.clip((r - s * 0.4) * 5, 0, 1)
        if m == "prism_flares":
            power = np.exp(-80 * abs(z)) * np.maximum(0, np.cos(u * 24 + t * 3)) ** 4 + np.exp(
                -r / (0.01 + s * 0.15)
            )
        return finish(
            ImageChops.screen(rgb, ImageChops.multiply(palette(6 * u + t), mask(power).convert("RGB")))
        )
    if m not in ("rain", "rose_shower", "film_scratches"):
        raise ValueError("unknown texture")
    layer = Image.new("RGB", im.size)
    draw = ImageDraw.Draw(layer)
    rng = np.random.default_rng(282)
    for i, (px, py, b) in enumerate(rng.random((100, 3))):
        xi = px * w
        yi = (py + t * (0.16 + 0.4 * b)) % 1 * h
        length = 1 + s * w * 0.04 * b
        if m == "rain":
            draw.line((xi, yi, xi - length * 0.35, yi + length), "#889fcc")
        elif m == "film_scratches":
            if i < 4:
                draw.line((xi + math.sin(8 * t + i) * s * 12, 0, xi, h), "#7c706a")
            else:
                draw.point((xi, yi), "white")
        else:
            xi += math.sin(t * 3 + i) * w * 0.04
            draw.polygon(
                [
                    (xi + math.cos(j + t + i) * length, yi + math.sin(j + t + i) * length * 0.6)
                    for j in (0, 1, 2.8, 4)
                ],
                "#de2447",
            )
    return finish(ImageChops.screen(rgb, layer))

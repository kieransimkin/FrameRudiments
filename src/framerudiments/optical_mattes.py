"""Soft mattes, contour treatments and plate corrections using the existing optical clock."""

import math
from PIL import Image, ImageChops, ImageFilter, ImageOps

SHAPES = {
    "ellipse",
    "rounded_box",
    "rectangle",
    "heart",
    "star",
    "triangle",
    "hexagon",
    "arrow",
    "band",
    "wipe",
    "diamond",
    "corner",
    "line",
}
MODES = {"mask_" + s: "amount size angle softness x y scale_x scale_y" for s in sorted(SHAPES)}
PATH_SHAPES = {
    "path_ellipse": "", "path_rectangle": "path_corner",
    "path_polygon": "path_sides", "path_star": "path_sides path_inner_ratio",
    "path_triangle": "path_top_offset", "path_arrow": "path_shaft path_head",
    "path_slider": "path_progress path_corner",
}
MODES.update({key: "amount x y path_width path_height " + extra for key,extra in PATH_SHAPES.items()})
MODES["path_fill_polygon"] = "amount"
MODES["path_trim_stroke"] = "amount path_trim_start path_trim_end path_trim_offset path_reverse path_stroke_width path_taper_start path_taper_end path_alpha_start path_alpha_end path_wave_amplitude path_wave_cycles path_wave_phase"

MODES.update(
    {
        "shape_stroke": "amount size softness",
        "inner_shadow": "amount size softness x y",
        "drop_shadow": "amount size softness x y",
        "alpha_fill": "amount angle saturation exposure",
        "ice_outline": "amount size phase",
        "pulse_outline": "amount size phase frequency",
        "edge_chase": "amount size phase angle",
        "smoke_silhouette": "amount phase size",
        "white_vignette": "amount size softness",
        "channel_balance": "amount warmth contrast saturation",
        "anaglyph": "amount spread",
        "log_contrast": "amount contrast",
        "panorama": "amount angle pitch size",
        "band_smear": "amount size angle",
        "edge_pixelate": "amount size softness",
        "bright_star": "amount size angle phase",
        "split_prism": "amount size angle phase",
        "chromatic_blast": "amount size angle phase",
        "radial_scan": "amount size phase",
        "spiral_flare": "amount size angle phase",
        "golden_shafts": "amount size angle phase",
    }
)


def _mask_field(shape, u, v):
    import numpy as np

    if shape == "ellipse":
        return np.hypot(u, v) - 1
    if shape == "rectangle":
        return np.maximum(abs(u), abs(v)) - 1
    if shape == "rounded_box":
        x = abs(u) - 0.76
        y = abs(v) - 0.76
        return np.hypot(np.maximum(x, 0), np.maximum(y, 0)) + np.minimum(np.maximum(x, y), 0) - 0.24
    if shape == "heart":
        return np.hypot(u, v + 0.66 * abs(u) - 0.24) - 0.86
    if shape == "star":
        # Distance to a straight outer-tip/inner-notch edge in one folded sector.
        angle = abs((np.arctan2(u, -v) + math.pi / 5) % (math.tau / 5) - math.pi / 5)
        radius = np.hypot(u, v)
        return (
            radius
            * (
                np.cos(angle)
                + (1 - 0.43 * math.cos(math.pi / 5)) / (0.43 * math.sin(math.pi / 5)) * np.sin(angle)
            )
            - 1
        )
    if shape == "triangle":
        return np.maximum(abs(u) * math.sqrt(3) - v - 1, v - 0.5)
    if shape == "hexagon":
        return np.maximum(abs(u), abs(u) * 0.5 + 0.8660254 * abs(v)) - 0.8660254
    if shape == "arrow":
        return np.minimum(np.maximum(abs(u + 0.41) - 0.58, abs(v) - 0.19), np.maximum(-u, abs(v) + u - 1))
    if shape == "band":
        return abs(v) - 0.5
    if shape == "wipe":
        return v
    if shape == "diamond":
        return abs(u) + abs(v) - 1
    if shape == "corner":
        return np.maximum(np.maximum(abs(u), abs(v)) - 1, np.minimum(u, v) + 0.74)
    return np.maximum(abs(u) - 1, abs(v) - 0.055)


def render(im, c, t):
    import numpy as np
    from .optics import base
    from .effect_graph_spatial import render_mapped_with_alpha
    from .optical_variants import _screen, _hues

    def val(name):
        return base(c, "optic_" + name)

    m = c["optic"]
    a = val("amount") * val("mix")
    if not a:
        return im.copy()
    w, h = im.size
    s = val("size")
    k = min(w, h)
    soft = val("softness")
    t += val("phase")
    angle = math.radians(val("angle"))
    co, si = math.cos(angle), math.sin(angle)
    alpha = im.getchannel("A")

    def mix(result):
        return Image.blend(im.convert("RGBa"), result.convert("RGBa"), a).convert("RGBA")

    if m in ("inner_shadow", "drop_shadow"):
        dx = val("x") * w
        dy = val("y") * h
        shadow = alpha.transform(
            im.size, Image.Transform.AFFINE, (1, 0, -dx, 0, 1, -dy), Image.Resampling.BILINEAR
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(k * 0.055 * s))
        shade = Image.new("RGBA", im.size, (0, 0, 0, 0))
        if m == "inner_shadow":
            shade.putalpha(ImageOps.invert(shadow).point(lambda f: f * (1 - 0.8 * soft)))
            result = Image.alpha_composite(im, shade)
            result.putalpha(alpha)
        else:
            shade.putalpha(shadow.point(lambda f: f * (1 - 0.8 * soft)))
            result = Image.alpha_composite(shade, im)
        return mix(result)
    if m == "alpha_fill":
        import colorsys

        colour = colorsys.hsv_to_rgb(
            (angle / math.tau) % 1, (val("saturation") + 1) / 2, min(1, 2 ** val("exposure"))
        )
        paint = Image.new("RGBA", im.size, tuple(round(255 * q) for q in colour))
        paint.putalpha(alpha)
        return mix(paint)
    if m == "channel_balance":
        rgb = im.convert("RGB").point(
            [
                round(i * (1 + d))
                for d in (val("warmth"), val("contrast"), val("saturation"))
                for i in range(256)
            ]
        )
        rgb.putalpha(alpha)
        return mix(rgb)
    if m == "log_contrast":
        slope = 5 + 3 * val("contrast")

        def curve(z):
            return 0.5 + 0.5 * math.tanh((z - 0.5) * slope) / math.tanh(0.5 * slope)

        rgb = im.convert("RGB").point([round(255 * curve(i / 255)) for i in range(256)] * 3)
        rgb.putalpha(alpha)
        return mix(rgb)
    if m == "panorama":

        def inverse(x, y, _):
            f = 0.26 + s
            u = (x + 0.5 - w / 2) / (h * f)
            v = (y + 0.5 - h / 2) / (h * f)
            tilt = math.radians(val("pitch"))
            z = math.cos(tilt) - math.sin(tilt) * v
            lat = np.arctan2(v * math.cos(tilt) + math.sin(tilt), np.hypot(u, z))
            return w * (0.5 + (np.arctan2(u, z) + angle) / math.tau) - 0.5, np.clip(
                h * (0.5 + lat / math.pi) - 0.5, 0, h - 1
            )

        return render_mapped_with_alpha(im, inverse, border="repeat", mix=a)[0]
    if m == "anaglyph":
        shift = w * 0.06 * val("spread")
        displaced = render_mapped_with_alpha(im, lambda x, y, _: (x - shift, y), border="clamp")[0]
        return mix(
            Image.merge("RGBA", (displaced.getchannel("R"), im.getchannel("G"), im.getchannel("B"), alpha))
        )
    if m == "band_smear":
        from .optics import render as apply

        return apply(im, dict(optic="directional", optic_amount=a, optic_angle=val("angle"), optic_mix=s), t)
    if m == "edge_pixelate":
        tiles = (
            im.convert("RGBa")
            .resize((max(1, int(w / (1 + s * 32))), max(1, int(h / (1 + s * 32)))), Image.Resampling.BOX)
            .resize(im.size, Image.Resampling.NEAREST)
        )
        edges = (
            im.convert("RGBa")
            .convert("RGBA")
            .convert("L")
            .filter(ImageFilter.FIND_EDGES)
            .filter(ImageFilter.GaussianBlur(k * 0.012 * soft))
        )
        return mix(
            Image.composite(tiles, im.convert("RGBa"), edges.point(lambda f: min(255, 5 * f))).convert("RGBA")
        )
    if m in ("shape_stroke", "pulse_outline", "ice_outline", "edge_chase", "smoke_silhouette"):
        radius = 1 + round(min(12, k * 0.025 * s))
        rim = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(2 * radius + 1)), alpha)
        if m == "shape_stroke":
            stroke = Image.new("RGBA", im.size, "white")
            stroke.putalpha(rim.filter(ImageFilter.GaussianBlur(soft * radius)))
            return mix(Image.alpha_composite(stroke, im))
        if m == "smoke_silhouette":
            rim = alpha.filter(ImageFilter.GaussianBlur(radius * 2))
    segments=None
    if m=="path_trim_stroke":
        from .path_mattes import trimmed_segments
        segments=trimmed_segments(c["optic_path_spec"],im.size,val("path_trim_start"),val("path_trim_end"),
                                  val("path_trim_offset"),val("path_reverse")>=.5,
                                  wave=(val("path_wave_amplitude"),val("path_wave_cycles"),val("path_wave_phase")),
                                  arc_order=True)
    vertices=None
    if m=="path_fill_polygon":
        vertices=[(x*w,y*h) for x,y in c["optic_path_spec"]["points"]]
    out = Image.new("RGBA", im.size)
    for top in range(0, h, 96):
        stop = min(top + 96, h)
        box = (0, top, w, stop)
        tile = im.crop(box)
        yy, xx = np.ogrid[top:stop, :w]
        x = (xx.astype("f") + 0.5 - w * (0.5 + val("x"))) / k
        y = (yy.astype("f") + 0.5 - h * (0.5 + val("y"))) / k
        u = x * co + y * si
        v = y * co - x * si
        if m=="path_trim_stroke":
            from .path_mattes import stroke_coverage
            weight=stroke_coverage(xx+.5,yy+.5,segments,val("path_stroke_width"),
                                   taper=(val("path_taper_start"),val("path_taper_end")),
                                   alpha=(val("path_alpha_start"),val("path_alpha_end")))
            tile.putalpha(ImageChops.multiply(tile.getchannel("A"),
                        Image.fromarray(np.uint8(np.rint(255*(1-a+a*weight))))))
        elif m=="path_fill_polygon":
            from .path_mattes import filled_path_coverage
            weight=filled_path_coverage(xx+.5,yy+.5,vertices)
            tile.putalpha(ImageChops.multiply(tile.getchannel("A"),
                        Image.fromarray(np.uint8(np.rint(255*(1-a+a*weight))))))
        elif m in PATH_SHAPES:
            from .path_mattes import path_coverage
            weight=path_coverage(m,x*k,y*k,(w,h),val)
            tile.putalpha(ImageChops.multiply(tile.getchannel("A"),
                        Image.fromarray(np.uint8(np.rint(255*(1-a+a*weight))))))
        elif m.startswith("mask_"):
            scale = 0.005 + 0.68 * s
            field = _mask_field(m[5:], u / (scale * val("scale_x")), v / (scale * val("scale_y")))
            weight = np.clip(0.5 - field / (soft * 0.65 + 1 / (scale * k)), 0, 1)
            tile.putalpha(
                ImageChops.multiply(
                    tile.getchannel("A"), Image.fromarray(np.uint8(np.rint(255 * (1 - a + a * weight))))
                )
            )
        else:
            dist = np.hypot(x, y)
            theta = np.arctan2(y, x) - angle
            if m in ("pulse_outline", "ice_outline", "edge_chase", "smoke_silhouette"):
                intensity = np.asarray(rim.crop(box), dtype="f")
                if m == "pulse_outline":
                    intensity = intensity * (0.55 + 0.45 * math.cos(t * val("frequency") * math.tau))
                if m == "edge_chase":
                    intensity = intensity * (0.1 + 0.9 * (0.5 + 0.5 * np.cos(theta - t * 4)) ** 6)
                if m == "smoke_silhouette":
                    intensity = intensity * (0.5 + 0.5 * np.sin(x * 39 + np.sin(y * 14 - t) * 3 + t))
                if m == "ice_outline":
                    intensity = intensity * (0.65 + 0.35 * np.sin(theta * 17 - t * 5))
                layer = Image.new(
                    "RGBA",
                    tile.size,
                    {
                        "ice_outline": "#3fbcff",
                        "smoke_silhouette": "#cadaef",
                        "edge_chase": "#ffd953",
                        "pulse_outline": "#ff76a2",
                    }[m],
                )
                layer.putalpha(Image.fromarray(np.uint8(intensity * a)))
                tile = Image.alpha_composite(tile, layer)
            else:
                if m == "white_vignette":
                    power = np.clip((dist - 0.7 * s) / (0.01 + 0.5 * soft), 0, 1)
                elif m == "bright_star":
                    power = np.exp(-dist / (0.03 + 0.25 * s)) * (0.5 + 1.8 * np.cos(theta * 4 + t) ** 24)
                elif m == "split_prism":
                    power = np.exp(-abs(v - 0.18 * np.sin(u * 7 + t)) * 30 / (0.3 + s))
                elif m == "chromatic_blast":
                    power = np.exp(-20 * abs(dist - (0.2 + 0.17 * np.sin(3 * t)) * s)) * (
                        0.4 + 0.6 * np.cos(16 * theta) ** 2
                    )
                elif m == "radial_scan":
                    power = np.exp(-65 * abs(dist - (t % 1) * (0.3 + s)))
                elif m == "spiral_flare":
                    power = (0.5 + 0.5 * np.cos(5 * theta + 38 * dist - 4 * t)) ** 8 * np.exp(
                        -dist / (0.1 + s)
                    )
                else:
                    power = (
                        np.exp(-abs(u + 0.2 * np.sin(0.4 * t)) / (0.12 + s))
                        * (0.5 + 0.5 * np.cos(93 * u + 3 * t + 5 * v)) ** 5
                    )
                colour = (
                    _hues(theta / math.tau + t * 0.1)
                    if m in ("split_prism", "chromatic_blast", "spiral_flare")
                    else np.array([1, 0.69, 0.21] if m == "golden_shafts" else [1, 1, 1], dtype="f")
                )
                tile = _screen(tile, a * power[..., None] * colour)
        out.paste(tile, (0, top))
    return out

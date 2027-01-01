"""Seekable optical effects. Geometry is sampled in premultiplied colour."""

import math
from PIL import Image, ImageFilter, ImageChops
from .io import number
from . import optical_studio
from .color_correction import BAND_CONTROLS

DEFAULTS = dict(
    amount=0.5,
    mix=1,
    angle=0,
    spread=0.3,
    softness=0.2,
    size=0.5,
    clone_count=4, clone_distance=.25, clone_scale=0,
    x=0.03,
    y=0.03,
    frequency=8,
    phase=0,
    scale_x=1,
    scale_y=1,
    sensitivity=1,
    contrast=0,
    saturation=0,
    exposure=0,
    warmth=0,
    gamma=0,
    pitch=0,
    yaw=0,
    shadows=0,
    highlights=0,
    brightness=0,
    tint=0,
    vibrance=0,
    white_level=0,
    black_level=0,
    sharpness=0,
    hue_turns=0,
    red_blur=0,
    green_blur=0,
    blue_blur=0,
    red_offset=0,
    green_offset=0,
    blue_offset=0,
    radius_px=16,
    rays=12,
    glow=1,
    tint_red=1,
    tint_green=.235,
    tint_blue=.059,
    path_width=1, path_height=1, path_sides=5, path_inner_ratio=.5, path_corner=0,
    path_top_offset=.5, path_shaft=.5, path_head=.5, path_progress=1,
    path_trim_start=0, path_trim_end=1, path_trim_offset=0, path_reverse=0, path_stroke_width=3,
    path_taper_start=1, path_taper_end=1, path_alpha_start=1, path_alpha_end=1,
    path_wave_amplitude=0, path_wave_cycles=3, path_wave_phase=0,
    stereo_shift_px=0, stereo_swap=0, stereo_fit=0, history_falloff=1,
    stamp_size_px=20, stamp_spacing_px=20, stamp_size_jitter=0, stamp_opacity_jitter=0,
    stamp_angle_jitter=0, stamp_diffusion_px=0, path_depth_bias=0, sparkle_density=1, lattice_diameter_px=2,
)
DEFAULTS.update(dict.fromkeys(BAND_CONTROLS, 0))
BOUNDS = dict.fromkeys(DEFAULTS, (0, 1))
BOUNDS.update(
    clone_count=(0,10), clone_scale=(-1,1),
    angle=(-3600, 3600),
    x=(-1, 1),
    y=(-1, 1),
    frequency=(0, 250),
    phase=(-10000, 10000),
    scale_x=(0.01, 10),
    scale_y=(0.01, 10),
    sensitivity=(0, 4),
    contrast=(-1, 1),
    saturation=(-1, 1),
    exposure=(-3, 3),
    warmth=(-1, 1),
    gamma=(-2, 2),
    pitch=(-3600, 3600),
    yaw=(-3600, 3600),
    shadows=(-1, 1),
    highlights=(-1, 1),
    brightness=(-1, 1),
    tint=(-1, 1),
    vibrance=(-1, 1),
    white_level=(-1, 1),
    black_level=(-1, 1),
    sharpness=(-1, 1),
    hue_turns=(-1, 1),
    red_blur=(0,128),
    green_blur=(0,128),
    blue_blur=(0,128),
    red_offset=(-1, 1),
    green_offset=(-1, 1),
    blue_offset=(-1, 1),
    radius_px=(0,128),
    rays=(1,16),
    path_sides=(3,10),
    path_trim_offset=(-1,1), path_stroke_width=(0,128),
    path_wave_amplitude=(0,128), path_wave_cycles=(0,16), path_wave_phase=(-10000,10000),
    stereo_shift_px=(-128,128), history_falloff=(0,8),
    path_depth_bias=(0,10), lattice_diameter_px=(.5,64), stamp_size_px=(1,256), stamp_spacing_px=(1,2048), stamp_angle_jitter=(0,360), stamp_diffusion_px=(0,256),
)
BOUNDS.update(BAND_CONTROLS)
FIELDS = {"optic", "optic_path_spec", "optic_stamp_seed", "optic_world_path_spec", "optic_lattice_spec", "optic_keys", "optic_easing", "optic_curves", "optic_hue_curves", "optic_color_wheels", "optic_zone_grade", *("optic_" + k for k in DEFAULTS)}
MODES = {
    **optical_studio.MODES,
    "transform": "scale_x scale_y angle x y",
    "masked_mix": "",
    "point_lattice": "amount pitch yaw angle lattice_diameter_px",
    "depth_path_stroke": "amount path_trim_start path_trim_end path_stroke_width path_taper_start path_taper_end path_alpha_start path_alpha_end path_depth_bias",
    "path_texture_stamps": "amount angle path_progress path_reverse path_taper_start path_taper_end path_alpha_start path_alpha_end stamp_size_px stamp_spacing_px stamp_size_jitter stamp_opacity_jitter stamp_angle_jitter stamp_diffusion_px",
    "edge_antialias": "amount size softness",
    "prism": "amount spread softness size",
    "zoom_blur": "amount",
    "spin_blur": "amount",
    "radial_spin_blur": "amount size x y",
    "radial_zoom_blur": "amount size x y",
    "directional": "amount angle",
    "drawing_blur": "amount angle",
    "hue": "amount",
    "hue_shift": "hue_turns",
    "chromatic_zoom": "amount spread",
    "rgb_split": "spread",
    "channel_offset": "red_offset green_offset blue_offset",
    "mini_zoom": "amount",
    "pulse_zoom": "amount frequency phase",
    "perspective_clone": "size clone_count clone_distance clone_scale",
    "retro": "x y",
    "shake": "x y frequency phase",
    "phase_shake": "x y angle frequency phase",
    "dust": "amount phase",
    "hearts": "amount phase",
    "fire": "amount phase",
    "explosion": "amount phase",
    "flare": "amount x y",
    "light_beam": "amount sensitivity phase",
    "highlight": "amount",
    "halation": "amount",
    "tinted_halation": "amount radius_px glow tint_red tint_green tint_blue",
    "shine_flare": "amount angle size rays",
    "tile": "size",
    "waves": "amount phase",
    "signal": "amount phase",
    "outline": "amount",
    "invert": "amount",
    "rainbow": "amount phase",
    "gold": "amount",
    "scan": "amount phase",
    "vortex": "amount phase",
    "pulse_blur": "amount sensitivity",
    "ghost": "amount x y",
    "sway": "amount phase",
    "plexus": "amount phase",
    "sound_wave": "amount phase frequency",
    "edge_flash": "amount phase",
    "streak": "amount angle",
    "mirror_y": "",
    "mirror_repeat_2x2": "",
    "heartbeat": "amount phase frequency",
    "drop_in": "amount",
    "shuttle": "amount phase",
    "dark_spell": "amount phase",
    "psychedelic": "amount phase",
    "fire_trail": "amount phase",
    "neon_saber": "amount phase",
    "light_leak": "amount phase",
    "history_shutter": "amount history_falloff",
    "stereo_anaglyph": "stereo_shift_px stereo_swap stereo_fit",
    "stereo_side_by_side": "stereo_shift_px stereo_swap stereo_fit",
    "terror": "amount phase",
    "clone_fan": "amount size",
}
JOINS = optical_studio.JOINS | set(
    "dip_black dip_white soft_dissolve rise_dissolve blur_dissolve signal_crack sfx_rgb_glitch dispersion shockwave glass_pan petal star_iris exposure_zoom colour_burn colour_cool warp_mix parallax_left energy_burst".split()
)


def targets(mode):
    return {"optic_" + k for k in MODES[mode].split()} | {"optic_mix", "opacity"}


def base(c, k):
    if k == "opacity":
        return c.get(k, 1)
    if (
        c["optic"] == "transform" or c["optic"] in optical_studio.MODES.keys() - {"rgb_shadow", "lightning"}
    ) and k in ("optic_x", "optic_y"):
        return c.get(k, 0)
    return c.get(k, DEFAULTS[k[6:]])


def checked(k, v):
    lo, hi = (0, 1) if k == "opacity" else BOUNDS[k[6:]]
    return number(v, k, minimum=lo, maximum=hi)


def validate(c, n):
    mode = c.get("optic")
    if (
        not isinstance(mode, str)
        or mode not in MODES
        or (
            not 2<=n<=9 if mode=="history_shutter" else n!=3 if mode=="masked_mix" else n != 2
            if mode in ("cube_strip","stereo_anaglyph","stereo_side_by_side","depth_path_stroke")
            else n != 1 and not (n == 2 and mode in ("depth_focus", "depth_haze"))
        )
    ):
        raise ValueError("invalid optical node")
    active = targets(mode)
    extra = {"optic_curves"} if mode == "tone_curves" else {"optic_hue_curves"} if mode == "hue_curves" else set()
    if mode in ("path_trim_stroke","path_texture_stamps","path_fill_polygon"):
        from .path_mattes import validate_path_spec
        extra = {"optic_path_spec"}
        spec=validate_path_spec(c.get("optic_path_spec"))
        if mode=="path_fill_polygon" and not spec["closed"]:
            raise ValueError("Filled path requires a closed contour")
        if mode=="path_texture_stamps":
            extra.add("optic_stamp_seed")
            from .io import integer
            integer(c.get("optic_stamp_seed",0),"stamp seed",minimum=0,maximum=2**32-1)
    if mode=="point_lattice":
        from .point_lattice import validate_lattice
        extra={"optic_lattice_spec"}
        validate_lattice(c.get("optic_lattice_spec"))
    if mode=="depth_path_stroke":
        from .depth_path import validate_world_path
        extra={"optic_world_path_spec"}
        validate_world_path(c.get("optic_world_path_spec"))
    if mode == "zone_grade":
        from .zone_grade import validate_zone_grade
        extra = {"optic_zone_grade"}
        if "optic_zone_grade" in c:
            validate_zone_grade(c["optic_zone_grade"])
    if mode == "color_wheels":
        from .color_wheels import validate_color_wheels
        extra = {"optic_color_wheels"}
        if "optic_color_wheels" in c:
            validate_color_wheels(c["optic_color_wheels"])
    if mode == "hue_curves" and "optic_hue_curves" in c:
        from .hue_curves import validate_hue_curves
        validate_hue_curves(c["optic_hue_curves"])
    if mode == "tone_curves" and "optic_curves" in c:
        from .tone_curves import validate_tone_curves
        validate_tone_curves(c["optic_curves"])
    if set(c) - active - {"id", "type", "inputs", "optic", "optic_keys", "optic_easing"} - extra:
        raise ValueError("invalid optical parameter")
    for k in active:
        checked(k, base(c, k))
    keys = c.get("optic_keys", {})
    if not isinstance(keys, dict) or set(keys) - active:
        raise ValueError("invalid optical track")
    easing = c.get("optic_easing", {})
    if not isinstance(easing, dict) or set(easing) - set(keys):
        raise ValueError("Optical easing requires an existing key track")
    for k, track in keys.items():
        if not isinstance(track, list) or not 1 <= len(track) <= 4096:
            raise ValueError("invalid optical keys")
        if k in easing:
            curves = easing[k]
            if (not isinstance(curves, list) or len(curves) != len(track)-1 or
                    any(v not in ("linear", "hold", "smooth", "ease_in", "ease_out") for v in curves)):
                raise ValueError("Specify one valid easing curve per optical segment")
        last = -1
        for pair in track:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("expected [seconds,value]")
            t = number(pair[0], "seconds", minimum=0)
            if t <= last:
                raise ValueError("unordered optical keys")
            last = t
            checked(k, pair[1])


def sample(c, t):
    from bisect import bisect_right

    result = {}
    for k, track in c.get("optic_keys", {}).items():
        i = bisect_right(track, t, key=lambda p: p[0])
        if i == 0 or i == len(track):
            result[k] = track[max(i - 1, 0)][1]
        else:
            a, x = track[i - 1]
            b, y = track[i]
            u = float((t - a) / (b - a))
            curves = c.get("optic_easing", {}).get(k)
            if curves:
                curve = curves[i-1]
                if curve == "hold":
                    u = 0
                elif curve == "smooth":
                    u = u*u*(3-2*u)
                elif curve == "ease_in":
                    u = u*u
                elif curve == "ease_out":
                    u = u*(2-u)
            result[k] = x + (y - x) * u
    return result


def render(im, c, seconds=0):
    import numpy as np

    m = c["optic"]
    if m in optical_studio.MODES:
        return optical_studio.render(im, c, float(seconds))
    if m=="masked_mix":
        from .effect_graph_mattes import masked_mix
        return masked_mix(im,c["_reference"],c["_mask"],base(c,"optic_mix"))
    if m=="point_lattice":
        from .point_lattice import render_point_lattice
        return render_point_lattice(im,c,lambda key:base(c,"optic_"+key))
    if m=="depth_path_stroke":
        from .depth_path import render_depth_path
        return render_depth_path(im,c["_reference"],c,lambda key:base(c,"optic_"+key))
    if m=="path_texture_stamps":
        from .path_stamps import render_path_stamps
        return render_path_stamps(im,c,lambda key:base(c,"optic_"+key))
    if m=="history_shutter":
        from .quality_effects import linear_shutter_composite
        # Source first, supplied previous native plates newest to oldest.
        # Integrator uses oldest-to-current to preserve current-frame strength.
        frames=[*reversed(c["_history"]),im]
        span=len(frames)-1
        weights=[math.exp(-base(c,"optic_history_falloff")*(span-i)/span) for i in range(len(frames))]
        return linear_shutter_composite(frames,weights,base(c,"optic_amount")*base(c,"optic_mix"))
    if m in ("stereo_anaglyph","stereo_side_by_side"):
        from .stereo_optics import stereo_render
        return stereo_render(im,c["_reference"],m,shift=base(c,"optic_stereo_shift_px"),
                             swap=base(c,"optic_stereo_swap")>=.5,fit=base(c,"optic_stereo_fit")>=.5,
                             mix=base(c,"optic_mix"))
    if m=="edge_antialias":
        # Reuse the presentation-quality implementation as a native graph node.
        from .quality_effects import edge_aware_antialias
        return edge_aware_antialias(im,strength=base(c,"optic_amount")*base(c,"optic_mix"),
                                    radius=.25+2.75*base(c,"optic_size"),
                                    threshold=.95*base(c,"optic_softness"),passes=1).copy()

    def v(k):
        return base(c, "optic_" + k)

    w, h = im.size
    a = v("amount")
    t = float(seconds) + v("phase")
    x, y = v("x"), v("y")
    angle = math.radians(v("angle"))
    src = im.convert("RGBa")
    if not v("mix") or (m=="tinted_halation" and (not a or not v("glow"))) or (m=="shine_flare" and not a) or (m=="light_beam" and (not a or not v("sensitivity"))):
        return im.copy()

    def affine(z=1, r=0, dx=0, dy=0, sy=None, pivot=None):
        co, si = math.cos(r) / z, math.sin(r) / z
        u, b = -math.sin(r) / (sy or z), math.cos(r) / (sy or z)
        cx, cy = w * (0.5 + dx), h * (0.5 + dy)
        if pivot is None:
            # Preserve the existing centred transform exactly.
            px,py=w/2,h/2
        else:
            px,py=w*(.5+pivot[0]),h*(.5+pivot[1])
            cx,cy=px+w*dx,py+h*dy
        return src.transform(
            im.size,
            Image.Transform.AFFINE,
            (co, si, px - co * cx - si * cy, u, b, py - u * cx - b * cy),
            Image.Resampling.BILINEAR,
        )

    def smear(zoom=0, spin=0, length=0, pivot=None):
        acc = None
        for i in range(13):
            f = i / 12 - 0.5
            p = affine(
                1 + zoom * f, spin * f, length * f * math.cos(angle), length * f * math.sin(angle) * w / h, pivot=pivot
            )
            acc = p if i == 0 else Image.blend(acc, p, 1 / (i + 1))
        return acc

    def blur(p, r):
        return p.filter(ImageFilter.GaussianBlur(min(128, r)))

    if m == "drop_in":
        out = affine(1, 0, 0, -((1 - a) ** 2) + 0.11 * math.sin(a * math.tau) * (1 - a))
    elif m == "clone_fan":
        stack = im.copy()
        for i in (-2, 2, -1, 1):
            clone = affine(0.55 + 0.4 * v("size"), 0, i * 0.18).convert("RGBA")
            clone.putalpha(clone.getchannel("A").point(lambda n: n * a))
            stack = Image.alpha_composite(stack, clone)
        out = stack.convert("RGBa")
    elif m in ("dark_spell", "psychedelic", "fire_trail", "neon_saber", "terror"):

        def layer(image, mode, **kw):
            return render(image, dict(optic=mode, optic_amount=a, **kw), t)

        if m == "dark_spell":
            out = layer(layer(im, "vortex"), "dust").convert("RGBa")
        elif m == "psychedelic":
            out = layer(layer(im, "signal"), "rainbow").convert("RGBa")
        elif m == "terror":
            out = layer(layer(im, "shake", optic_x=0.012, optic_y=0.018), "invert").convert("RGBa")
        else:
            edge = layer(im, "outline")
            fx = layer(edge, "fire" if m == "fire_trail" else "light_beam")
            glow = ImageChops.screen(im.convert("RGB"), fx.convert("RGB").filter(ImageFilter.GaussianBlur(2)))
            glow.putalpha(im.getchannel("A"))
            out = Image.blend(im, glow, a).convert("RGBa")
    elif m == "transform":
        out = affine(v("scale_x"), angle, x, y, v("scale_y"))
    elif m == "mirror_y":
        out = src.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    elif m == "mirror_repeat_2x2":
        # Repeat the full input horizontally; the upper row is a vertical
        # reflection of the lower row. Resample premultiplied colour so
        # transparent edges retain their coverage. Exact integer partitions
        # also cover odd-sized canvases without gaps.
        out = Image.new("RGBa", im.size)
        for y0, y1, reflected in ((0, h // 2, True), (h // 2, h, False)):
            for x0, x1 in ((0, w // 2), (w // 2, w)):
                if x1 == x0 or y1 == y0:
                    continue
                with src.resize((x1-x0, y1-y0), Image.Resampling.BILINEAR) as tile:
                    if reflected:
                        with tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM) as flipped:
                            out.paste(flipped, (x0, y0))
                    else:
                        out.paste(tile, (x0, y0))
    elif m == "mini_zoom":
        out = affine(1 + a)
    elif m == "pulse_zoom":
        # Native comparison scale pulse, phase measured in cycles.
        pulse=(1-math.cos(math.tau*(float(seconds)*v("frequency")+v("phase"))))/2
        out=affine(1+.25*a*pulse)
    elif m == "zoom_blur":
        out = smear(zoom=0.6 * a)
    elif m == "spin_blur":
        out = smear(spin=a)
    elif m in ("radial_spin_blur","radial_zoom_blur"):
        pivot=(x,y) if x or y else None
        with smear(spin=a if m=="radial_spin_blur" else 0,
                   zoom=.6*a if m=="radial_zoom_blur" else 0,pivot=pivot) as blurred:
            ys=np.linspace(-1,1,h,dtype=np.float32)[:,None]-2*y
            xs=np.linspace(-1,1,w,dtype=np.float32)[None,:]-2*x
            radius=np.sqrt(xs*xs+ys*ys)/math.sqrt(2)
            focus=v("size")
            u=np.clip((radius-focus)/max(1e-6,1-focus),0,1)
            with Image.fromarray(np.round(255*u*u*(3-2*u)).astype("uint8")) as mask:
                out=Image.composite(blurred,src,mask)
    elif m in ("directional", "streak"):
        out = smear(length=a * (0.15 if m == "streak" else 0.04))
    elif m == "drawing_blur":
        out = smear(0.35 * a, angle * a * 0.25)
    elif m == "pulse_blur":
        out = blur(src, a * v("sensitivity") * w * 0.012)
    elif m == "phase_shake":
        phase=math.tau*(float(seconds)*v("frequency")+v("phase"))
        out=affine(1,angle*math.sin(phase),x*math.sin(phase),y*math.cos(phase)) if v("frequency") else src.copy()
    elif m == "shake":
        out = affine(
            1, 0, x * math.sin(t * v("frequency") * math.tau), y * math.cos(t * v("frequency") * math.tau)
        )
    elif m == "sway":
        out = affine(1 + 0.25 * a, 0, a * 0.09 * math.sin(t * 3), a * 0.09 * math.sin(t * 6))
    elif m == "perspective_clone":
        count=round(v("clone_count"))
        scale=(.65+.3*v("clone_scale")) if "optic_clone_scale" in c else (.35+.6*v("size"))
        distance=v("clone_distance")
        out=im.convert("RGBA")
        for i in range(1,count+1):
            z=scale**i
            with affine(z,0,distance*(1-z)) as warped, warped.convert("RGBA") as plate:
                combined=Image.alpha_composite(out,plate)
            out.close()
            out=combined
        with out:
            out=out.convert("RGBa")
    elif m == "ghost":
        out = Image.blend(src, affine(1, 0, x, y), a)
    elif m == "channel_offset":
        offsets = [v(k) for k in ("red_offset", "green_offset", "blue_offset")]
        if not any(offsets):
            return im.copy()
        channels = []
        alpha = Image.new("L", im.size)
        for i, shift in enumerate(offsets):
            with src.transform(im.size, Image.Transform.AFFINE, (1, 0, -shift*w, 0, 1, 0),
                               Image.Resampling.BILINEAR) as moved:
                channels.append(moved.getchannel(i))
                with moved.getchannel(3) as moved_alpha:
                    combined = ImageChops.lighter(alpha, moved_alpha)
                alpha.close()
                alpha = combined
        out = Image.merge("RGBa", (*channels, alpha))
        for channel in channels:
            channel.close()
        alpha.close()
    elif m in ("prism", "chromatic_zoom", "rgb_split", "retro"):
        d = v("spread") * 0.06
        if m == "retro":
            dx, dy, z = x * 0.04, y * 0.04, 0
        elif m == "prism":
            dx, dy, z = d * a, -d * a * 0.6, v("size") * 0.25 * a
        else:
            dx, dy, z = d, 0, a * 0.25 if m == "chromatic_zoom" else 0
        p, q = affine(1 + z, 0, dx, dy), affine(1 - z, 0, -dx, -dy)
        out = Image.merge(
            "RGBa",
            (
                p.getchannel(0),
                src.getchannel(1),
                q.getchannel(2),
                ImageChops.lighter(src.getchannel(3), ImageChops.lighter(p.getchannel(3), q.getchannel(3))),
            ),
        )
        if m == "prism":
            out = blur(out, v("softness") * a * w * 0.01)
    elif m in ("hue","hue_shift"):
        turns = v("hue_turns") if m=="hue_shift" else a
        if not turns or turns in (-1,1):
            return im.copy()
        hue, s, b = im.convert("HSV").split()
        rgb = Image.merge("HSV", (hue.point([(i + round(turns * 256)) % 256 for i in range(256)]), s, b)).convert(
            "RGB"
        )
        rgb.putalpha(im.getchannel("A"))
        out = rgb.convert("RGBa")
    elif m == "tile":
        n = 2 + round(v("size") * 4)
        tile = src.resize((math.ceil(w / n), math.ceil(h / n)))
        out = src.copy()
        for i in range(n):
            for j in range(n):
                out.paste(tile, (i * tile.width, j * tile.height))
    elif m in ("waves", "signal", "vortex", "shuttle"):
        from .effect_graph_spatial import render_mapped_with_alpha

        def inverse(xx, yy, field):
            if m == "shuttle":
                dx = xx / w - 0.5 - 0.22 * math.sin(t * 3)
                dy = yy / h - 0.5
                pull = a * 0.8 * np.exp(-18 * (dx * dx + dy * dy))
                return xx - w * pull * dx, yy - h * pull * dy
            if m == "vortex":
                r = a * np.sin(np.hypot(xx / w - 0.5, yy / h - 0.5) * 12 - t)
                u = (xx - w / 2) * np.cos(r) - (yy - h / 2) * np.sin(r) + w / 2
                yy = (xx - w / 2) * np.sin(r) + (yy - h / 2) * np.cos(r) + h / 2
            else:
                u = xx + w * a * 0.08 * np.sin(
                    (yy / h * 24 if m == "waves" else np.floor(yy / h * 32) * 37) + t * 8
                )
            return u, yy

        return render_mapped_with_alpha(im, inverse, border="repeat", mix=v("mix"))[0]
    else:
        out = light(im, c, t)
    return Image.blend(src, out, v("mix")).convert("RGBA")


def light(im, c, t):
    import numpy as np
    from PIL import ImageDraw

    m = c["optic"]
    a = base(c, "optic_amount")
    w, h = im.size
    rgb = im.convert("RGB")
    if m=="tinted_halation":
        # Highlight energy comes only from visible source pixels; keep
        # existing alpha coverage rather than lighting the programme canvas.
        with im.convert("L") as luma, im.getchannel("A") as alpha:
            with luma.point([min(255,max(0,(i-160)*2)) for i in range(256)]) as threshold:
                with ImageChops.multiply(threshold,alpha) as visible:
                    with visible.filter(ImageFilter.GaussianBlur(base(c,"optic_radius_px"))) as blurred:
                        with blurred.point([round(i*base(c,"optic_glow")) for i in range(256)]) as mask:
                            color=tuple(round(base(c,"optic_tint_"+k)*255) for k in ("red","green","blue"))
                            with Image.new("RGB",im.size,color) as tint, Image.new("RGB",im.size) as black:
                                with Image.composite(tint,black,mask) as halo:
                                    fx=ImageChops.screen(rgb,halo)
    elif m == "shine_flare":
        from .shine_flare import highlight_rays
        with highlight_rays(im, angle=base(c,"optic_angle"),
                            stretch=base(c,"optic_size"), rays=base(c,"optic_rays")) as mask:
            with mask.convert("RGB") as halo:
                fx=ImageChops.screen(rgb,halo)
    elif m in ("halation", "highlight"):
        mask = (
            im.convert("L")
            .point([max(0, (i - 160) * 2) for i in range(256)])
            .filter(ImageFilter.GaussianBlur(max(1, w * 0.014)))
        )
        fx = ImageChops.screen(
            rgb,
            Image.composite(
                Image.new("RGB", im.size, (255, 60, 15) if m == "halation" else "white"),
                Image.new("RGB", im.size),
                mask,
            ),
        )
    elif m in ("outline", "edge_flash"):
        edge = rgb.filter(ImageFilter.FIND_EDGES)
        fx = edge if m == "outline" else ImageChops.add(rgb, edge.point(lambda n: n * (1 + math.sin(8 * t))))
    elif m == "invert":
        fx = ImageChops.invert(rgb)
    elif m == "gold":
        fx = Image.merge("RGB", tuple(im.convert("L").point(lambda n: n * f) for f in (1.4, 1, 0.35)))
    elif m in ("dust", "hearts", "plexus"):
        layer = Image.new("RGB", im.size)
        draw = ImageDraw.Draw(layer)
        rng = np.random.default_rng(42)
        pts = []
        for u, v, s in rng.random((150, 3)):
            x, y = u * w, ((v - t * (0.04 + s * 0.07)) % 1) * h
            r = 1 + s * w * 0.003
            if m == "hearts":
                draw.polygon(
                    [
                        (
                            x + r * math.sin(q) ** 3 * 3,
                            y
                            - r
                            * (13 * math.cos(q) - 5 * math.cos(2 * q) - 2 * math.cos(3 * q) - math.cos(4 * q))
                            / 5,
                        )
                        for q in np.arange(0, 6.3, 0.2)
                    ],
                    (255, 60, 112),
                )
            else:
                draw.ellipse((x - r, y - r, x + r, y + r), "white")
                if m == "plexus":
                    for p in pts:
                        if math.dist(p, (x, y)) < w * 0.09:
                            draw.line([p, (x, y)], (55, 145, 255))
                pts.append((x, y))
        fx = ImageChops.screen(rgb, layer)
    else:
        y, x = np.ogrid[:h, :w]
        x = x.astype("f") / w - 0.5
        y = y.astype("f") / h - 0.5
        if m == "heartbeat":
            u = (x + t * base(c, "optic_frequency") * 0.04 + 0.5) % 1 - 0.5
            trace = 0.32 * np.sin(u * 60) * np.exp(-u * u * 170)
            f = np.exp(-130 * abs(y - trace))
        elif m == "light_leak":
            f = np.exp(-5 * abs(x - 0.52 * math.sin(t * 2) + y * 0.22))
        elif m == "flare":
            x = x - base(c, "optic_x")
            y = y - base(c, "optic_y")
            f = np.exp(-10 * np.hypot(x, y)) + np.exp(-100 * abs(y) - 4 * abs(x))
        elif m == "scan":
            f = np.exp(-90 * abs(y + 0.5 - t % 1)) + 0 * x
        elif m == "light_beam":
            f = base(c, "optic_sensitivity") * np.maximum(0, np.cos(34 * x + 6 * y + 4 * t)) ** 8 * (0.5 - y)
        elif m == "sound_wave":
            f = np.exp(-90 * abs(y - 0.25 * np.sin(x * base(c, "optic_frequency") * math.tau + t * 5)))
        elif m == "rainbow":
            f = np.stack([0.5 + 0.5 * np.sin(10 * (x + y) + t + i * 2.094) for i in range(3)], axis=-1)
        elif m == "fire":
            f = np.clip(2 * y + 0.23 * np.sin(x * 39 + t * 7) + 0.14 * np.sin(x * 80 - y * 15 + t * 13), 0, 1)
        else:
            r = np.hypot(x, y)
            f = np.exp(-9 * abs(r - 0.6 * (t % 1))) * (0.65 + 0.35 * np.cos(37 * np.arctan2(y, x)))
        if f.ndim == 2:
            f = f[..., None] * np.array(
                [1, 0.48, 0.12] if m in ("fire", "explosion", "flare", "light_leak") else [0.35, 0.75, 1]
            )
        fx = ImageChops.screen(rgb, Image.fromarray(np.clip(255 * f, 0, 255).astype("uint8")))
    out = Image.blend(rgb, fx, a)
    out.putalpha(im.getchannel("A"))
    return out.convert("RGBa")


def join(left, right, style, p):
    import numpy as np

    w, h = left.size
    s = math.sin(math.pi * p)

    def effect(im, mode, **kw):
        return render(im, {"optic": mode, **{"optic_" + k: v for k, v in kw.items()}}, p)

    if style in optical_studio.JOINS:
        return optical_studio.join(left, right, style, p)
    if style in ("dip_black", "dip_white"):
        shade = 255 if style == "dip_white" else 0
        return Image.blend(
            (left if p < 0.5 else right).convert("RGBa"),
            Image.new("RGBa", left.size, (shade, shade, shade, 255)),
            1 - abs(2 * p - 1),
        ).convert("RGBA")
    if style == "soft_dissolve":
        p = p * p * (3 - 2 * p)
    if style in ("rise_dissolve", "petal", "star_iris", "glass_pan", "shockwave"):
        y, x = np.ogrid[:h, :w]
        x = (x + 0.5) / w - 0.5
        y = (y + 0.5) / h - 0.5
        r = np.hypot(x, y)
        if style == "rise_dissolve":
            field = 0.5 - y + 0 * x
        elif style == "glass_pan":
            field = 0.5 + x + 0.06 * np.sin(60 * x + 3 * y)
        elif style == "shockwave":
            field = r * 1.4
        else:
            field = r * (1 + 0.38 * np.cos((5 if style == "star_iris" else 8) * np.arctan2(y, x)))
        mask = Image.fromarray((255 * np.clip((1.2 * p - 0.1 - field) * 8 + 0.5, 0, 1)).astype("uint8"))
        out = Image.composite(right.convert("RGBa"), left.convert("RGBa"), mask).convert("RGBA")
        if style == "shockwave":
            out = effect(out, "explosion", amount=s)
        return Image.blend(
            out.convert("RGBa"), (left if p < 0.5 else right).convert("RGBa"), max(0, 1 - 10 * min(p, 1 - p))
        ).convert("RGBA")
    if style in ("parallax_left", "warp_mix", "exposure_zoom"):

        def move(im, f):
            if style == "warp_mix":
                return effect(im, "waves", amount=s * 0.4, phase=f)
            return effect(
                im,
                "transform",
                scale_x=1 + abs(f),
                scale_y=1 + abs(f),
                x=-f * 0.42 if style == "parallax_left" else 0,
                y=0,
            )

        left, right = move(left, p), move(right, p - 1)
    out = Image.blend(left.convert("RGBa"), right.convert("RGBa"), p).convert("RGBA")
    if style=="sfx_rgb_glitch":
        # The local preview shows a short offset RGB separation around the
        # cut. This is an original native comparison, not the vendor shader.
        displacement=.045*s*(.65+.35*math.cos(6*math.pi*p)**2)
        return effect(out,"channel_offset",red_offset=displacement,green_offset=0,blue_offset=-displacement)
    if style in ("colour_burn", "colour_cool", "exposure_zoom"):
        tint = {"colour_burn": "orange", "colour_cool": "cyan", "exposure_zoom": "white"}[style]
        colour = Image.new("RGBA", out.size, tint)
        colour.putalpha(out.getchannel("A"))
        return Image.blend(out, colour, s**4 * 0.78)
    mode = {
        "signal_crack": "signal",
        "dispersion": "prism",
        "blur_dissolve": "pulse_blur",
        "energy_burst": "explosion",
    }.get(style)
    return effect(out, mode, amount=s) if mode else out

"""Sparse alcohol-flame appearance on an authored emission surface.

This is a deterministic optical treatment, not a combustion solver. It reuses
the native material field, size limits, source clock and alpha compositor.
"""

import math

from PIL import Image, ImageChops, ImageFilter


DEFAULT_PALETTE = ((12, 25, 112), (48, 92, 218), (134, 165, 255))


def surface_curve(value):
    if value is None:
        return ((0.0, .92), (1.0, .92))
    if not isinstance(value, (list, tuple)) or not 2 <= len(value) <= 33:
        raise ValueError("Alcohol surface_curve needs 2..33 normalized [x,y] points")
    result = []
    for point in value:
        if (not isinstance(point, (list, tuple)) or len(point) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
                       for v in point)):
            raise ValueError("Alcohol surface_curve points must be finite normalized [x,y] pairs")
        if result and point[0] <= result[-1][0]:
            raise ValueError("Alcohol surface_curve x coordinates must strictly increase")
        result.append(tuple(map(float, point)))
    if result[0][0] != 0 or result[-1][0] != 1:
        raise ValueError("Alcohol surface_curve must span x=0 through x=1")
    return tuple(result)


def render_alcohol(renderer, seconds, *, front=.96, amount=1):
    """Render thin buoyant filaments above the curve, without an opaque body band."""
    np = renderer.np
    if not amount:
        return Image.new("RGBA", renderer.size)
    u = renderer.x / (renderer.size[0] / renderer.size[1])
    v = renderer.y
    curve = renderer.surface_curve
    curve_x, curve_y = zip(*curve)
    surface = np.interp(u, curve_x, curve_y).astype(np.float32) + front - .96
    above = surface - v
    density = np.zeros_like(v)
    heat = np.zeros_like(v)
    t = seconds * renderer.speed
    # Each filament has its own height and drift. The source-time field never
    # advances a private wall-clock simulation or repeats a photographed jet.
    for index in range(7):
        code = ((index + 1) * 1103515245 + renderer.seed * 12345) & 0x7fffffff
        unit = (code % 997) / 996
        phase = ((code >> 10) % 997) / 157
        anchor = .12 + index * .126 + (unit - .5) * .035
        height = (.29 + .23 * unit) * renderer.flame_height * (.88 + .12 * math.sin(t * 8.3 + phase))
        q = np.clip(above / max(.01, height), 0, 1)
        sway = (.004 * math.sin(t * 7.1 + phase)
                + .021 * q * np.sin(t * 12.3 - q * (7 + renderer.scale) + phase)
                * renderer.turbulence)
        # Alcohol flames open over the fuel surface, then narrow rapidly to
        # a filament. A uniform narrow tube looks like a row of blue hairs.
        root_width = (.04 + .015 * unit) * (.82 + .18 * math.sin(t * 17 + phase * .83))
        wisp_width = (.0028 + .0014 * unit) * (1 - .55 * q)
        width = wisp_width + (root_width - wisp_width) * np.exp(-12 * q)
        ribbon = np.exp(-.5 * ((u - anchor - sway) / width) ** 2)
        tip = (1 - q) ** 1.15
        # Independent 5/8 Hz components avoid a slow synchronized breathing
        # loop. The spatial phase carries brightness changes up each tongue.
        flicker = (.65 + .22 * np.sin(t * 31 + phase - q * 5)
                   + .13 * np.sin(t * 53 + phase * .73 - q * 9))
        local = ribbon * tip * flicker * (.32 + .15 * unit)
        local *= (above >= 0) & (above <= height)
        density = np.maximum(density, local)
        heat = np.maximum(heat, local * (.65 + .35 * q))
    colours = renderer.palette or DEFAULT_PALETTE
    low, mid, high = (np.asarray(c, dtype=np.float32) for c in colours)
    level = np.clip(heat * 2.6, 0, 1)
    lo = low + (mid - low) * np.clip(level * 2, 0, 1)[..., None]
    hi = mid + (high - mid) * np.clip((level - .5) * 2, 0, 1)[..., None]
    rgb = np.where((level < .5)[..., None], lo, hi)
    alpha = np.clip(density * amount * renderer.opacity, 0, 1)
    rgba = np.concatenate((rgb, (alpha * 255)[..., None]), axis=2)
    tile = Image.fromarray(np.rint(np.clip(rgba, 0, 255)).astype(np.uint8))
    if renderer.glow:
        halo = tile.filter(ImageFilter.GaussianBlur(max(.25, renderer.internal[1] * .004)))
        halo.putalpha(halo.getchannel("A").point(lambda a: round(a * min(.15, renderer.glow * .1))))
        halo.alpha_composite(tile)
        tile = halo
    # Optical finishing must never paint flame below the authored fuel surface.
    mask = Image.fromarray(np.where(above >= 0, 255, 0).astype(np.uint8))
    tile.putalpha(ImageChops.multiply(tile.getchannel("A"), mask))
    if tile.size != renderer.size:
        tile = tile.convert("RGBa").resize(renderer.size, Image.Resampling.LANCZOS).convert("RGBA")
        # Premultiplied filtering can put a fractional antialiasing fringe
        # across the emission curve. Enforce the same surface at output size.
        output_surface = np.interp(np.linspace(0, 1, renderer.size[0]), curve_x, curve_y)
        output_above = output_surface[None, :] + front - .96 - np.linspace(
            0, 1, renderer.size[1])[:, None]
        output_mask = Image.fromarray(np.where(output_above >= 0, 255, 0).astype(np.uint8))
        tile.putalpha(ImageChops.multiply(tile.getchannel("A"), output_mask))
    return tile

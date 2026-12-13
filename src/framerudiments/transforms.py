"""Fractional RGBA transforms shared by cameras and motion-controlled layers.

Only allocation and clipping rectangles use integers. The inverse sampling
matrix retains the original floating-point position, scale, rotation and
anchor, irrespective of the control source. Sampling uses associated alpha.
"""
from __future__ import annotations

import math

from PIL import Image

MAX_TRANSFORM_PIXELS = 33_554_432


def _pair(value, name, *, positive=False):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = (value, value)
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v)
                   or (positive and v <= 0) for v in value)):
        raise ValueError(f'{name} needs two finite {"positive " if positive else ""}coordinates')
    return tuple(float(v) for v in value)


def affine_rgba(image, size, matrix):
    """Sample a finite inverse affine matrix without straight-alpha fringes."""
    if image.mode != 'RGBA':
        raise ValueError('fractional transforms require RGBA')
    if (len(matrix) != 6 or any(type(v) not in (int, float) or not math.isfinite(v)
                              for v in matrix)):
        raise ValueError('affine matrix needs six finite coefficients')
    if (len(size) != 2 or any(type(v) is not int or v < 1 for v in size)):
        raise ValueError('output raster size needs two positive integers')
    if max(size) > 32768 or math.prod(size) > MAX_TRANSFORM_PIXELS:
        raise ValueError('fractional transform exceeds raster allocation budget')
    return image.convert('RGBa').transform(
        size, Image.Transform.AFFINE, tuple(matrix), Image.Resampling.BILINEAR,
        fillcolor=(0, 0, 0, 0),
    ).convert('RGBA')


def sample_rgba_tile(image, position, *, scale=1, rotation=0, anchor=(0, 0), clip=None, screen_scale_x=1):
    """Return (sampled tile, integer origin), retaining fractional transforms.

    ``position`` and ``anchor`` are edge coordinates in output/source pixels.
    screen_scale_x scales output X after rotation about the anchor.
    Positive rotation follows Pillow's counter-clockwise convention. Returns
    a tile and origin, or None for a transparent/offscreen tile.
    Integer identity placements preserve exact input bytes and the fast path.
    """
    if image.mode != 'RGBA':
        raise ValueError('fractional placement requires RGBA images')
    if type(screen_scale_x) not in (int, float) or not 0 < screen_scale_x <= 1:
        raise ValueError('screen_scale_x must be in (0, 1]')
    px, py = _pair(position, 'position')
    ax, ay = _pair(anchor, 'anchor')
    sx, sy = _pair(scale, 'scale', positive=True)
    if type(rotation) not in (int, float) or not math.isfinite(rotation):
        raise ValueError('rotation must be finite')
    limit = (-math.inf, -math.inf, math.inf, math.inf)
    if clip is not None:
        limit = tuple(clip)
        if (len(limit) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in limit)
                or limit[0] > limit[2] or limit[1] > limit[3]):
            raise ValueError('clip needs ordered finite bounds')
        limit = (math.ceil(limit[0]), math.ceil(limit[1]), math.floor(limit[2]), math.floor(limit[3]))
    if image.getchannel('A').getbbox() is None or limit[0] >= limit[2] or limit[1] >= limit[3]:
        return None
    if min(sx, sy) < .75:
        # Anti-alias true minification before the residual fractional affine.
        # Allocation is integral; the authored scale and anchor remain exact.
        old_width, old_height = image.size
        target = (max(1, math.ceil(old_width*min(1, sx))),
                  max(1, math.ceil(old_height*min(1, sy))))
        image = image.convert('RGBa').resize(target, Image.Resampling.LANCZOS).convert('RGBA')
        ax, ay = ax*target[0]/old_width, ay*target[1]/old_height
        sx, sy = sx*old_width/target[0], sy*old_height/target[1]
    radians = math.radians(rotation % 360)
    cs, sn = math.cos(radians), math.sin(radians)
    if rotation % 360 == 0 and sx == sy == screen_scale_x == 1 and (px-ax).is_integer() and (py-ay).is_integer():
        left, top = int(px-ax), int(py-ay)
        right, bottom = left+image.width, top+image.height
        x0, y0, x1, y1 = max(left, limit[0]), max(top, limit[1]), min(right, limit[2]), min(bottom, limit[3])
        if x0 >= x1 or y0 >= y1:
            return None
        tile = image.crop((x0-left, y0-top, x1-left, y1-top))
    else:
        corners = [(px+screen_scale_x*cs*sx*(x-ax)+screen_scale_x*sn*sy*(y-ay), py-sn*sx*(x-ax)+cs*sy*(y-ay))
                   for x in (0, image.width) for y in (0, image.height)]
        x0 = max(limit[0], math.floor(min(x for x, _ in corners))-2)
        y0 = max(limit[1], math.floor(min(y for _, y in corners))-2)
        x1 = min(limit[2], math.ceil(max(x for x, _ in corners))+2)
        y1 = min(limit[3], math.ceil(max(y for _, y in corners))+2)
        if x0 >= x1 or y0 >= y1:
            return None
        a, b, d, e = cs/sx/screen_scale_x, -sn/sx, sn/sy/screen_scale_x, cs/sy
        tile = affine_rgba(image, (x1-x0, y1-y0),
                           (a, b, ax+a*(x0-px)+b*(y0-py),
                            d, e, ay+d*(x0-px)+e*(y0-py)))
    painted = tile.getchannel('A').getbbox()
    if painted is None:
        return None
    return tile, (x0, y0)


def place_rgba(canvas, image, position, *, scale=1, rotation=0, anchor=(0, 0), clip=None, screen_scale_x=1):
    """Alpha-over a fractional transform, clipping only its raster allocation."""
    if canvas.mode != 'RGBA':
        raise ValueError('fractional placement requires an RGBA canvas')
    limits = (0, 0, canvas.width, canvas.height)
    if clip is not None:
        if (not isinstance(clip, (list, tuple)) or len(clip) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in clip)
                or clip[0] > clip[2] or clip[1] > clip[3]):
            raise ValueError('clip needs ordered finite bounds')
        limits = (max(0, clip[0]), max(0, clip[1]),
                  min(canvas.width, clip[2]), min(canvas.height, clip[3]))
    # Reflect the sampled tile so a half-pixel tie selects the same source
    # texel on either facing. Work in a virtual reflected canvas for clipping.
    mirror = type(screen_scale_x) in (int, float) and screen_scale_x < 0
    if mirror:
        px, py = _pair(position, 'position')
        position = (canvas.width - px, py)
        limits = (canvas.width - limits[2], limits[1], canvas.width - limits[0], limits[3])
        screen_scale_x = -screen_scale_x
    sampled = sample_rgba_tile(image, position, scale=scale, rotation=rotation, anchor=anchor, clip=limits,
                               screen_scale_x=screen_scale_x)
    if sampled is None:
        return None
    tile, (x0, y0) = sampled
    if mirror:
        tile = tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        x0 = canvas.width - x0 - tile.width
    painted = tile.getchannel('A').getbbox()
    canvas.alpha_composite(tile, (x0, y0))
    return (x0+painted[0], y0+painted[1], x0+painted[2], y0+painted[3])


def transform_rgba(image, *, scale=1, rotation=0, offset=(0, 0), size=None):
    """Centre-anchored transform on a fixed raster, retaining fractional units."""
    size = image.size if size is None else tuple(size)
    if (len(size) != 2 or any(type(v) is not int or v < 1 for v in size)
            or max(size) > 32768 or math.prod(size) > MAX_TRANSFORM_PIXELS):
        raise ValueError('fractional transform exceeds raster allocation budget or has invalid size')
    dx, dy = _pair(offset, 'offset')
    output = Image.new('RGBA', size)
    place_rgba(output, image, (size[0]/2+dx, size[1]/2+dy), scale=scale,
               rotation=rotation, anchor=(image.width/2, image.height/2))
    return output


def stroke_rgba(canvas, start, end, *, width=1, colour='white'):
    """Paint a straight trail with fractional endpoints and physical width."""
    x0, y0 = _pair(start, 'stroke start')
    x1, y1 = _pair(end, 'stroke end')
    if type(width) not in (int, float) or not math.isfinite(width) or width <= 0:
        raise ValueError('stroke width must be positive and finite')
    length = max(.001, math.hypot(x1-x0, y1-y0))
    tile = Image.new('RGBA', (max(1, math.ceil(length)), max(1, math.ceil(width))), colour)
    return place_rgba(canvas, tile, ((x0+x1)/2, (y0+y1)/2),
                      scale=(length/tile.width, width/tile.height),
                      rotation=-math.degrees(math.atan2(y1-y0, x1-x0)),
                      anchor=(tile.width/2, tile.height/2))


def translate_mask(mask, offset):
    """Translate alpha coverage fractionally, with transparent borders and no wrap."""
    if mask.mode != 'L':
        raise ValueError('translate_mask requires an L coverage image')
    ink = Image.new('RGBA', mask.size, (255, 255, 255, 0))
    ink.putalpha(mask)
    return transform_rgba(ink, offset=offset).getchannel('A')

"""Deterministic sampled masks for line, polygon and IFS fractals."""
from __future__ import annotations

from functools import lru_cache
import math
import random

from PIL import Image, ImageDraw


DRAWN_DEPTH_LIMITS = {"barnsley_fern": 8, "dragon_curve": 12, "koch_snowflake": 7}
DRAWN_FAMILIES = frozenset(DRAWN_DEPTH_LIMITS)


def dragon_vertices(depth):
    """Fold an oriented segment, preserving exact shared endpoints."""
    points = [0j, 1 + 0j]
    for _ in range(depth):
        end = points[-1]
        points.extend(end + 1j * (p - end) for p in points[-2::-1])
    return points


def koch_vertices(depth):
    r = math.sqrt(3)
    points = [complex(-.5, r / 6), complex(0, -r / 3), complex(.5, r / 6)]
    for _ in range(depth):
        refined = []
        for a, b in zip(points, points[1:] + points[:1]):
            d = (b - a) / 3
            refined.extend((a, a + d, a + d * complex(1.5, -r / 2), a + 2 * d))
        points = refined
    return points


def _fern_points(depth, seed):
    generator = random.Random(seed)
    x = y = 0.
    for i in range((1 << (depth + 8)) + 32):
        roll = generator.random()
        if roll < .01:
            x, y = 0., .16 * y
        elif roll < .86:
            x, y = .85 * x + .04 * y, -.04 * x + .85 * y + 1.6
        elif roll < .93:
            x, y = .2 * x - .26 * y, .23 * x + .22 * y + 1.6
        else:
            x, y = -.15 * x + .28 * y, .26 * x + .24 * y + .44
        if i >= 32:
            yield complex(x, -y)


def _fit(points, size):
    left, right = min(p.real for p in points), max(p.real for p in points)
    top, bottom = min(p.imag for p in points), max(p.imag for p in points)
    scale = .89 * (size - 1) / max(right - left, bottom - top)
    cx, cy = (left + right) / 2, (top + bottom) / 2
    return [((p.real - cx) * scale + (size - 1) / 2,
             (p.imag - cy) * scale + (size - 1) / 2) for p in points]


@lru_cache(maxsize=8)
def _raster(family, depth, size, stroke, seed):
    import numpy as np

    image = Image.new("L", (size, size))
    brush = ImageDraw.Draw(image)
    if family == "koch_snowflake":
        brush.polygon(_fit(koch_vertices(depth), size), fill=255)
    elif family == "dragon_curve":
        brush.line(_fit(dragon_vertices(depth), size), fill=255, width=stroke)
    else:
        xy = _fit(list(_fern_points(depth, seed)), size)
        if stroke == 1:
            brush.point(xy, fill=255)
        else:
            radius = stroke / 2
            for x, y in xy:
                brush.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    result = np.asarray(image)
    result.setflags(write=False)
    return result


def sample_drawn_fractal(plane, *, family, depth, size, stroke, seed):
    """Bilinear sampling of a fixed logical raster, independent of image tiling."""
    import numpy as np

    if family not in DRAWN_FAMILIES:
        raise ValueError("unknown drawn fractal family")
    if type(depth) is not int or not 1 <= depth <= DRAWN_DEPTH_LIMITS[family]:
        raise ValueError(f"{family} depth must be an integer in [1,{DRAWN_DEPTH_LIMITS[family]}]")
    if type(size) is not int or not 128 <= size <= 1024:
        raise ValueError("fractal raster size must be an integer in [128,1024]")
    if type(stroke) is not int or not 1 <= stroke <= 8:
        raise ValueError("fractal stroke must be an integer in [1,8]")
    mask = _raster(family, depth, size, stroke if family != "koch_snowflake" else 1,
                   seed if family == "barnsley_fern" else 0)
    x, y = (plane.real + .5) * (size - 1), (plane.imag + .5) * (size - 1)
    inside = (x >= 0) & (y >= 0) & (x <= size - 1) & (y <= size - 1)
    xc, yc = np.clip(x, 0, size - 1), np.clip(y, 0, size - 1)
    x0, y0 = xc.astype(np.intp), yc.astype(np.intp)
    x1, y1 = np.minimum(x0 + 1, size - 1), np.minimum(y0 + 1, size - 1)
    u, v = xc - x0, yc - y0
    out = ((1 - u) * mask[y0, x0] + u * mask[y0, x1]) * (1 - v)
    out += ((1 - u) * mask[y1, x0] + u * mask[y1, x1]) * v
    return np.where(inside, out / 255, 0.)

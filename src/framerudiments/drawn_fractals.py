"""Deterministic sampled masks for line, polygon and IFS fractals."""
from __future__ import annotations

from functools import lru_cache
import math
import random

from PIL import Image, ImageDraw


DRAWN_DEPTH_LIMITS = {
    "barnsley_fern": 8, "dragon_curve": 12, "koch_snowflake": 7,
    "levy_c": 12, "hilbert_curve": 8, "pythagoras_tree": 11, "h_tree": 7,
    "buddhabrot": 8, "anti_buddhabrot": 8, "sierpinski_pentagon": 6, "hexaflake": 6,
}
ORBIT_FAMILIES = frozenset({"buddhabrot", "anti_buddhabrot"})
STROKED_FAMILIES = frozenset({"barnsley_fern", "dragon_curve", "levy_c", "hilbert_curve", "h_tree"})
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


def levy_vertices(depth):
    points = [0j, 1 + 0j]
    for _ in range(depth):
        refined = []
        for a, b in zip(points, points[1:]):
            refined.extend((a, a + (b - a) * complex(.5, .5)))
        points = refined + points[-1:]
    return points


def hilbert_vertices(depth):
    """Traverse a 2**depth square lattice, with no diagonal jumps."""
    side = 1 << depth
    points = []
    for d in range(side * side):
        x = y = 0
        scale = 1
        while scale < side:
            rx, ry = (d >> 1) & 1, (d ^ (d >> 1)) & 1
            if not ry:
                if rx:
                    x, y = scale - 1 - x, scale - 1 - y
                x, y = y, x
            x, y = x + scale * rx, y + scale * ry
            d >>= 2
            scale <<= 1
        points.append(complex(x, y))
    return points


def tree_squares(depth, angle):
    """Generalized Pythagoras tree: two child squares on a right triangle."""
    theta = math.radians(angle)
    root = complex(math.cos(theta)**2, math.sin(theta) * math.cos(theta))
    tips = [(0j, 1 + 0j)]
    result = []
    for _ in range(depth + 1):
        children = []
        for a, b in tips:
            edge = b - a
            c, d = a + 1j * edge, b + 1j * edge
            result.append(tuple(p.conjugate() for p in (a, b, d, c)))
            apex = c + edge * root
            children.extend(((c, apex), (apex, d)))
        tips = children
    return result


def h_segments(depth):
    tips = [(0j, .5)]
    result = []
    for _ in range(depth):
        children = []
        for center, size in tips:
            left, right = center - size, center + size
            result.append((left, right))
            for side in (left, right):
                a, b = side - 1j * size, side + 1j * size
                result.append((a, b))
                children.extend(((a, size / math.sqrt(2)), (b, size / math.sqrt(2))))
        tips = children
    return result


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


def polygon_ifs(sides, depth, *, center_copy):
    """Centres and common radius of corner copies, optionally including the centre."""
    vertices = tuple(complex(math.sin(i * math.tau / sides), -math.cos(i * math.tau / sides))
                     for i in range(sides))
    ratio = 1 / 3 if sides == 6 else (3 - math.sqrt(5)) / 2
    centers, radius = [0j], 1.
    offsets = vertices + ((0j,) if center_copy else ())
    for _ in range(depth):
        centers = [center + (1 - ratio) * radius * v for center in centers for v in offsets]
        radius *= ratio
    return centers, radius, vertices


def orbit_density(size, depth, seed, *, bounded=False):
    """Histogram orbit visits; bounded means no escape within the finite cap."""
    import numpy as np

    rng = np.random.Generator(np.random.PCG64(seed))
    n = 1 << (depth + 9)
    cap = 16 + 8 * depth
    coordinates = rng.random((2, n))
    c = (3.2 * coordinates[0] - 2.2) + 1j * (2.8 * coordinates[1] - 1.4)
    z = np.zeros(n, dtype=np.complex128)
    active = np.ones(n, dtype=bool)
    escape = np.zeros(n, dtype=np.uint16)
    for tick in range(1, cap + 1):
        z[active] = z[active] ** 2 + c[active]
        just_escaped = active & (np.abs(z) > 2)
        escape[just_escaped] = tick
        active &= ~just_escaped
        if not active.any():
            break
    # Fast escapes mostly paint the rectangular seed distribution.
    c = c[active if bounded else escape >= 8]
    z = np.zeros(len(c), dtype=np.complex128)
    density = np.zeros((size, size), dtype=np.uint32)
    for tick in range(cap):
        z = z * z + c
        inside_radius = np.abs(z) <= 2
        z, c = z[inside_radius], c[inside_radius]
        if not len(z):
            break
        # Suppress initial visits where the sampled seed distribution dominates.
        if tick < (cap // 4 if bounded else 2):
            continue
        x = np.floor((z.real + 2.15) / 3.6 * size).astype(np.intp)
        y = np.floor((z.imag + 1.8) / 3.6 * size).astype(np.intp)
        in_mask = (x >= 0) & (x < size) & (y >= 0) & (y < size)
        np.add.at(density, (y[in_mask], x[in_mask]), 1)
    return density


@lru_cache(maxsize=8)
def _raster(family, depth, size, stroke, seed, branch_angle):
    import numpy as np

    if family in ORBIT_FAMILIES:
        density = orbit_density(size, depth, seed, bounded=family == "anti_buddhabrot")
        live = density[density > 0]
        ceiling = max(1., float(np.percentile(live, 99.5))) if live.size else 1.
        result = np.rint(np.minimum(1., np.log1p(density) / math.log1p(ceiling)) * 255).astype(np.uint8)
        result.setflags(write=False)
        return result
    image = Image.new("L", (size, size))
    brush = ImageDraw.Draw(image)
    if family == "koch_snowflake":
        brush.polygon(_fit(koch_vertices(depth), size), fill=255)
    elif family in {"dragon_curve", "levy_c", "hilbert_curve"}:
        builders = {"dragon_curve": dragon_vertices, "levy_c": levy_vertices, "hilbert_curve": hilbert_vertices}
        brush.line(_fit(builders[family](depth), size), fill=255, width=stroke)
    elif family in {"sierpinski_pentagon", "hexaflake"}:
        hexagonal = family == "hexaflake"
        centers, radius, vertices = polygon_ifs(6 if hexagonal else 5, depth, center_copy=hexagonal)
        scale = .45 * (size - 1)
        middle = (size - 1) / 2
        for center in centers:
            vertices_px = [((center.real + radius * v.real) * scale + middle,
                            (center.imag + radius * v.imag) * scale + middle) for v in vertices]
            brush.polygon(vertices_px, fill=255)
    elif family == "h_tree":
        positions = _fit([point for line in h_segments(depth) for point in line], size)
        for i in range(0, len(positions), 2):
            brush.line(positions[i:i + 2], fill=255, width=stroke)
    elif family == "pythagoras_tree":
        positions = _fit([point for square in tree_squares(depth, branch_angle) for point in square], size)
        for i in range(0, len(positions), 4):
            brush.polygon(positions[i:i + 4], fill=255)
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


def sample_drawn_fractal(plane, *, family, depth, size, stroke, seed, branch_angle=45):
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
    if (type(branch_angle) not in (int, float) or not math.isfinite(branch_angle)
            or not 20 <= branch_angle <= 70):
        raise ValueError("fractal branch angle must be finite and in [20,70] degrees")
    mask = _raster(family, depth, size, stroke if family in STROKED_FAMILIES else 1,
                   seed if family in (ORBIT_FAMILIES | {"barnsley_fern"}) else 0,
                   branch_angle if family == "pythagoras_tree" else 45)
    x, y = (plane.real + .5) * (size - 1), (plane.imag + .5) * (size - 1)
    inside = (x >= 0) & (y >= 0) & (x <= size - 1) & (y <= size - 1)
    xc, yc = np.clip(x, 0, size - 1), np.clip(y, 0, size - 1)
    x0, y0 = xc.astype(np.intp), yc.astype(np.intp)
    x1, y1 = np.minimum(x0 + 1, size - 1), np.minimum(y0 + 1, size - 1)
    u, v = xc - x0, yc - y0
    out = ((1 - u) * mask[y0, x0] + u * mask[y0, x1]) * (1 - v)
    out += ((1 - u) * mask[y1, x0] + u * mask[y1, x1]) * v
    return np.where(inside, out / 255, 0.)

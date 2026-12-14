"""Bounded voxel fractals and common planar views of a scalar volume."""
from __future__ import annotations

from functools import lru_cache
import math

VOLUME_FRACTALS = frozenset({"menger_sponge", "sierpinski_tetrahedron", "mandelbulb", "quaternion_julia"})


def project_voxels(grid, view, section):
    import numpy as np

    if view == "slice":
        return grid[round(section * (grid.shape[0] - 1))]
    if view == "density":
        return np.sqrt(grid.mean(axis=0))
    if view != "oblique":
        raise ValueError("unknown voxel view")
    # Later slices are closer to the viewer and replace occluded samples.
    depth, height, width = grid.shape
    result = np.zeros((height + (depth - 1) // 3, width + (depth - 1) // 2))
    for z, layer in enumerate(grid):
        x, y = z // 2, (depth - 1 - z) // 3
        window = result[y:y+height, x:x+width]
        visible = layer != 0
        window[visible] = layer[visible] * (.42 + .58 * z / (depth - 1))
    return result


def menger_voxels(size, depth):
    import numpy as np

    axis = (np.arange(size) + .5) / size
    live = np.ones((size,) * 3, dtype=bool)
    for _ in range(depth):
        phase = axis * 3
        middle = ((phase >= 1) & (phase < 2)).astype(np.uint8)
        live &= (middle[:, None, None] + middle[None, :, None] + middle[None, None, :]) < 2
        axis = phase % 1
    return live


def tetrahedron_voxels(size, depth):
    import numpy as np

    axis = (np.arange(size) + .5) * (2 / size) - 1
    z, y, x = np.meshgrid(axis, axis, axis, indexing="ij", sparse=True)
    weights = np.stack((1 + x + y + z, 1 + x - y - z, 1 - x + y - z, 1 - x - y + z)) / 4
    live = (weights >= 0).all(axis=0)
    for _ in range(depth):
        corner = weights.argmax(axis=0)
        live &= weights.max(axis=0) >= .5
        weights *= 2
        for index, w in enumerate(weights):
            w -= corner == index
    return live


def _escape_voxels(size, power, iterations, family, section, constant):
    import numpy as np

    axis = (np.arange(size) + .5) * (2.9 / size) - 1.45
    oz, oy, ox = np.meshgrid(axis, axis, axis, indexing="ij")
    origin = (ox.ravel(), oy.ravel(), oz.ravel())
    x, y, z = (item.copy() for item in origin)
    real = np.full_like(x, section)
    active = np.ones(x.shape, dtype=bool)
    for _ in range(iterations):
        i = np.flatnonzero(active)
        if not i.size:
            break
        a, b, c = x[i], y[i], z[i]
        # Discard escaped samples before exponentiation, bounding all powers.
        radius2 = a * a + b * b + c * c
        if family == "quaternion_julia":
            radius2 += real[i] ** 2
        valid = radius2 <= 4
        active[i[~valid]] = False
        i, a, b, c, radius2 = i[valid], a[valid], b[valid], c[valid], radius2[valid]
        if family == "quaternion_julia":
            r = real[i]
            real[i] = r*r - a*a - b*b - c*c + constant[0]
            x[i], y[i], z[i] = 2*r*a + constant[1], 2*r*b + constant[2], 2*r*c + constant[3]
        else:
            radius = np.sqrt(radius2)
            polar = power * np.arccos(np.clip(np.divide(c, radius, out=np.ones_like(c), where=radius > 0), -1, 1))
            azimuth = power * np.arctan2(b, a)
            radial = radius ** power
            x[i] = radial * np.sin(polar) * np.cos(azimuth) + origin[0][i]
            y[i] = radial * np.sin(polar) * np.sin(azimuth) + origin[1][i]
            z[i] = radial * np.cos(polar) + origin[2][i]
    # Include the final escape check after the last iteration.
    return (active & (x*x + y*y + z*z + (real**2 if family == "quaternion_julia" else 0) <= 4)
            ).reshape((size,) * 3)


@lru_cache(maxsize=4)
def fractal_voxels(family, size, depth, power, iterations, section, constant):
    """Calculate the immutable cubic volume, without a project clock."""
    if family not in VOLUME_FRACTALS or type(size) is not int or not 16 <= size <= 96:
        raise ValueError("voxel fractals require a known family and size 16..96")
    if type(depth) is not int or not 1 <= depth <= 12:
        raise ValueError("voxel fractal depth must be in 1..12")
    if type(power) is not int or not 2 <= power <= 8 or type(iterations) is not int or not 4 <= iterations <= 64:
        raise ValueError("voxel escape power or iteration count exceeds its budget")
    if not (math.isfinite(section) and len(constant) == 4 and all(math.isfinite(x) for x in constant)):
        raise ValueError("quaternion section and constant must be finite")
    if family == "menger_sponge":
        grid = menger_voxels(size, depth)
    elif family == "sierpinski_tetrahedron":
        grid = tetrahedron_voxels(size, depth)
    else:
        grid = _escape_voxels(size, power, iterations, family, section, constant)
    grid.setflags(write=False)
    return grid


def prepared_voxel_field(config):
    kind = config["field_type"]
    a, b = config.get("field_julia_c", [-.8, .156])
    constant = (a, b, config.get("field_volume_julia_j", 0.), config.get("field_volume_julia_k", 0.))
    # Only the active controls enter the cache key.
    grid = fractal_voxels(kind, config.get("field_volume_size", 48),
                          config.get("field_volume_detail", 3) if kind in {"menger_sponge", "sierpinski_tetrahedron"} else 1,
                          config.get("field_volume_power", 8) if kind == "mandelbulb" else 2,
                          config.get("field_volume_iterations", 16) if kind in {"mandelbulb", "quaternion_julia"} else 4,
                          config.get("field_volume_julia_section", 0.) if kind == "quaternion_julia" else 0.,
                          constant if kind == "quaternion_julia" else (0., 0., 0., 0.))
    return project_voxels(grid, config.get("field_volume_view", "oblique"),
                          config.get("field_volume_slice", .5))

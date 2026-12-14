"""Bounded voxel fractals and common planar views of a scalar volume."""
from __future__ import annotations

from functools import lru_cache
import math

from .voxel_lattices import LATTICE_VOLUMES, lattice_voxels
from .voxel_sections import reslice_volume

RECURSIVE_VOLUMES = frozenset({
    "menger_sponge", "sierpinski_tetrahedron", "cantor_dust_3d", "vicsek_sponge",
    "cross_sponge", "sierpinski_octahedron",
})
BULB_VOLUMES = frozenset({"mandelbulb", "julia_bulb", "burning_bulb", "burning_julia_bulb"})
QUATERNION_VOLUMES = frozenset({"quaternion_julia", "quaternion_mandelbrot"})
ESCAPE_VOLUMES = BULB_VOLUMES | QUATERNION_VOLUMES | {"mandelbox"}
VOLUME_FRACTALS = RECURSIVE_VOLUMES | ESCAPE_VOLUMES | LATTICE_VOLUMES
MAX_ROTATED_VOXELS = 4_194_304
BURNING_JULIA_CONSTANT = (-.68, .12)


def rotate_voxels(grid, azimuth, elevation):
    """Rotate the lattice before projection, with inverse nearest-neighbor sampling."""
    import numpy as np

    if not azimuth and not elevation:
        return grid
    a, e = math.radians(azimuth), math.radians(elevation)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)
    yaw = np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]])
    pitch = np.array([[1, 0, 0], [0, ce, -se], [0, se, ce]])
    forward = pitch @ yaw
    inverse = forward.T
    xyz = np.array(grid.shape[::-1])
    center = (xyz - 1) / 2
    size = np.ceil(np.abs(forward) @ (xyz - 1) - 1e-10).astype(int) + 1
    if math.prod(size) > MAX_ROTATED_VOXELS:
        raise ValueError("rotated voxel lattice exceeds its 4194304-cell projection budget")
    width, height, depth = size
    result = np.zeros((depth, height, width), dtype=grid.dtype)
    x = (np.arange(width, dtype=np.float32) - (width - 1) / 2)[None, None, :]
    y = (np.arange(height, dtype=np.float32) - (height - 1) / 2)[None, :, None]
    for start in range(0, depth, 8):
        z = (np.arange(start, min(start + 8, depth), dtype=np.float32) - (depth - 1) / 2)[:, None, None]
        mapped = [np.floor(i*x + j*y + k*z + c + .5).astype(np.intp)
                  for (i, j, k), c in zip(inverse, center)]
        inside = np.ones(mapped[0].shape, dtype=bool)
        for indices, length in zip(mapped, xyz):
            inside &= (indices >= 0) & (indices < length)
            np.clip(indices, 0, length - 1, out=indices)
        result[start:start + len(z)] = np.where(inside, grid[mapped[2], mapped[1], mapped[0]], 0)
    return result


def project_voxels(grid, view, section):
    import numpy as np

    if view == "slice":
        return grid[round(section * (grid.shape[0] - 1))]
    if view == "density":
        return np.sqrt(grid.mean(axis=0))
    if view == "surface":
        # The closest occupied voxel supplies the scalar and its local depth gradient.
        occupied = grid > 0
        depth = grid.shape[0]
        nearest = depth - 1 - occupied[::-1].argmax(axis=0)
        present = occupied.any(axis=0)
        height = np.where(present, nearest, -1).astype(np.float64)
        dy, dx = np.gradient(height)
        light = np.clip((1 - .42 * dx - .56 * dy) / np.sqrt(1 + dx*dx + dy*dy), 0, 1)
        values = np.take_along_axis(grid, nearest[None, :, :], axis=0)[0]
        return np.where(present, values * (.3 + .7 * light), 0.)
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


def menger_voxels(size, depth, family="menger_sponge"):
    import numpy as np

    axis = (np.arange(size) + .5) / size
    live = np.ones((size,) * 3, dtype=bool)
    for _ in range(depth):
        phase = axis * 3
        middle = ((phase >= 1) & (phase < 2)).astype(np.uint8)
        count = middle[:, None, None] + middle[None, :, None] + middle[None, None, :]
        if family == "cantor_dust_3d":
            live &= count == 0
        elif family == "cross_sponge":
            live &= count >= 2
        elif family == "vicsek_sponge":
            live &= (count == 0) | (count == 3)
        else:
            live &= count < 2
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


def octahedron_voxels(size, depth):
    """Keep the six half-scale corner octahedra at every recursion."""
    import numpy as np

    axis = (np.arange(size) + .5) * (2 / size) - 1
    coordinates = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"))
    live = np.abs(coordinates).sum(axis=0) <= 1
    for _ in range(depth):
        best = np.abs(coordinates).argmax(axis=0)
        coordinates *= 2
        for i, component in enumerate(coordinates):
            component -= np.where(best == i, np.sign(component), 0)
        live &= np.abs(coordinates).sum(axis=0) <= 1
    return live


def _escape_voxels(size, power, iterations, family, section, constant, box_scale):
    import numpy as np

    extent = 2.2 if family == "mandelbox" else 1.45
    axis = (np.arange(size) + .5) * (2 * extent / size) - extent
    escape2 = 144. if family == "mandelbox" else 4.
    oz, oy, ox = np.meshgrid(axis, axis, axis, indexing="ij")
    origin = (ox.ravel(), oy.ravel(), oz.ravel())
    quaternion = family in QUATERNION_VOLUMES
    parameter_quat = family == "quaternion_mandelbrot"
    if parameter_quat:
        x, y, z, real = (np.zeros_like(origin[0]) for _ in range(4))
    else:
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
        if quaternion:
            radius2 += real[i] ** 2
        valid = radius2 <= escape2
        active[i[~valid]] = False
        i, a, b, c, radius2 = i[valid], a[valid], b[valid], c[valid], radius2[valid]
        if quaternion:
            r = real[i]
            # The parameter view varies real, i and j across the volume
            # and holds k fixed. A real-constant parameter slice would
            # discard the real-axis structure and be radially symmetric.
            tx, ty, tz, tw = (*[axis[i] for axis in origin], section) if parameter_quat else constant
            real[i] = r*r - a*a - b*b - c*c + tx
            x[i], y[i], z[i] = 2*r*a + ty, 2*r*b + tz, 2*r*c + tw
        elif family == "mandelbox":
            a, b, c = (2 * np.clip(axis, -1, 1) - axis for axis in (a, b, c))
            folded_radius2 = a*a + b*b + c*c
            scale = box_scale / np.maximum(.25, np.minimum(1., folded_radius2))
            x[i], y[i], z[i] = a*scale + origin[0][i], b*scale + origin[1][i], c*scale + origin[2][i]
        else:
            if family in {"burning_bulb", "burning_julia_bulb"}:
                a, b, c = np.abs(a), np.abs(b), np.abs(c)
            radius = np.sqrt(radius2)
            polar = power * np.arccos(np.clip(np.divide(c, radius, out=np.ones_like(c), where=radius > 0), -1, 1))
            azimuth = power * np.arctan2(b, a)
            radial = radius ** power
            tx, ty, tz = constant[:3] if family in {"julia_bulb", "burning_julia_bulb"} else (axis[i] for axis in origin)
            x[i] = radial * np.sin(polar) * np.cos(azimuth) + tx
            y[i] = radial * np.sin(polar) * np.sin(azimuth) + ty
            z[i] = radial * np.cos(polar) + tz
    # Include the final escape check after the last iteration.
    return (active & (x*x + y*y + z*z + (real**2 if quaternion else 0) <= escape2)
            ).reshape((size,) * 3)


@lru_cache(maxsize=4)
def fractal_voxels(family, size, depth, power, iterations, section, constant, box_scale=-1.7):
    """Calculate the immutable cubic volume, without a project clock."""
    if family not in VOLUME_FRACTALS or type(size) is not int or not 16 <= size <= 96:
        raise ValueError("voxel fractals require a known family and size 16..96")
    if type(depth) is not int or not 1 <= depth <= 12:
        raise ValueError("voxel fractal depth must be in 1..12")
    if type(power) is not int or not 2 <= power <= 8 or type(iterations) is not int or not 4 <= iterations <= 64:
        raise ValueError("voxel escape power or iteration count exceeds its budget")
    if not (math.isfinite(section) and len(constant) == 4 and all(math.isfinite(x) for x in constant)):
        raise ValueError("quaternion section and constant must be finite")
    if family == "mandelbox" and (not math.isfinite(box_scale) or not 1.1 <= abs(box_scale) <= 3.5):
        raise ValueError("Mandelbox scale magnitude must be in [1.1,3.5]")
    if family in {"menger_sponge", "cantor_dust_3d", "vicsek_sponge", "cross_sponge"}:
        grid = menger_voxels(size, depth, family)
    elif family == "sierpinski_tetrahedron":
        grid = tetrahedron_voxels(size, depth)
    elif family == "sierpinski_octahedron":
        grid = octahedron_voxels(size, depth)
    elif family in LATTICE_VOLUMES:
        grid = lattice_voxels(family, size)
    else:
        grid = _escape_voxels(size, power, iterations, family, section, constant, box_scale)
    grid.setflags(write=False)
    return grid


def view_volume(grid, config, *, view_key, slice_key):
    view, section = config.get(view_key, "oblique"), config.get(slice_key, .5)
    azimuth, elevation = config.get("field_volume_azimuth", 0.), config.get("field_volume_elevation", 0.)
    mode = config.get("field_volume_section_mode", "nearest")
    if view == "slice" and mode != "nearest":
        return reslice_volume(grid, section=section, mode=mode, azimuth=azimuth, elevation=elevation,
                              roll=config.get("field_volume_section_roll", 0),
                              thickness=config.get("field_volume_slab_thickness", .2),
                              samples=config.get("field_volume_slab_samples", 7))
    return project_voxels(rotate_voxels(grid, azimuth, elevation), view, section)


def prepared_voxel_field(config):
    kind = config["field_type"]
    if kind in LATTICE_VOLUMES:
        grid = lattice_voxels(kind, config.get("field_volume_size", 48),
                              config.get("field_volume_lattice_frequency", 1.5),
                              config.get("field_volume_lattice_thickness", .24),
                              config.get("field_volume_lattice_octaves", 1),
                              config.get("field_volume_lattice_gain", .38),
                              config.get("field_volume_lattice_phase", 0.))
        return view_volume(grid, config, view_key="field_volume_view", slice_key="field_volume_slice")
    a, b = config.get("field_julia_c", BURNING_JULIA_CONSTANT if kind == "burning_julia_bulb" else (-.8, .156))
    constant = (a, b, config.get("field_volume_julia_j", 0.), config.get("field_volume_julia_k", 0.))
    # Only the active controls enter the cache key.
    grid = fractal_voxels(kind, config.get("field_volume_size", 48),
                          config.get("field_volume_detail", 3) if kind in RECURSIVE_VOLUMES else 1,
                          config.get("field_volume_power", 8) if kind in BULB_VOLUMES else 2,
                          config.get("field_volume_iterations", 16) if kind in ESCAPE_VOLUMES else 4,
                          config.get("field_volume_julia_section", 0.) if kind in QUATERNION_VOLUMES else 0.,
                          constant if kind in {"quaternion_julia", "julia_bulb", "burning_julia_bulb"} else (0., 0., 0., 0.),
                          config.get("field_volume_box_scale", -1.7) if kind == "mandelbox" else -1.7)
    return view_volume(grid, config, view_key="field_volume_view", slice_key="field_volume_slice")

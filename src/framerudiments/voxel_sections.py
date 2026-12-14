"""Orthographic sub-voxel sections and slabs of bounded scalar volumes."""
from __future__ import annotations

import math


SECTION_MODES = frozenset({"nearest", "linear", "slab_mean", "slab_max"})
MAX_SECTION_SAMPLES = 4_194_304


def section_layout(shape, azimuth, elevation, roll):
    """Shared projection geometry for allocation-free (apart from 3×3) planning."""
    import numpy as np

    a, e, r = map(math.radians, (azimuth, elevation, roll))
    ca, sa, ce, se, cr, sr = math.cos(a), math.sin(a), math.cos(e), math.sin(e), math.cos(r), math.sin(r)
    yaw = np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]])
    pitch = np.array([[1, 0, 0], [0, ce, -se], [0, se, ce]])
    bank = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    forward = bank @ pitch @ yaw
    xyz = np.array(shape[::-1])
    size = (np.ceil(np.abs(forward) @ (xyz - 1) - 1e-10).astype(int) + 1)
    return xyz, size, forward.T


def _tap_count(mode, thickness, samples):
    return samples if mode in {"slab_mean", "slab_max"} and thickness else 1


def section_work_units(shape, config):
    mode = config.get("field_volume_section_mode", "nearest")
    if mode == "nearest":
        return 0
    _, size, _ = section_layout(shape, config.get("field_volume_azimuth", 0),
                                config.get("field_volume_elevation", 0), config.get("field_volume_section_roll", 0))
    count = int(size[0] * size[1]) * _tap_count(mode, config.get("field_volume_slab_thickness", .2),
                                              config.get("field_volume_slab_samples", 7))
    if count > MAX_SECTION_SAMPLES:
        raise ValueError("voxel section exceeds its 4194304-sample projection budget")
    return 32 * count


def _sample_linear(grid, xyz, x, y, z):
    import numpy as np

    coords = x, y, z
    lower = tuple(np.floor(axis).astype(np.intp) for axis in coords)
    frac = tuple(axis - i for axis, i in zip(coords, lower))
    result = np.zeros(x.shape, dtype=np.float64)
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                choices = a, b, c
                inds = tuple(i + pick for i, pick in zip(lower, choices))
                inside = np.ones(x.shape, dtype=bool)
                for i, extent in zip(inds, xyz):
                    inside &= (i >= 0) & (i < extent)
                px, py, pz = (np.clip(i, 0, extent - 1) for i, extent in zip(inds, xyz))
                weights = [p if pick else 1 - p for p, pick in zip(frac, choices)]
                result += np.where(inside, grid[pz, py, px] * weights[0] * weights[1] * weights[2], 0.)
    return result


def reslice_volume(grid, *, section, mode, azimuth=0., elevation=0., roll=0., thickness=.2, samples=7):
    """Sample a trilinear plane, or reduce a stack of planes, on one camera grid."""
    import numpy as np

    if grid.ndim != 3 or min(grid.shape) < 1:
        raise ValueError("voxel reslice needs a nonempty 3D grid")
    if (not isinstance(mode, str) or mode not in SECTION_MODES - {"nearest"} or type(samples) is not int or not 1 <= samples <= 17
            or not all(math.isfinite(v) for v in (section, azimuth, elevation, roll, thickness))
            or not 0 <= section <= 1 or not 0 <= thickness <= 1):
        raise ValueError("invalid voxel section settings")
    xyz, (width, height, depth), inv = section_layout(grid.shape, azimuth, elevation, roll)
    taps = _tap_count(mode, thickness, samples)
    if int(width * height) * taps > MAX_SECTION_SAMPLES:
        raise ValueError("voxel section exceeds its 4194304-sample projection budget")
    y, x = np.indices((height, width), dtype=np.float64)
    x -= (width - 1) / 2
    y -= (height - 1) / 2
    center = (xyz - 1) / 2
    base = (section - .5) * (depth - 1)
    span = thickness * (depth - 1)
    offsets = np.linspace(-span / 2, span / 2, taps) if taps > 1 else (0.,)
    result = np.zeros((height, width), dtype=np.float64)
    for offset in offsets:
        z = base + offset
        mapped = [a*x + b*y + c*z + origin for (a, b, c), origin in zip(inv, center)]
        section_view = _sample_linear(grid, xyz, *mapped)
        if mode == "slab_max":
            np.maximum(result, section_view, out=result)
        else:
            result += section_view
    return result if mode == "slab_max" else result / taps

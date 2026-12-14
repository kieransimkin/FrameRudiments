"""Finite voxel bands of triply periodic nodal surfaces."""
from __future__ import annotations

from functools import lru_cache
import math

from .io import number


LATTICE_VOLUMES = frozenset({"gyroid_lattice", "schwarz_p_lattice", "schwarz_d_lattice"})


def nodal_value(x, y, z, family):
    import numpy as np

    a, b, c = np.cos(x), np.cos(y), np.cos(z)
    if family == "schwarz_p_lattice":
        return (a + b + c) / 3
    i, j, k = np.sin(x), np.sin(y), np.sin(z)
    if family == "gyroid_lattice":
        return (i*b + j*c + k*a) / 1.5
    if family == "schwarz_d_lattice":
        return (i*j*k + i*b*c + a*j*c + a*b*k) / math.sqrt(2)
    raise ValueError("unknown nodal lattice")


@lru_cache(maxsize=4)
def lattice_voxels(family, size, frequency=1.5, thickness=.24, octaves=1, gain=.38, phase=0.):
    """Generate an immutable volume; higher harmonics add finite scale detail."""
    import numpy as np

    from .fractals import normalized_turn_radians

    if family not in LATTICE_VOLUMES or type(size) is not int or not 16 <= size <= 96:
        raise ValueError("nodal lattices require a known family and size 16..96")
    if type(octaves) is not int or not 1 <= octaves <= 4:
        raise ValueError("nodal octaves must be in 1..4")
    number(frequency, "lattice frequency", minimum=.5, maximum=8)
    number(gain, "lattice octave gain", minimum=0, maximum=.85)
    number(thickness, "lattice thickness", minimum=.02, maximum=1)
    angle = normalized_turn_radians(phase)
    axis = ((np.arange(size) + .5) / size - .5) * math.tau * frequency
    value, weight, total = np.zeros((size,) * 3, dtype=np.float64), 1., 0.
    for _ in range(octaves):
        # Double translation with frequency so all octaves move together.
        x, y, z = (axis[None, None, :] + angle, axis[None, :, None] + angle, axis[:, None, None] + angle)
        value += weight * nodal_value(x, y, z, family)
        total += weight
        weight *= gain
        if not weight:
            break
        axis *= 2
        angle *= 2
    grid = np.clip(1 - np.abs(value / total) / thickness, 0, 1)
    grid.setflags(write=False)
    return grid

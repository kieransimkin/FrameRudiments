"""Rational and memory-bearing planar maps for procedural fractal fields."""
from __future__ import annotations

import math

from .io import number


MAGNET_FAMILIES = frozenset({"magnet_i", "magnet_i_julia", "magnet_ii", "magnet_ii_julia"})
PHOENIX_FAMILIES = frozenset({"phoenix", "phoenix_julia"})
SPIDER_FAMILIES = frozenset({"spider", "spider_julia"})
ADVANCED_PLANAR_FAMILIES = MAGNET_FAMILIES | PHOENIX_FAMILIES | SPIDER_FAMILIES
MAGNET_COLORS = frozenset({"split", "escape", "convergence"})
PARAMETER_CENTERS = {
    "magnet_i": (1.3, 0.), "magnet_ii": (1.3, 0.), "phoenix": (-.25, 0.), "spider": (-.45, 0.),
}


def magnet_step(z, c, *, second=False):
    """Return the Magnet I/II iterate and a mask for non-removable poles."""
    import numpy as np

    z, c = np.broadcast_arrays(np.asarray(z, dtype=np.complex128), np.asarray(c, dtype=np.complex128))
    # With w=z−1, both ratios have the form 1 + w**n / denominator.
    # At c=0 the common factors cancel analytically, including at z=1.
    w = z - 1
    n = 3 if second else 2
    den = 3 * w * w + 3 * c * w + c * c if second else 2 * w + c
    zero_c = c == 0
    poles = (np.abs(den) <= 1e-14) & ~zero_c
    quotient = np.zeros_like(w)
    np.divide(w, n, out=quotient, where=zero_c)
    np.divide(w ** n, den, out=quotient, where=~(zero_c | poles))
    ratio = 1 + quotient
    return ratio * ratio, poles


def advanced_planar_field(
    u, v, *, family, center=(0., 0.), constant=(.54, .08), orbit_radius=0., phase=0.,
    zoom=1., rotation=0., iterations=96, escape_radius=4., power=2,
    phoenix_feedback=(-.5, 0.), spider_memory=.5, magnet_tolerance=1e-4,
    magnet_color="split", trap=None,
):
    """Evaluate the appropriate parameter or Julia plane with bounded orbit storage.

    The fixed-point tolerance identifies the Magnet basin of 1 within the
    iteration limit; it is not a proof of asymptotic convergence.
    """
    import numpy as np

    from .fractals import _coordinates, _orbit_measure, _pair, _plane, julia_constant

    if family not in ADVANCED_PLANAR_FAMILIES:
        raise ValueError("unknown advanced planar map family")
    if type(iterations) is not int or not 1 <= iterations <= 512:
        raise ValueError("planar iterations must be an integer in [1,512]")
    if type(power) is not int or not 2 <= power <= 8:
        raise ValueError("planar power must be an integer in [2,8]")
    escape_radius = number(escape_radius, "planar escape radius", minimum=2, maximum=64)
    phoenix = family in PHOENIX_FAMILIES
    magnet = family in MAGNET_FAMILIES
    spider = family in SPIDER_FAMILIES
    if phoenix:
        p = complex(*_pair(phoenix_feedback, "Phoenix feedback"))
        number(p.real, "Phoenix feedback real", minimum=-1.5, maximum=1.5)
        number(p.imag, "Phoenix feedback imaginary", minimum=-1.5, maximum=1.5)
    if spider:
        memory = number(spider_memory, "Spider memory", minimum=0, maximum=1)
    if magnet:
        magnet_tolerance = number(magnet_tolerance, "Magnet tolerance", minimum=1e-10, maximum=.01)
        if not isinstance(magnet_color, str) or magnet_color not in MAGNET_COLORS:
            raise ValueError("unknown Magnet colour mode")
    u, v = _coordinates(u, v)
    is_julia = family.endswith("_julia")
    if is_julia:
        c = julia_constant(constant, orbit_radius, phase)
        plane = _plane(u, v, zoom=zoom, rotation=rotation, center=center)
    else:
        shift = julia_constant(center, orbit_radius, phase)
        cx, cy = PARAMETER_CENTERS[family]
        plane = _plane(u, v, zoom=zoom, rotation=rotation, center=(cx + shift.real, cy + shift.imag))
        c = plane

    z = plane.copy() if is_julia or spider else np.zeros(plane.shape, dtype=np.complex128)
    if phoenix:
        previous = np.zeros_like(z)
    if spider:
        parameters = np.full(z.shape, c, dtype=np.complex128) if is_julia else c.copy()
    result = np.zeros(z.shape, dtype=np.float64)
    active = np.ones(z.shape, dtype=bool)
    measure = _orbit_measure(trap, z.shape)

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for index in range(iterations):
            if not active.any():
                break
            current = z[active]
            coeff = parameters[active] if spider else c if is_julia else c[active]
            if magnet:
                updated, poles = magnet_step(current, coeff, second=family.startswith("magnet_ii"))
            else:
                powered = current * current if power == 2 else current ** power
                updated = powered + coeff
                if phoenix:
                    updated += p * previous[active]
                    previous[active] = current
                elif spider:
                    parameters[active] = memory * coeff + updated
                poles = np.zeros(current.shape, dtype=bool)
            valid = np.isfinite(updated) & ~poles
            if measure is not None:
                measure.observe(active, updated, index, valid=valid)
            z[active] = updated
            magnitude = np.abs(updated)
            escaped = ~valid | (magnitude > escape_radius)
            settled = (valid & (np.abs(updated - 1) <= magnet_tolerance)) if magnet else np.zeros_like(escaped)
            terminal = escaped | settled
            if not terminal.any():
                continue
            indices = np.flatnonzero(active)
            if magnet:
                fraction = (index + 1) / (iterations + 1)
                if magnet_color == "split":
                    result.flat[indices[escaped]] = .5 * fraction
                    result.flat[indices[settled]] = 1 - .45 * fraction
                elif magnet_color == "escape":
                    result.flat[indices[escaped]] = fraction
                else:
                    result.flat[indices[settled]] = 1 - fraction
            else:
                # Dominant polynomial escape smoothing, as in the classic fields.
                distance = magnitude[escaped]
                distance = np.where(np.isfinite(distance), distance, escape_radius + 1)
                score = index + 1 - np.log(np.log(distance)) / math.log(power)
                result.flat[indices[escaped]] = np.clip(score / iterations, 0, 1)
            active.flat[indices[terminal]] = False
            if measure is not None:
                measure.mark_resolved(indices[terminal])
    return result if measure is None else measure.apply(result, iterations)

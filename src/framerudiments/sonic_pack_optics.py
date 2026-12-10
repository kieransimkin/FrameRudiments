"""Procedural optical plates sampled directly from the source clock."""

from math import cos, pi, sin, tau

from PIL import Image

OPTICS_MODES = ("moire-gate", "diffraction-fan", "polarisation-weave", "mirror-choir")


def _wave(np, angle):
    return 0.5 + 0.5 * np.cos(angle)


def _line(np, distance, width):
    return np.exp(-np.square(distance / width))


def _moire(np, x, y, beat, clock, bands, hit, density, phase):
    low, mid, high = bands
    # Two slightly misregistered transmission gratings are seen through
    # a rounded iris. Their product yields the wide interference fringes.
    scale = tau * (7 + 9 * density)
    iris_r = 0.63 + 0.14 * low + 0.06 * hit
    twist = 0.14 + 0.24 * mid
    a = scale * (x + 0.28 * y * y + 0.23 * y) + clock
    b = scale * (x - 0.28 * y * y - twist * y) - clock * 1.08 + phase
    distance = (x**4 + y**4) ** 0.25
    iris = np.clip(1 - (distance - iris_r) / 0.075, 0, 1)
    common = (_wave(np, a) * _wave(np, b)) ** 1.6 * iris
    envelope = _wave(np, a - b) ** 5 * iris
    rim = _line(np, distance - iris_r - 0.03, 0.018)
    ticks = _wave(np, np.arctan2(y, x) * 40 + beat * pi) ** 9
    return (0.72 * common + rim * 0.19,
            0.58 * envelope + iris * (0.15 + 0.18 * high) * _wave(np, b + 0.27) ** 4,
            0.57 * rim * (0.38 + 0.6 * hit + ticks * 0.43))


def _diffraction(np, x, y, beat, clock, bands, hit, density, phase):
    low, mid, high = bands
    # A single prism near the bottom emits diffracted orders. Wavelengths
    # spread with treble while lower bands broaden the illuminated source.
    dy = y + 0.60
    r = np.hypot(x, dy)
    angle = np.arctan2(x, np.maximum(dy, 0.0001))
    allow = np.clip(dy * 18, 0, 1)
    axis = 0.14 * sin(clock + 0.3 * phase) + 0.11 * mid
    count = 9 + 8 * density
    spread = 0.07 + high * 0.15
    energy = np.exp(-r * (0.5 + (1 - low) * 0.7)) * allow
    pulse = 0.62 + 0.38 * _wave(np, r * (15 - 5 * low) - beat * tau)
    aperture = _line(np, angle - axis, 0.80 + 0.30 * high) * energy
    ca = _wave(np, (angle - axis - spread) * count) ** (12 - 5 * low)
    cb = _wave(np, (angle - axis + spread) * count) ** (12 - 5 * low)
    vertex = _line(np, r, 0.052 + 0.033 * low + 0.020 * hit)
    ring = _line(np, r - 0.08 - 0.15 * hit, 0.015) * hit
    return (0.84 * ca * aperture * pulse + 0.27 * vertex,
            0.79 * cb * aperture * pulse + 0.35 * vertex,
            0.81 * vertex + 0.48 * ring + 0.31 * aperture * _line(np, angle - axis, 0.040))


def _polarisation(np, x, y, beat, clock, bands, hit, density, phase):
    low, mid, high = bands
    # Orthogonal ribbons weave over and under one another. Audio energy
    # changes their extinction and ellipticity, not just display gain.
    angle = 0.23 + 0.22 * sin(clock * 0.46) + 0.22 * mid
    u, v = x * cos(angle) + y * sin(angle), y * cos(angle) - x * sin(angle)
    pitch = tau * (3 + density * 6)
    h = pitch * (v + (0.07 + 0.15 * low) * np.sin(u * 5 + clock))
    w = pitch * (u + (0.08 + 0.13 * high) * np.cos(v * 5 - clock + phase))
    ribbons_a, ribbons_b = _wave(np, h) ** 7, _wave(np, w) ** 7
    parity = (np.cos(h * 0.5) * np.cos(w * 0.5)) > 0
    lobe = np.exp(-(x * x + y * y) * 1.30)
    a = ribbons_a * (1 - 0.73 * ribbons_b * parity)
    b = ribbons_b * (1 - 0.73 * ribbons_a * ~parity)
    polar_a = 0.54 + 0.46 * np.cos(v * 3.4 - beat * pi * 0.5) ** 2
    polar_b = 0.42 + 0.58 * np.sin(u * 3.8 + beat * pi * 0.5) ** 2
    return (0.88 * a * polar_a * lobe,
            0.82 * b * polar_b * lobe,
            (0.24 + 0.68 * hit + 0.22 * high) * ribbons_a * ribbons_b * lobe)


def _mirrors(np, x, y, beat, clock, bands, hit, density, phase):
    low, mid, high = bands
    # Repeated wedge reflections reveal separate concentric surfaces.
    # Reflection parity reverses the brush pattern without sharp cuts.
    n = 5 + round(7 * density)
    r = np.hypot(x, y)
    a = np.arctan2(y, x) + clock * 0.13 + phase * 0.25
    fold = np.abs((a + pi / n) % (tau / n) - pi / n) * n / pi
    blade = 0.28 + 0.35 * fold + 0.12 * low
    petals = _line(np, r - blade, 0.075 + 0.036 * mid) * (0.42 + 0.57 * fold)
    inner = _line(np, r - (blade - 0.10 - 0.10 * low), 0.014 + 0.010 * high)
    outer = _line(np, r - blade - 0.108, 0.020) * (0.38 + 0.62 * _wave(np, r * 22 - clock))
    sweep = _line(np, r - (0.12 + (beat % 1) * 0.77), 0.022 + 0.016 * high)
    blade_glints = _line(np, fold - 0.16 - 0.18 * sin(clock), 0.075)
    return (0.75 * petals * (0.55 + 0.45 * _wave(np, fold * 13 + r * 13 - clock)) + 0.58 * outer,
            0.73 * inner * (0.26 + 0.74 * blade_glints) + 0.22 * petals,
            0.45 * _line(np, r, 0.11) + (0.29 + hit * 0.52) * sweep * (petals + outer * 0.5))


_RENDERERS = dict(zip(OPTICS_MODES, (_moire, _diffraction, _polarisation, _mirrors), strict=True))


def render_optics(mode, size, time, beat, bands, hits, palette, seed, controls):
    """Render a seekable RGBA plate; all geometry uses pixel-correct centred axes."""
    import numpy as np

    render = _RENDERERS[mode]
    width, height = size
    short = min(size)
    xs = (np.arange(width, dtype=np.float32) + 0.5 - width * 0.5) / (short * 0.5)
    ys = (height * 0.5 - np.arange(height, dtype=np.float32) - 0.5) / (short * 0.5)
    x, y = xs[None, :], ys[:, None]
    hit = max((strength * max(0, 1 - age / 0.72) ** 2 for age, strength in hits), default=0)
    phase = ((seed % 65521) / 65521 + controls.get("phase", 0)) * tau
    clock = time * (0.55 + 2.85 * controls["speed"])
    masks = render(np, x, y, beat, clock, bands, hit, controls["density"], phase)
    ramp = np.exp(-0.78 * (x * x + y * y))
    colours = [np.asarray(palette[i % len(palette)], dtype=np.float32)[:3] / 255 for i in range(3)]
    output = np.empty((height, width, 4), dtype=np.uint8)
    for channel in range(3):
        light = sum(mask * colour[channel] for mask, colour in zip(masks, colours, strict=True))
        light = 0.015 + 0.045 * ramp * colours[1][channel] + (0.52 + controls["amount"] * 0.64) * light
        output[..., channel] = np.rint(np.clip(light, 0, 1) ** 0.80 * 255).astype(np.uint8)
    output[..., 3] = 255
    return Image.fromarray(output)

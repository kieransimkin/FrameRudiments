"""Seekable convection cycles for the CPU procedural field renderer."""

from math import cos, isfinite, sin, tau


def lava_phases(speeds, fps, *, period=36.0, initial=0.0):
    """Integrate per-frame speed multipliers once, before splitting into chunks.

    The sample at i controls the interval [i, i+1). The result is indexed by
    absolute frame, so reverse seeks and parallel renders need no hidden state.
    """

    def number(x):
        return type(x) in (float, int) and isfinite(x)

    if not all(map(number, (fps, period, initial))) or fps <= 0 or period <= 0:
        raise ValueError("finite initial phase and positive fps and period required")
    phase = initial % 1
    phases = []
    for speed in speeds:
        if not number(speed) or not 0 <= speed <= 16:
            raise ValueError("lava speed must be in [0, 16]")
        phases.append(phase)
        phase = (phase + speed / period / fps) % 1
    return tuple(phases)


def wax(u, v, phase, seed, size):
    """Smooth implicit wax surface. Unit coordinates are centred on the vessel."""
    import numpy as np

    angle = tau * (phase % 1)
    offset = seed * 2.399963229728653
    # Heat at the foot, cooling film at the neck. Droplets fuse into each
    # reservoir as their fields overlap, forming a bridge before separation.
    bottom = 0.475 + 0.014 * np.sin(8 * u + angle * 3 + offset)
    top = -0.496 + 0.012 * np.cos(10 * u - angle * 2 + offset)
    density = np.exp(-(((v - bottom) / 0.062) ** 2)) + 0.88 * np.exp(-(((v - top) / 0.044) ** 2))
    for i, (cycles, start, radius) in enumerate(
        (
            (2, 0.04, 0.198),
            (2, 0.51, 0.157),
            (3, 0.28, 0.111),
            (3, 0.76, 0.083),
            (4, 0.46, 0.059),
        )
    ):
        a = angle * cycles + start * tau + offset * (i + 1)
        heat = cos(a)
        # Cosine slows particles near each turning point. Rising hot wax
        # stretches vertically, then spreads while it cools at the top.
        y = 0.453 * heat
        x = 0.202 * sin(a) + 0.073 * sin(angle + i * 2.1 + offset)
        stretch = 0.76 + 0.63 * sin(a) ** 2 + 0.12 * sin(a)
        r = radius * size
        dx = (u - x + 0.24 * sin(a) * (v - y)) * stretch**0.5 / r
        dy = (v - y) * 2 / (r * stretch)
        density += np.exp(-(dx * dx + dy * dy))
    edge = np.clip((density - 0.32) / 0.13, 0, 1)
    body = edge * edge * (3 - 2 * edge)
    return np.clip(0.15 * density + body * (0.51 + 0.14 * density + 0.22 * v), 0, 1)


def render_lamp(
    mask,
    phase,
    *,
    size=1.0,
    intensity=1.0,
    seed=0,
    liquid="#001b99",
    wax_colour="#00bfff",
    highlight="#beffff",
):
    """Render a straight-alpha lamp on an L or RGBA silhouette, including holes."""
    from PIL import Image
    from .effect_graph_fields import render_procedural_field

    if not isinstance(mask, Image.Image) or mask.mode not in ("L", "RGBA"):
        raise ValueError("supply an L mask or RGBA alpha silhouette")
    if mask.mode == "L":
        ref = Image.new("RGBA", mask.size)
        ref.putalpha(mask)
    else:
        ref = mask
    stops = [
        dict(id=name, position=p, color=c)
        for name, p, c in (("liquid", 0, liquid), ("wax", 0.72, wax_colour), ("hot", 1, highlight))
    ]
    return render_procedural_field(
        ref,
        dict(
            field_type="lava_lamp",
            field_alpha_source="current",
            field_output="color",
            field_phase=phase,
            field_seed=seed,
            field_lava_size=size,
            field_lava_intensity=intensity,
            field_palette=stops,
        ),
    )


def light_room(room, lamp, origin=(0, 0), *, strength=1.0, reach=180.0, receiver=None):
    """Cast sampled lamp light onto an RGB(A) plate before compositing the lamp.

    origin places the lamp's top left on the room. reach is the Gaussian
    standard deviation in pixels. A room-sized L mask controls incidence.
    """
    import numpy as np
    from PIL import Image

    if (
        not isinstance(room, Image.Image)
        or room.mode not in ("RGB", "RGBA")
        or not isinstance(lamp, Image.Image)
        or lamp.mode != "RGBA"
    ):
        raise ValueError("expected RGB(A) room and RGBA lamp")
    if receiver is not None and (
        not isinstance(receiver, Image.Image) or receiver.mode != "L" or receiver.size != room.size
    ):
        raise ValueError("receiver must be a room-sized L mask")
    if (
        not isinstance(origin, (list, tuple))
        or len(origin) != 2
        or any(type(x) not in (int, float) or not isfinite(x) for x in (*origin, strength, reach))
        or not 0 <= strength <= 16
        or not 0.25 <= reach <= 65536
    ):
        raise ValueError("invalid lamp position, strength or reach")
    result = room.copy()
    bounds = lamp.getbbox()
    if not strength or not bounds:
        return result
    x0, y0, x1, y1 = bounds
    # Sample premultiplied colour in linear light. The weighted centroid
    # follows the brighter wax and ignores transparent hidden RGB.
    sample = lamp.crop(bounds)
    sample.thumbnail((128, 128), Image.Resampling.BOX)
    a = np.asarray(sample, dtype=np.float32) / 255
    rgb = a[:, :, :3]
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    emission = linear * a[:, :, 3:]
    power = emission.sum(axis=2)
    total = float(power.sum())
    if not total:
        return result
    colour = emission.mean(axis=(0, 1)) * strength
    cx = (
        origin[0]
        + x0
        + (x1 - x0) * ((np.arange(sample.width) + 0.5) @ power.sum(axis=0)) / total / sample.width
    )
    cy = (
        origin[1]
        + y0
        + (y1 - y0) * ((np.arange(sample.height) + 0.5) @ power.sum(axis=1)) / total / sample.height
    )
    left, right = max(0, int(cx - 4 * reach)), min(room.width, int(cx + 4 * reach) + 1)
    top, end = max(0, int(cy - 4 * reach)), min(room.height, int(cy + 4 * reach) + 1)
    if right <= left or end <= top:
        return result
    x = ((np.arange(left, right, dtype=np.float32) + 0.5 - cx) / reach) ** 2
    lut = np.arange(256, dtype=np.float32) / 255
    lut = np.where(lut <= 0.04045, lut / 12.92, ((lut + 0.055) / 1.055) ** 2.4)
    for y in range(top, end, 96):
        box = (left, y, right, min(end, y + 96))
        dy = ((np.arange(y, box[3], dtype=np.float32) + 0.5 - cy) / reach) ** 2
        falloff = np.exp(-0.5 * (x + dy[:, None]))
        if receiver is not None:
            falloff *= np.asarray(receiver.crop(box), dtype=np.float32) / 255
        patch = np.array(room.crop(box))
        energy = lut[patch[:, :, :3]]
        energy += (1 - energy) * np.minimum(1, falloff[:, :, None] * colour)
        srgb = np.where(energy <= 0.0031308, 12.92 * energy, 1.055 * energy ** (1 / 2.4) - 0.055)
        patch[:, :, :3] = np.rint(255 * srgb).astype(np.uint8)
        result.paste(Image.fromarray(patch), (left, y))
    return result

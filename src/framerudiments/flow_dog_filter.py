"""Locally flow-guided difference of Gaussians, bounded CPU reference.

A four-direction edge-normal field determines the Gaussian sampling direction;
the perpendicular direction integrates the signed response before thresholding.
It is deliberately not a claim of proprietary curved-streamline shader parity.
"""
import math

from PIL import Image


def _directional_average(field, alpha, direction, sigma, border, *, tangent=False):
    import numpy as np

    if sigma == 0:
        return field.copy()
    support = math.ceil(3 * sigma)
    directions = ((1, 0), (1, 1), (0, 1), (-1, 1))
    weighted = np.pad(field * alpha, support, mode=border)
    coverage = np.pad(alpha, support, mode=border)
    h, w = field.shape
    result = np.empty_like(field)
    rows = min(32, max(1, 131072 // w))
    for top in range(0, h, rows):
        stop = min(h, top + rows)
        target = result[top:stop]
        isotropic = direction[top:stop] == 4
        target[isotropic] = 0
        for index, (dx, dy) in enumerate(directions):
            selected = direction[top:stop] == index
            if not (selected | isotropic).any():
                continue
            if tangent:
                dx, dy = -dy, dx
            step = math.hypot(dx, dy)
            extent = math.ceil(3 * sigma / step)
            acc = np.zeros_like(target)
            mass = np.zeros_like(target)
            for k in range(-extent, extent + 1):
                weight = math.exp(-.5 * (k * step / sigma) ** 2)
                sy, sx = support + k * dy, support + k * dx
                acc += weighted[top + sy:stop + sy, sx:sx + w] * weight
                mass += coverage[top + sy:stop + sy, sx:sx + w] * weight
            np.divide(acc, mass, out=acc, where=mass > 1e-8)
            values = np.where(mass > 1e-8, acc, field[top:stop])
            target[selected] = values[selected]
            target[isotropic] += values[isotropic] * .25
    return result


def render_flow_dog(image, config):
    import numpy as np

    radius = config.get("filter_radius", 1.5)
    mix = config.get("filter_mix", 1)
    if radius == 0 or mix == 0:
        return image.copy()
    raw = np.asarray(image)
    alpha = raw[..., 3].astype(np.float32) / 255
    luma = (raw[..., :3] @ np.array([.2126, .7152, .0722], np.float32)) / 255
    # Build orientation from visible premultiplied luminance only.
    border = "edge" if config.get("filter_border", "clamp") == "clamp" else "constant"
    visible = np.pad(luma * alpha, 1, mode=border)
    direction = np.empty(alpha.shape, dtype=np.uint8)
    for top in range(0, image.height, 32):
        stop = min(image.height, top + 32)
        gx = visible[top + 1:stop + 1, 2:] - visible[top + 1:stop + 1, :-2]
        gy = visible[top + 2:stop + 2, 1:-1] - visible[top:stop, 1:-1]
        direction[top:stop] = np.where(np.hypot(gx, gy) > 1e-6,
                                       np.mod(np.rint(np.arctan2(gy, gx) * 4 / np.pi), 4), 4).astype(np.uint8)
    del visible
    narrow = _directional_average(luma, alpha, direction, radius, border)
    broad = _directional_average(luma, alpha, direction, radius * config.get("filter_dog_ratio", 1.6), border)
    narrow -= config.get("filter_dog_tau", .99) * broad
    del broad, luma
    response = _directional_average(narrow, alpha, direction, config.get("filter_dog_tangent_sigma", 3), border, tangent=True)
    del narrow, direction, alpha
    phi = config.get("filter_dog_phi", 2)
    output = Image.new("RGBA", image.size)
    for top in range(0, image.height, 32):
        stop = min(image.height, top + 32)
        ink = 1 + np.tanh(np.minimum(0, response[top:stop]) * phi)
        block = raw[top:stop].copy()
        block[..., :3] = np.uint8(np.rint(block[..., :3] * (1 - mix) + 255 * mix * ink[..., None]))
        block[block[..., 3] == 0, :3] = 0
        output.paste(Image.fromarray(block), (0, top))
    return output

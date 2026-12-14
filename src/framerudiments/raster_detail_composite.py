"""Display-only, non-replacing luminance texture for raster zoom."""

import numpy as np
from PIL import Image, ImageChops, ImageFilter


def detail_plane(im, *, gain=1):
    """Signed fine texture, encoded around 128. Flat input is neutral."""
    luma = im.convert("L")
    alpha = im.getchannel("A")
    blur = ImageFilter.GaussianBlur(1.5)
    if alpha.getextrema() == (255, 255):
        low = np.asarray(luma.filter(blur), dtype=np.float32)
    else:
        # Ignore transparent neighbours instead of treating them as black.
        coverage = np.asarray(alpha.filter(blur), dtype=np.float32)
        masked = np.asarray(ImageChops.multiply(luma, alpha).filter(blur), dtype=np.float32)
        low = np.divide(
            255 * masked, coverage, out=np.asarray(luma, dtype=np.float32).copy(), where=coverage > 4
        )
    high = np.asarray(luma, dtype=np.float32) - low
    plane = Image.fromarray(np.uint8(np.rint(np.clip(high * gain + 128, 0, 255)))).convert("RGBA")
    plane.putalpha(alpha)
    return plane


def add_detail(base, patch, strength=1.65):
    """Keep base RGB and apply only alpha-weighted fine luminance changes."""
    p = np.asarray(patch, dtype=np.float32)
    delta = (p[:, :, 0] - 128) * p[:, :, 3] * (strength / 255)
    if not np.any(delta):
        return base
    b = np.asarray(base.convert("RGB"), dtype=np.float32)
    lum = base.convert("L")
    existing = np.asarray(lum, dtype=np.float32) - np.asarray(
        lum.filter(ImageFilter.GaussianBlur(1.15)), dtype=np.float32
    )
    # Fade out incoming edges that oppose strong detail already present.
    oppose = existing * delta < 0
    keep = np.where(oppose, 1 - np.clip((abs(existing) - 2) / 9, 0, 1), 1)
    delta *= keep
    # Leave room at black/white to avoid clipping neighbouring texture.
    bounds = np.where(delta >= 0, 255 - b.max(axis=2), b.min(axis=2))
    delta = np.sign(delta) * np.minimum(abs(delta), 0.82 * np.maximum(bounds, 0))
    rgb = Image.fromarray(np.uint8(np.rint(b + delta[:, :, None]))).convert("RGBA")
    rgb.putalpha(base.getchannel("A"))
    return rgb


def overlay_colour(base, patch):
    """Apply standard RGB Overlay through only the patch's coverage."""
    bottom = base.convert("RGB")
    rgb = ImageChops.overlay(bottom, patch.convert("RGB"))
    mixed = Image.composite(rgb, bottom, patch.getchannel("A")).convert("RGBA")
    mixed.putalpha(base.getchannel("A"))
    return mixed

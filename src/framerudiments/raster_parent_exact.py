"""Prompt-derived fine detail with exact integer recovery of the parent raster."""

import numpy as np
from PIL import Image


def _blocks(array, k):
    h, w = (n // k for n in array.shape[:2])
    c = array.shape[2]
    return array.reshape(h, k, w, k, c).transpose(0, 2, 4, 1, 3).reshape(h, w, c, k * k)


def _pixels(blocks, k):
    h, w, c = blocks.shape[:3]
    return blocks.reshape(h, w, c, k, k).transpose(0, 3, 1, 4, 2).reshape(h * k, w * k, c)


def exact_parent_detail(parent, baseline, candidate, *, gain=1.35):
    """Add new sub-parent detail without changing any parent-pixel area sum."""
    mode = "RGBA" if "A" in parent.getbands() else "RGB"
    parent, baseline, candidate = (image.convert(mode) for image in (parent, baseline, candidate))
    if baseline.size != candidate.size:
        raise ValueError("RasterMoves refinement changed the exact depth raster size")
    k = baseline.width // parent.width
    if k < 2 or baseline.size != (parent.width * k, parent.height * k):
        raise ValueError("exact parent preservation needs an integer output scale on both axes")
    output = np.empty((baseline.height, baseline.width, len(mode)), dtype=np.uint8)
    # Work in bounded groups of block rows. This does not cap image size.
    stripe = max(1, (512 * 1024) // (baseline.width * k))
    for start in range(0, parent.height, stripe):
        end = min(parent.height, start + stripe)
        extent = (0, k * start, baseline.width, k * end)
        p = np.asarray(parent.crop((0, start, parent.width, end)), dtype=np.int32)
        b = _blocks(np.asarray(baseline.crop(extent), dtype=np.float32), k)
        y = _blocks(np.asarray(candidate.crop(extent), dtype=np.float32), k)
        inherited = b - b.mean(axis=-1, keepdims=True)
        fresh = y - b
        fresh -= fresh.mean(axis=-1, keepdims=True)
        if mode == "RGBA":
            fresh[:, :, 3, :] = 0  # A prompted RGB texture must not invent coverage.
        energy = np.sum(inherited * inherited, axis=-1, keepdims=True)
        opposing = np.minimum(0, np.sum(inherited * fresh, axis=-1, keepdims=True))
        fresh -= inherited * np.divide(opposing, energy, out=np.zeros_like(opposing), where=energy > 1e-8)
        detail = inherited + gain * fresh
        detail -= detail.mean(axis=-1, keepdims=True)
        center = p[..., None].astype(np.float32)
        pos = detail.max(axis=-1, keepdims=True)
        neg = -detail.min(axis=-1, keepdims=True)
        upper = np.divide(255 - center, pos, out=np.full_like(pos, np.inf), where=pos > 1e-8)
        lower = np.divide(center, neg, out=np.full_like(neg, np.inf), where=neg > 1e-8)
        values = np.clip(center + detail * np.minimum(1, np.minimum(upper, lower)), 0, 255)
        quantized = np.floor(values).astype(np.int16)
        target = p * (k * k)
        deficit = target - quantized.sum(axis=-1, dtype=np.int32)
        if np.any((deficit < 0) | (deficit > k * k)):
            raise ValueError("RasterMoves parent recovery rounding failed")
        rank = np.argsort(np.argsort(quantized - values, axis=-1, kind="stable"), axis=-1, kind="stable")
        quantized += rank < deficit[..., None]
        if np.any((quantized < 0) | (quantized > 255)) or not np.array_equal(
            quantized.sum(axis=-1, dtype=np.int32), target
        ):
            raise ValueError("RasterMoves output did not recover the parent pixel sums")
        output[k * start : k * end] = _pixels(quantized, k)
    return Image.fromarray(output)

"""Seek-safe frame-timed reveals of newly available raster depth."""
from collections import defaultdict
from math import ceil, log2

from PIL import Image

MAX_LOD_BLEND_FRAMES = 120


def frame_depth_weights(zoom, native_zoom, frames, previous_zooms):
    """Apply a causal smoothstep window to requested depths, newest sample first.

    A step request reaches full weight on its Nth encoded frame. Reverse
    motion clamps older requests at the current finest useful depth so the
    renderer never fetches excessive detail for a zoomed-out view.
    """
    def depth(z):
        return max(0, ceil(log2(z / native_zoom))) if z > native_zoom else 0

    if len(previous_zooms) != frames - 1:
        raise ValueError("RasterMoves frame fade requires exactly one zoom per previous frame")
    current = depth(zoom)
    weights = defaultdict(float)
    last = 0.
    for i, z in enumerate((zoom, *previous_zooms), 1):
        t = i / frames
        area = t * t * (3 - 2 * t)
        weights[min(current, depth(z))] += area - last
        last = area
    return dict(sorted(weights.items()))


def blend_depth_views(weights, source_at):
    """Combine views sampling the same current camera pose in premultiplied alpha."""
    if len(weights) == 1:
        return source_at(next(iter(weights)))
    import numpy as np

    result = None
    for level, weight in weights.items():
        surface = source_at(level).convert("RGBa")
        pixels = np.asarray(surface, dtype=np.float32)
        if result is None:
            result = pixels * weight
        else:
            result += pixels * weight
    return Image.fromarray(np.uint8(np.rint(np.clip(result, 0, 255))), "RGBa").convert("RGBA")

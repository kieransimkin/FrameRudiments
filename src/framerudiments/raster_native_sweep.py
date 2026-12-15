"""Generate a complete native-pixel canvas before splitting its overlapping atlas files."""

from functools import lru_cache

import numpy as np
from PIL import Image

from .raster_swept_detail import _starts


def native_crop_sweep(parent, generate, *, window=768, overlap=256, band_height=256, on_fragment=None):
    """Generate each 2x window from a common unblended previous-stage canvas."""
    if not 0 < overlap < window or band_height < 1:
        raise ValueError("Native sweep windows must overlap and use a positive band height.")
    w, h = parent.size
    xs, ys = _starts(w, window, overlap), _starts(h, window, overlap)
    rows = []
    for y in ys:
        for x in xs:
            right, bottom = min(x + window, w), min(y + window, h)
            box = (x, y, right, bottom)
            raw = np.asarray(parent.crop(box).convert("RGB"))
            if raw.shape[:2] != (window, window):
                raw = np.pad(
                    raw, ((0, window - raw.shape[0]), (0, window - raw.shape[1]), (0, 0)), mode="edge"
                )
            handle = generate(Image.fromarray(raw), box)
            rows.append((2 * x, 2 * y, 2 * right, 2 * bottom, handle))
            if on_fragment is not None:
                on_fragment(handle, box)

    @lru_cache(maxsize=max(4, 2 * len(xs)))
    def get(index):
        handle = rows[index][-1]
        if isinstance(handle, Image.Image):
            pixels = np.asarray(handle.convert("RGB"))
        else:
            with Image.open(handle) as image:
                pixels = np.asarray(image.convert("RGB"))
        if pixels.shape[:2] != (2 * window, 2 * window):
            raise ValueError("The prompted model did not return an exact native 2x window.")
        return pixels

    def weights(size):
        v = np.arange(size, dtype=np.float32) + 0.5
        f = np.minimum(np.minimum(v, size - v) / (2 * overlap), 1)
        return f * f * (3 - 2 * f)

    result = Image.new("RGB", (2 * w, 2 * h))
    for top in range(0, 2 * h, band_height):
        stop = min(2 * h, top + band_height)
        totals = np.zeros((stop - top, 2 * w), np.float32)
        rgb = np.zeros((stop - top, 2 * w, 3), np.float32)
        for i, (x, y, right, bottom, _) in enumerate(rows):
            a, b = max(top, y), min(stop, bottom)
            if a >= b:
                continue
            mask = weights(bottom - y)[a - y : b - y, None] * weights(right - x)[None, :]
            rgb[a - top : b - top, x:right] += get(i)[a - y : b - y, : right - x] * mask[..., None]
            totals[a - top : b - top, x:right] += mask
        if np.any(totals <= 0):
            raise ValueError("Prompted pan atlas has uncovered pixels; do not fall back to an older depth.")
        pixels = np.uint8(np.clip(np.rint(rgb / totals[..., None]), 0, 255))
        result.paste(Image.fromarray(pixels), (0, top))
    return result


def verify_stitched_atlases(tiles, bounds, output_depths, side):
    """Reject holes, mismatched overlap pixels, or missing depth levels."""
    if not output_depths or {tile.zoom for tile in tiles} != set(output_depths):
        raise ValueError("Shared pan atlas is missing required depth levels.")
    for depth in output_depths:
        density = side * depth
        w, h = round(bounds.width * density), round(bounds.height * density)
        parts = []
        for tile in tiles:
            if tile.zoom != depth:
                continue
            left, top, right, bottom = (
                (tile.bounds.x0 - bounds.x0) * density,
                (tile.bounds.y0 - bounds.y0) * density,
                (tile.bounds.x1 - bounds.x0) * density,
                (tile.bounds.y1 - bounds.y0) * density,
            )
            a, b, c, d = round(left), round(top), round(right), round(bottom)
            if any(abs(x - y) > 1e-6 for x, y in zip((left, top, right, bottom), (a, b, c, d), strict=True)):
                raise ValueError("Shared pan tiles are not aligned to the native pixel grid.")
            if not (0 <= a < c <= w and 0 <= b < d <= h and tile.image.size == (c - a, d - b)):
                raise ValueError("Shared pan tile is not within the registered footprint.")
            parts.append((a, b, c, d, tile.image))
        cuts = sorted({0, w, *(v for a, _, c, _, _ in parts for v in (a, c))})
        for x, y in zip(cuts, cuts[1:]):
            covered = 0
            for top, bottom in sorted((b, d) for a, b, c, d, _ in parts if a <= x and c >= y):
                if top > covered:
                    break
                covered = max(covered, bottom)
            if covered != h:
                raise ValueError(f"Shared {depth}x pan atlas has an uncovered gap.")
        for i, (a, b, c, d, img) in enumerate(parts):
            for x, y, r, t, other in parts[i + 1 :]:
                left, top, rt, bt = max(a, x), max(b, y), min(c, r), min(d, t)
                if left >= rt or top >= bt:
                    continue
                for j in range(top, bt, 128):
                    stop = min(bt, j + 128)
                    one = img.crop((left - a, j - b, rt - a, stop - b))
                    two = other.crop((left - x, j - y, rt - x, stop - y))
                    if one.tobytes() != two.tobytes():
                        raise ValueError(f"Shared {depth}x pan tile overlap does not match pixel for pixel.")

"""Signed, alpha-normalized spatial detail control in source pixel coordinates."""
from PIL import Image
from .io import fields, number


def validate_sharpen(config):
    fields(config, {"strength"}, "source sharpen")
    if "strength" not in config:
        raise ValueError("Source sharpen needs an explicit strength")
    return {"strength": number(config["strength"], "strength", minimum=-1, maximum=1)}


def sharpen(image, config):
    """3x3 binomial detail residual, with edge replication and unchanged alpha.

    -1 is the alpha-weighted local mean, 0 exact identity, +1 adds the
    full high-pass residual. Hidden RGB never contributes to visible edges.
    Process bounded row blocks rather than allocating a whole float raster.
    """
    import numpy as np

    strength = validate_sharpen(config)["strength"]
    if image.mode != "RGBA":
        raise ValueError("Source sharpen requires RGBA")
    if not strength:
        return image.copy()
    width, height = image.size
    result = Image.new("RGBA", image.size)
    try:
        # Keep float work arrays under a fixed pixel budget at wide resolutions.
        rows = max(1, min(128, 262144 // width))
        for y in range(0, height, rows):
            end = min(y + rows, height)
            with image.crop((0, max(y-1, 0), width, min(end+1, height))) as tile:
                raw = np.asarray(tile, dtype=np.uint8)
            raw = np.pad(raw, ((int(y == 0), int(end == height)), (1, 1), (0, 0)), mode="edge")
            center = raw[1:-1, 1:-1]
            alpha = raw[..., 3:4].astype(np.float32)
            weighted = raw[..., :3].astype(np.float32) * alpha
            total = np.zeros(center.shape[:2] + (1,), dtype=np.float32)
            rgb = np.zeros(center.shape[:2] + (3,), dtype=np.float32)
            for dy, wy in enumerate((1, 2, 1)):
                for dx, wx in enumerate((1, 2, 1)):
                    weight = wx * wy
                    total += weight * alpha[dy:dy+end-y, dx:dx+width]
                    rgb += weight * weighted[dy:dy+end-y, dx:dx+width]
            original = center[..., :3].astype(np.float32)
            average = np.divide(rgb, total, out=original.copy(), where=total > 0)
            changed = np.rint(np.clip(original + strength * (original-average), 0, 255)).astype(np.uint8)
            output = center.copy()
            output[..., :3] = np.where(center[..., 3:4] > 0, changed, center[..., :3])
            with Image.fromarray(output) as block:
                result.paste(block, (0, y))
        return result
    except BaseException:
        result.close()
        raise

"""Colour- and anchor-preserving luminance refinement for registered pan extensions."""

import numpy as np
from scipy.ndimage import gaussian_filter


def crossing_residual(original, edited):
    """Keep the prompt's native-scale changes, not overall lighting or palette."""
    a, b = np.asarray(original, np.float32), np.asarray(edited, np.float32)
    if a.shape != b.shape or a.ndim != 3 or a.shape[2] != 3:
        raise ValueError("Crossing edit must match its registered RGB input.")
    change = (b - a) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    change -= 0.92 * gaussian_filter(change, 22, mode="reflect")
    change -= gaussian_filter(change, 31, mode="reflect")
    return np.clip(0.84 * change, -42, 42)[..., None]


def extension_weight(bounds, core_boxes, feather=175):
    """Protect all pixel footprints touched by same-depth original anchors."""
    x0, y0, x1, y1 = bounds
    if feather <= 0:
        raise ValueError("Anchor feather must be positive.")
    weight = np.ones((y1 - y0, x1 - x0), np.float32)
    x = np.arange(x0, x1, dtype=np.float64)
    y = np.arange(y0, y1, dtype=np.float64)
    for left, top, right, bottom in core_boxes:
        if right + feather < x0 or left - feather > x1 or bottom + feather < y0 or top - feather > y1:
            continue
        dx = np.maximum(np.maximum(left - x - 1, x - right), 0)
        dy = np.maximum(np.maximum(top - y - 1, y - bottom), 0)
        t = np.clip(np.hypot(dx[None, :], dy[:, None]) / feather, 0, 1)
        np.minimum(weight, t * t * (3 - 2 * t), out=weight)
    return weight


def apply_crossing_luma(original, change):
    """Use one bounded integer increment for RGB, without saturating one channel."""
    rgb = np.asarray(original, dtype=np.uint8)
    step = np.rint(np.clip(change, -255, 255)).astype(np.int16)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or step.shape != rgb.shape[:2]:
        raise ValueError("Crossing luminance field does not match its RGB image.")
    step = np.clip(step, -np.min(rgb, axis=2).astype(np.int16), 255 - np.max(rgb, axis=2).astype(np.int16))
    return np.uint8(rgb.astype(np.int16) + step[..., None])

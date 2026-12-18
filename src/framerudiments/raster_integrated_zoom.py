"""Display-only reconstruction of a fixed-anchor stack of 2× RGB crops."""

from math import ceil, floor, log2
from numbers import Real

import numpy as np
from PIL import Image

from .raster_pan_atlas import Rect, RegisteredTile, _smootherstep


def _radius(side, anchor):
    # Scale each half-axis independently. The selected point stays at zero
    # even for a very off-centre crop, and the nearest tile edge is at one.
    u = (np.arange(side, dtype=np.float32) + .5) / side

    def axis(c):
        return (u - c) / np.where(u < c, np.float32(c), np.float32(1 - c))

    x, y = map(axis, anchor)
    return np.sqrt(x[None, :] ** 2 + y[:, None] ** 2)


def _preview(parent, box):
    return np.asarray(parent.resize(parent.size, Image.Resampling.LANCZOS, box=box))


def _image(data):
    return Image.fromarray(np.clip(np.rint(data), 0, 255).astype(np.uint8))


def _integrate(tiles, anchor):
    try:
        import cv2
    except ImportError as error:
        raise ValueError("Integrated zoom requires the motion_flow extra") from error

    side = tiles[0].image.width
    half = side / 2
    x, y = (half * c for c in anchor)
    box = x, y, x + half, y + half
    radius = _radius(side, anchor)
    # Return to the inherited colour before fading out the last fine lines.
    fine = 1 - _smootherstep((radius - .48) / (.995 - .48))
    broad = 1 - _smootherstep((radius - .22) / (.93 - .22))
    scale = min(side, max(32, side // 28))
    for parent, child in zip(tiles, tiles[1:]):
        ref = _preview(parent.image, box)
        delta = cv2.subtract(np.asarray(child.image), ref, dtype=cv2.CV_32F)
        coarse = cv2.resize(delta, (scale, scale), interpolation=cv2.INTER_AREA)
        low = cv2.resize(coarse, (side, side), interpolation=cv2.INTER_CUBIC)
        delta *= fine[..., None]
        delta += low * (broad - fine)[..., None]
        child.image = _image(delta + ref)

    # Feed only the filtered difference back through the display pyramid.
    # Stop above level zero so separate visits share an identical wide view.
    left, top = floor(x), floor(y)
    right, bottom = ceil(x + half), ceil(y + half)
    # Pillow boxes use pixel edges. OpenCV's inverse map uses pixel centres.
    mapping = np.array([[2., 0., 2 * (left - x) + .5], [0., 2., 2 * (top - y) + .5]])
    for i in range(len(tiles) - 2, 0, -1):
        parent, child = tiles[i:i + 2]
        residual = cv2.subtract(np.asarray(child.image), _preview(parent.image, box), dtype=cv2.CV_32F)
        down = cv2.warpAffine(
            cv2.GaussianBlur(residual, (7, 7), .78), mapping, (right - left, bottom - top),
            flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_CONSTANT,
        )
        pixels = np.array(parent.image)
        roi = pixels[top:bottom, left:right]
        roi[:] = np.clip(np.rint(roi + down), 0, 255).astype(np.uint8)
        parent.image = Image.fromarray(pixels)


def _fade(t):
    # Exact endpoints let AtlasCompositor skip fully hidden levels.
    if t <= 0:
        return 0.
    if t >= 1:
        return 1.
    return float(_smootherstep(t))


def integrated_branch(images, anchor, handoff_zoom):
    """Prepare registered display copies plus their continuous log-zoom opacity."""
    images = tuple(images)
    if not 2 <= len(images) <= 41:
        raise ValueError("Provide a root and 1–40 successive 2× crops")
    if not all(isinstance(im, Image.Image) and im.mode == "RGB" and
               im.width == im.height and im.size == images[0].size for im in images):
        raise ValueError("Integrated zoom requires equally sized square RGB images")

    def real(value):
        return isinstance(value, Real) and not isinstance(value, bool)

    if (not isinstance(anchor, (list, tuple, np.ndarray)) or np.ndim(anchor) != 1 or len(anchor) != 2
            or not all(real(v) and 0 <= v <= 1 for v in anchor)):
        raise ValueError("Expected a normalized (x, y) anchor")
    if not real(handoff_zoom) or not 1 <= handoff_zoom < 2:
        raise ValueError("handoff_zoom must be at least 1 and below 2")
    anchor = tuple(map(float, anchor))
    tiles = []
    for depth, image in enumerate(images):
        width = 1 / (2**depth)
        x, y = (c * (1 - width) for c in anchor)
        tiles.append(RegisteredTile(Rect(x, y, x + width, y + width), 2 ** depth, image))
    _integrate(tiles, anchor)
    final = tiles[-1].zoom
    gate_span = min(.86, log2(final / handoff_zoom))

    def opacity(zoom, level):
        if level == 1:
            return 1.
        gate = _fade(log2(zoom / handoff_zoom) / gate_span)
        stops = log2(zoom / level)
        # No level follows the last tile. Reach full weight at the peak,
        # with zero slope, then retrace the same curve on the way out.
        if level == final:
            return gate * _fade((stops + 1.45) / 1.45)
        return gate * _fade((stops + .93) / 1.63)

    return tiles, opacity

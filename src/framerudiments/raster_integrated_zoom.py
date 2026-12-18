"""Display-only reconstruction of a fixed-anchor stack of 2× RGB crops."""

from math import ceil, floor, log2
from numbers import Real

import numpy as np
from PIL import Image

from .raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, _smootherstep, viewport


def _radius(size, anchor):
    # Scale each half-axis independently. The selected point stays at zero
    # even for a very off-centre crop, and the nearest tile edge is at one.
    def axis(side, c):
        u = (np.arange(side, dtype=np.float32) + .5) / side
        return (u - c) / np.where(u < c, np.float32(c), np.float32(1 - c))

    x, y = map(axis, size, anchor)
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

    size = tiles[0].image.size
    w, h = (side / 2 for side in size)
    x, y = w * anchor[0], h * anchor[1]
    box = x, y, x + w, y + h
    radius = _radius(size, anchor)
    # Return to the inherited colour before fading out the last fine lines.
    fine = 1 - _smootherstep((radius - .48) / (.995 - .48))
    broad = 1 - _smootherstep((radius - .22) / (.93 - .22))
    scale = tuple(min(side, max(32, side // 28)) for side in size)
    for parent, child in zip(tiles, tiles[1:]):
        ref = _preview(parent.image, box)
        delta = cv2.subtract(np.asarray(child.image), ref, dtype=cv2.CV_32F)
        coarse = cv2.resize(delta, scale, interpolation=cv2.INTER_AREA)
        low = cv2.resize(coarse, size, interpolation=cv2.INTER_CUBIC)
        delta *= fine[..., None]
        delta += low * (broad - fine)[..., None]
        child.image = _image(delta + ref)

    # Feed only the filtered difference back through the display pyramid.
    # Stop above level zero so separate visits share an identical wide view.
    left, top = floor(x), floor(y)
    right, bottom = ceil(x + w), ceil(y + h)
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


def integrated_branch(images, anchor, handoff_zoom, *, shared_depth=0, branch_depths=(), mode="RGB"):
    """Prepare registered display copies plus their continuous log-zoom opacity."""
    images = tuple(images)
    if not 2 <= len(images) <= 41:
        raise ValueError("Provide a root and 1–40 successive 2× crops")
    if not all(isinstance(im, Image.Image) and im.mode == mode and im.size == images[0].size
               and min(im.size) > 0 for im in images):
        raise ValueError("Integrated zoom requires equally sized RGB images")
    if type(shared_depth) is not int or not 0 <= shared_depth < len(images) - 1:
        raise ValueError("shared_depth must name a parent with at least one child")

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
    # A supplied prefix remains byte-exact. The camera renderer also knows
    # about future model keys. Integrate each such section independently,
    # even before reaching the key, so playback and random seeks agree.
    last = len(tiles) - 1
    starts = [shared_depth, *sorted({d for d in branch_depths if shared_depth < d < last})]
    ends = [*starts[1:], last]
    gates = {}
    for start, end in zip(starts, ends, strict=True):
        _integrate(tiles[start:end + 1], anchor)
        for index in range(start + 1, end + 1):
            gates[tiles[index].zoom] = (2 ** start, 2 ** end)
    if shared_depth:
        for tile in tiles[1:shared_depth + 1]:
            gates[tile.zoom] = (1, 2 ** shared_depth)

    def opacity(zoom, level):
        if level == 1:
            return 1.
        root, final = gates[level]
        turn = handoff_zoom if root == 1 else root
        gate = _fade(log2(zoom / turn) / min(.86, log2(final / turn)))
        stops = log2(zoom / level)
        # No level follows the last tile. Reach full weight at the peak,
        # with zero slope, then retrace the same curve on the way out.
        if level == final:
            return gate * _fade((stops + 1.45) / 1.45)
        return gate * _fade((stops + .93) / 1.63)

    return tiles, opacity


def locked_atlas(layers, anchor, branch_depths):
    """Prepare an opaque display stack once per distinct set of source pixels."""
    if any(layer.getchannel("A").getextrema() != (255, 255) for layer in layers):
        return None, "transparent layers"
    try:
        import cv2  # noqa: F401
    except ImportError:
        return None, "install the raster_detail or motion_flow extra for OpenCV"
    # RegisteredTile already owns an RGB copy, so avoid a second full stack
    # of temporary images when the camera supplies opaque RGBA.
    tiles, opacity = integrated_branch(layers, anchor, 1.25, branch_depths=branch_depths, mode="RGBA")
    return AtlasCompositor(tiles, opacity=opacity, continuous_sampling=True), None


def draw_locked(atlas, anchor, zoom, size):
    """Sample the same fractional world pose as a fixed-anchor viewport."""
    center = tuple(c + (.5 - c) / zoom for c in anchor)
    view = viewport(center, zoom)
    pixels = atlas.draw(view, size, zoom, lambda: Image.new("RGB", size))
    weights = dict(enumerate(atlas.depth_opacities(zoom).values()))
    return _image(pixels).convert("RGBA"), weights

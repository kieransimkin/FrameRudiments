"""Seek-safe frame-timed reveals of newly available raster depth."""
from collections import defaultdict, deque
from math import ceil, floor, log2

from PIL import Image

MAX_LOD_BLEND_FRAMES = 120


DEFAULT_DEPTH_STEP = 2
MIN_DEPTH_STEP = 1.25
MAX_DEPTH_STEP = 4


def depth_for_zoom(zoom, native_zoom, depth_step=DEFAULT_DEPTH_STEP):
    if zoom <= native_zoom:
        return 0
    ratio = zoom / native_zoom
    # Use the real boundaries, not a log rounded across an exact power.
    level = max(1, ceil(log2(ratio) / log2(depth_step)))
    if level > 1 and ratio <= depth_step ** (level - 1):
        return level - 1
    return level + 1 if ratio > depth_step ** level else level


def depth_fade_weight(ratio, level, depth_step, width):
    progress = log2(ratio / depth_step ** (level - 1)) / log2(depth_step)
    t = min(1., max(0., progress / width))
    return t * t * (3. - 2. * t)


def frame_depth_weights(zoom, native_zoom, frames, previous_zooms, *,
                        depth_step=DEFAULT_DEPTH_STEP, zoom_blend=None):
    """Apply a causal smoothstep window to requested depths, newest sample first.

    A step request reaches full weight on its Nth encoded frame. Reverse
    motion clamps older requests at the current finest useful depth so the
    renderer never fetches excessive detail for a zoomed-out view.

    In hybrid mode, interpolate the historical requests between depths and
    limit the finest layer by the current view's distance from its boundary.
    Its contribution then goes to zero even on a fast reversal.
    """
    if len(previous_zooms) != frames - 1:
        raise ValueError("RasterMoves frame fade requires exactly one zoom per previous frame")
    current = depth_for_zoom(zoom, native_zoom, depth_step)
    weights = defaultdict(float)
    last = 0.
    for i, z in enumerate((zoom, *previous_zooms), 1):
        t = i / frames
        area = t * t * (3 - 2 * t)
        depth = depth_for_zoom(z, native_zoom, depth_step)
        amount = area - last
        if zoom_blend is not None and 0 < depth <= current:
            fade = depth_fade_weight(z / native_zoom, depth, depth_step, zoom_blend)
            weights[depth - 1] += amount * (1. - fade)
            amount *= fade
        weights[min(current, depth)] += amount
        last = area
    if zoom_blend is not None and current > 0:
        limit = depth_fade_weight(zoom / native_zoom, current, depth_step, zoom_blend)
        excess = max(0., weights[current] - limit)
        weights[current] -= excess
        weights[current - 1] += excess
    return dict(sorted((depth, weight) for depth, weight in weights.items() if weight > 0))


class VisibleDepthHistory:
    """Resolve first-entry feedback without rendering historical frames.

    Depth layers are world-space assets. A seek or a return to a previously
    explored depth does not create a new field. Every first entry records the
    visible blend from the preceding encoded frame, even during a fade.
    """

    def __init__(self, native_zoom, frames, *, depth_step=DEFAULT_DEPTH_STEP):
        self.depth_step = depth_step
        self.native_zoom = native_zoom
        self.frames = frames
        self.samples = deque([0.0] * frames, maxlen=frames)
        self.last_frame = -1
        self.feedback = {}
        self.highest = 0

    def advance(self, frame, zoom_at):
        for index in range(self.last_frame + 1, frame + 1):
            zoom = zoom_at(index)
            level = depth_for_zoom(zoom, self.native_zoom, self.depth_step)
            if level > self.highest:
                recent = tuple(reversed(self.samples))
                weights = frame_depth_weights(recent[0], self.native_zoom, self.frames, recent[1:],
                                              depth_step=self.depth_step)
                for depth in range(self.highest + 1, level + 1):
                    self.feedback[depth] = weights
                self.highest = level
            self.samples.append(zoom)
            self.last_frame = index
        return self.feedback


def blend_depth_views(weights, source_at, *, premultiplied=False):
    """Combine views sampling the same current camera pose in premultiplied alpha."""
    if len(weights) == 1:
        surface = source_at(next(iter(weights)))
        return surface.convert("RGBA") if premultiplied else surface
    import numpy as np

    result = None
    for level, weight in weights.items():
        surface = source_at(level)
        if not premultiplied:
            surface = surface.convert("RGBa")
        pixels = np.asarray(surface, dtype=np.float32)
        if result is None:
            result = pixels * weight
        else:
            result += pixels * weight
    return Image.fromarray(np.uint8(np.rint(np.clip(result, 0, 255))), "RGBa").convert("RGBA")


class RegionalDepthHistory:
    """Each local patch has its own fade from the time it enters the view."""

    def __init__(self, native_zoom, frames, view_extent, region_pixels, *, depth_step=DEFAULT_DEPTH_STEP):
        self.depth_step = depth_step
        self.native = native_zoom
        self.frames = frames
        self.threshold = .42 * view_extent * native_zoom / region_pixels
        self.activation = {}
        self.feedback = {}
        self.last_frame = -1

    def opacity_at(self, frame, maximum=None):
        active = {}
        for level, start in self.activation.items():
            if frame < start or (maximum is not None and level > maximum):
                continue
            t = min(1, (frame - start + 1) / self.frames)
            active[level] = t * t * (3 - 2 * t)
        return active

    def depth_for(self, zoom):
        if zoom <= self.native:
            return 0
        return max(0, floor(log2(zoom / self.threshold) / log2(self.depth_step) + 1e-12))

    def advance(self, frame, zoom_at, current_zoom):
        for index in range(self.last_frame + 1, frame + 1):
            zoom = zoom_at(index)
            depth = self.depth_for(zoom)
            if depth > len(self.activation):
                parent = self.opacity_at(index - 1)
                for level in range(len(self.activation) + 1, depth + 1):
                    self.activation[level] = index
                    self.feedback[level] = parent
            self.last_frame = index
        return self.feedback, self.opacity_at(frame, self.depth_for(current_zoom))

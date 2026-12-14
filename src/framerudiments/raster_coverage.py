"""Stateless nested raster compositing using clipped area as layer opacity."""

import math

import numpy as np
from PIL import Image


def projected_rect(size, anchor, ratio):
    """Pixel-edge rectangle of a registered level; anchor is in [0, 1]."""
    w, h = size
    return anchor[0] * w * (1 - ratio), anchor[1] * h * (1 - ratio), w * ratio, h * ratio


def coverage_opacity(rect, size):
    x, y, w, h = rect
    W, H = size
    a = max(0., min(W, x + w) - max(0., x))
    b = max(0., min(H, y + h) - max(0., y))
    return min(1., (a * b) / (W * H))


def pixel_coverage(start, end, origin, extent):
    lines = np.arange(start, end + 1, dtype=np.float64)
    return np.clip(np.diff(np.clip(lines - origin, 0., extent)), 0., 1.).astype(np.float32)


class RasterCoverage:
    """A fixed-parent stack. Pixel-edge antialiasing is separate from layer opacity.

    The root image is the full-frame base. Deeper levels only replace colour
    inside their registered rectangle. Images with alpha use premultiplied
    samples and keep real alpha; an opaque stack takes a byte-exact RGB path.
    """

    def __init__(self, images, birth_zooms, size, anchor, *, texture_cache=None):
        self.images = tuple(images)
        self.births = tuple(birth_zooms)
        self.size, self.anchor = size, anchor
        if (len(images) != len(self.births) or not self.births or self.births[0] != 1
                or any(not math.isfinite(z) for z in self.births)
                or any(b <= a for a, b in zip(self.births, self.births[1:]))
                or len(anchor) != 2 or any(not 0 <= a <= 1 for a in anchor)):
            raise ValueError("coverage requires strictly nested levels and an in-image anchor")
        self.mode = ("RGBa" if any("A" in im.getbands() and im.getchannel("A").getextrema()[0] < 255
                                  for im in images) else "RGB")
        self.cache = {} if texture_cache is None else texture_cache

    def _padded(self, i, width):
        image = self.images[i]
        key = i, width, self.mode
        if key not in self.cache:
            # Zoom levels keep their native aspect ratio, including non-square projects.
            height = max(1, round(width * image.height / image.width)) if width > 1 else 1
            image = image.convert(self.mode)
            if image.size != (width, height):
                image = image.resize((width, height), Image.Resampling.BOX)
            a = np.pad(np.asarray(image), ((8, 8), (8, 8), (0, 0)), mode="edge")
            self.cache[key] = Image.frombytes(self.mode, (a.shape[1], a.shape[0]), a.tobytes())
        return self.cache[key]

    def _read(self, i, rect, roi):
        x, y, w, h = rect
        a, b, c, d = roi
        iw = self.images[i].width
        sizes = []
        n = iw
        while n > 1:
            sizes.append(n)
            n //= 2
        sizes.append(1)
        mw = iw if w >= iw / 8 else min((n for n in sizes if n >= w), default=iw)
        if min(w, h) < 1:
            return np.float32(self._padded(i, 1).getpixel((8, 8)))[None, None, :]
        mip = self._padded(i, mw)
        q, r = mw / w, (mip.height - 16) / h
        box = ((a-x)*q+8, (b-y)*r+8, (c-x)*q+8, (d-y)*r+8)
        pixels = np.asarray(mip.resize((c-a, d-b), Image.Resampling.LANCZOS, box=box), dtype=np.float32)
        extent = min(w, h)
        if extent < 2:
            mean = np.float32(self._padded(i, 1).getpixel((8, 8)))
            t = extent - 1
            pixels = mean + (pixels - mean) * (t*t*(3-2*t))
        return pixels

    def render(self, zoom, *, footprints=None, origin=None):
        if not math.isfinite(zoom) or zoom < 1:
            raise ValueError("coverage zoom must be finite and at least one")
        W, H = self.size
        if footprints is None:
            rects = [projected_rect(self.size, self.anchor, zoom/z) for z in self.births]
        else:
            ox, oy = origin
            rects = [((r.x-ox)*W*zoom, (r.y-oy)*H*zoom, r.side*W*zoom, r.side*H*zoom)
                     for r in footprints]
            # Snap only floating-point roundoff at an exact full-frame fit.
            rects = [(0. if abs(x)<1e-9 else x, 0. if abs(y)<1e-9 else y, w, h) for x,y,w,h in rects]
        strengths = [1.] + [coverage_opacity(rect, self.size) for rect in rects[1:]]
        base = max(i for i, a in enumerate(strengths) if a == 1.)
        out = self._read(base, rects[base], (0, 0, W, H)).copy()
        for i in range(base+1, len(rects)):
            x, y, w, h = rects[i]
            a, b = max(0, math.floor(x)), max(0, math.floor(y))
            c, d = min(W, math.ceil(x+w)), min(H, math.ceil(y+h))
            if c <= a or d <= b or strengths[i] == 0:
                continue
            roi = a, b, c, d
            wx, wy = pixel_coverage(a, c, x, w), pixel_coverage(b, d, y, h)
            geo = (wy[:, None] * wx[None, :])[..., None]
            # At every point inside a child rectangle all ancestor rectangles
            # cover it. Difference terms avoid multiplying overlapping subpixel
            # footprints a second time after they have already been integrated.
            behind = self._read(base, rects[base], roi)
            for k in range(base+1, i):
                ancestor = self._read(k, rects[k], roi)
                behind = behind + np.float32(strengths[k]) * (ancestor-behind)
            child = self._read(i, rects[i], roi)
            out[b:d, a:c] += ((geo * np.float32(strengths[i])) * (child-behind))
        pixels = np.clip(np.rint(out), 0, 255).astype(np.uint8)
        im = Image.frombytes(self.mode, self.size, pixels.tobytes()).convert("RGBA")
        return im, dict(enumerate(strengths))

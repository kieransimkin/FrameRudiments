"""Plan registered crops and overlapping tiles from the nearest common ancestor."""

from bisect import bisect_right
from dataclasses import dataclass
from math import ceil, isclose, prod

import numpy as np
from PIL import Image

from .io import fields, integer, number
from .raster_locked_zoom import layer_for_zoom

PAN_KEYS = {"lod_depth_targets", "lod_target_zoom", "lod_pan_window"}


@dataclass(frozen=True)
class Footprint:
    """Square in normalized source coordinates (rectangular in source pixels)."""

    x: float
    y: float
    side: float

    def contains(self, other):
        eps = self.side * 1e-10
        return (self.x-eps <= other.x and self.y-eps <= other.y
                and other.x+other.side <= self.x+self.side+eps
                and other.y+other.side <= self.y+self.side+eps)


def validate_pan_options(cfg):
    targets = cfg.get("lod_depth_targets", {})
    if not isinstance(targets, dict):
        raise ValueError("RasterMoves lod_depth_targets must map depth strings to [x, y]")
    for key, pair in targets.items():
        if (not isinstance(key, str) or not key.isascii() or not key.isdecimal()
                or key[0] == "0" or key == "1" or len(key) > 4):
            raise ValueError("RasterMoves depth targets start at depth 2; depth 1 is always full frame")
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("RasterMoves depth target must be [x, y] within its parent")
        for v in pair:
            number(v, "RasterMoves depth target", minimum=0, maximum=1)
    if "lod_target_zoom" in cfg:
        number(cfg["lod_target_zoom"], "RasterMoves lod_target_zoom", minimum=1)
    if "lod_pan_window" in cfg:
        fields(cfg["lod_pan_window"], {"bounds", "overlap", "max_tiles"}, "RasterMoves pan window")
        bounds = cfg["lod_pan_window"].get("bounds")
        if not isinstance(bounds, (list, tuple)) or len(bounds) != 4:
            raise ValueError("RasterMoves lod_pan_window.bounds must be [left, top, right, bottom]")
        x0, y0, x1, y1 = [number(v, "RasterMoves pan bounds") for v in bounds]
        if not (x0 <= 0 <= x1 and y0 <= 0 <= y1):
            raise ValueError("RasterMoves pan bounds must include the original target (0, 0)")
        number(cfg["lod_pan_window"].get("overlap", .25), "RasterMoves pan overlap", minimum=.05, maximum=.75)
        if "max_tiles" in cfg["lod_pan_window"]:
            integer(cfg["lod_pan_window"]["max_tiles"], "RasterMoves pan tile budget", minimum=1)
        if "lod_target_zoom" not in cfg:
            raise ValueError("RasterMoves pan window needs lod_target_zoom")


def main_footprints(zooms, anchor, targets):
    main = [Footprint(0., 0., 1.)]
    for i, z in enumerate(zooms[1:], 1):
        p = main[-1]
        side = 1/z
        x, y = targets.get(str(i+1), anchor)
        main.append(Footprint(p.x+(p.side-side)*x, p.y+(p.side-side)*y, side))
    return tuple(main)


def planned_depth(target_zoom, first, step):
    level = layer_for_zoom(target_zoom, first, step)
    birth = 1 if level == 0 else first * step**(level-1)
    next_birth = first if level == 0 else birth * step
    if isclose(target_zoom, next_birth, rel_tol=1e-12):
        return level+1
    if not isclose(target_zoom, birth, rel_tol=1e-12):
        raise ValueError("RasterMoves lod_target_zoom must match a depth level")
    return level


def view_origin(zooms, main, zoom):
    i = bisect_right(zooms, zoom)-1
    if i >= len(main)-1:
        i = len(main)-1
        return main[i].x+(main[i].side-1/zoom)*.5, main[i].y+(main[i].side-1/zoom)*.5
    a, b = main[i], main[i+1]
    mix = (a.side-1/zoom)/(a.side-b.side)
    return a.x+(b.x-a.x)*mix, a.y+(b.y-a.y)*mix


def _contains_window(r, origin, bounds):
    x0, y0, x1, y1 = bounds
    e = r.side*1e-10
    return (r.x-e <= origin.x+origin.side*x0 and r.y-e <= origin.y+origin.side*y0
            and r.x+r.side+e >= origin.x+origin.side*(1+x1)
            and r.y+r.side+e >= origin.y+origin.side*(1+y1))


def _axes(low, high, stride):
    def side(end):
        count = ceil(abs(end)/stride)
        return [end*i/count for i in range(1, count+1)]
    return [0., *side(low), *side(high)]


@dataclass(frozen=True)
class PanPlan:
    ancestor: int
    # Each path includes the common ancestor and one real crop per step.
    paths: tuple
    offsets: tuple


def plan_pan(main, bounds, overlap=.25, *, max_tiles=None):
    root = main[-1]
    if not _contains_window(main[0], root, bounds):
        raise ValueError("RasterMoves pan window plus its viewport extends beyond the source")
    if not any(bounds):
        return PanPlan(len(main)-1, (), ((0., 0.),))
    ancestor = next(i for i in range(len(main)-2, -1, -1) if _contains_window(main[i], root, bounds))
    x0, y0, x1, y1 = bounds
    stride = 1-overlap
    counts = tuple(1+ceil(-a/stride)+ceil(b/stride) for a, b in ((x0,x1), (y0,y1)))
    required = prod(counts)
    if max_tiles is not None and required > max_tiles:
        raise ValueError(f"RasterMoves pan window needs {required} target tiles, exceeding max_tiles={max_tiles}")
    offsets = [(x, y) for y in _axes(y0, y1, stride) for x in _axes(x0, x1, stride) if x or y]
    offsets.sort(key=lambda p: (-abs(p[0])-abs(p[1]), p[1], p[0]))
    known = {i: [main[i]] for i in range(ancestor+1, len(main)-1)}
    paths = []
    for x, y in offsets:
        p = main[ancestor]
        goal = Footprint(root.x+x*root.side, root.y+y*root.side, root.side)
        path = [p]
        for i in range(ancestor+1, len(main)):
            nominal = main[i]
            if i == len(main)-1:
                child = goal
            else:
                # Prefer already-generated children of this parent that can
                # contain the goal. Otherwise make the smallest shift needed.
                child = next((r for r in known[i] if p.contains(r) and r.contains(goal)), None)
                if child is None:
                    def axis(start, target, normal):
                        lo = max(start, target+goal.side-nominal.side)
                        hi = min(start+p.side-nominal.side, target)
                        return max(lo, min(hi, normal))
                    child = Footprint(axis(p.x, goal.x, nominal.x),
                                      axis(p.y, goal.y, nominal.y), nominal.side)
                    known[i].append(child)
            path.append(child)
            p = child
        paths.append(tuple(path))
    return PanPlan(ancestor, tuple(paths), ((0., 0.), *offsets))


def crop_box(child, parent):
    """Pillow box in parent fractions, with no outside samples."""
    if not parent.contains(child):
        raise ValueError("RasterMoves depth crop exceeds its parent")
    return (max(0., (child.x-parent.x)/parent.side), max(0., (child.y-parent.y)/parent.side),
            min(1., (child.x+child.side-parent.x)/parent.side),
            min(1., (child.y+child.side-parent.y)/parent.side))


class PanCanvas:
    """Sample weighted overlaps in target space without allocating a giant atlas."""

    def __init__(self, tiles, offsets, overlap):
        self.offsets = offsets
        self.feather = overlap
        self.mode = "RGBa" if any(im.getchannel("A").getextrema()[0]<255 for im in tiles) else "RGB"
        self.tiles = tuple(im.convert(self.mode) for im in tiles)
        self._textures = {}

    def _pad(self, image, viewport):
        # Half a destination pixel at the edge must fit in the padded mip.
        # Use a box prefilter only for heavily downsampled outputs.
        w, h = viewport
        if image.width > 8*w or image.height > 8*h:
            image = image.resize((min(image.width,8*w),min(image.height,8*h)),Image.Resampling.BOX)
        pixels = np.pad(np.asarray(image), ((8,8),(8,8),(0,0)), mode="edge")
        return Image.frombytes(self.mode,(pixels.shape[1],pixels.shape[0]),pixels.tobytes())

    def render(self, size, offset):
        w, h = size
        px, py = offset
        acc = np.zeros((h,w,len(self.mode)), dtype=np.float32)
        total = np.zeros((h,w), dtype=np.float32)
        if size not in self._textures:
            if len(self._textures) >= 2:
                self._textures.clear()
            self._textures[size] = tuple(self._pad(im,size) for im in self.tiles)
        for (x, y), tile in zip(self.offsets, self._textures[size], strict=True):
            ox, oy = (x-px)*w, (y-py)*h
            # Include samples whose centres lie inside this registered tile.
            a, b = max(0, ceil(ox-.5)), max(0, ceil(oy-.5))
            c, d = min(w, ceil(ox+w-.5)), min(h, ceil(oy+h-.5))
            if c <= a or d <= b:
                continue
            u, v = (np.arange(a,c)+.5-ox)/w, (np.arange(b,d)+.5-oy)/h
            fx, fy = (tile.width-16)/w, (tile.height-16)/h
            def fade(axis):
                t = np.clip(np.minimum(axis, 1-axis)/self.feather, 0., 1.)
                return (t*t*(3-2*t)).astype(np.float32)
            weight = np.maximum(fade(v)[:,None]*fade(u)[None,:], 1e-12)
            # Pixel-centre inclusion can need half a sample of extension at an edge.
            # Clamp filter taps to the tile edge rather than sampling black.
            # The padding does not enlarge the registered footprint.
            box = (max(0., (a-ox)*fx+8), max(0., (b-oy)*fy+8),
                   min(tile.width, (c-ox)*fx+8), min(tile.height, (d-oy)*fy+8))
            pixels = tile.resize((c-a,d-b), Image.Resampling.LANCZOS, box=box)
            acc[b:d,a:c] += weight[...,None]*np.asarray(pixels)
            total[b:d,a:c] += weight
        if np.any(total == 0):
            raise ValueError("RasterMoves pan canvas contains an uncovered sample")
        rgba = np.clip(np.rint(acc/total[...,None]),0,255).astype(np.uint8)
        return Image.frombytes(self.mode,size,rgba.tobytes()).convert("RGBA")

"""World-registered depth atlases with clipping-independent zoom opacity."""

from collections import defaultdict
from dataclasses import dataclass
from math import ceil, floor, isclose, isfinite

import numpy as np
from PIL import Image

from .raster_coverage import pixel_coverage


def projected_tile_opacity(camera_zoom, tile_zoom):
    """Weight of an unclipped normal tile, not its visible/intersected area."""
    if not all(isfinite(v) and v > 0 for v in (camera_zoom, tile_zoom)):
        raise ValueError("Camera and normal tile zoom must be finite and positive.")
    ratio = min(1.0, camera_zoom / tile_zoom)
    return ratio * ratio


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    def union(self, other):
        return Rect(
            min(self.x0, other.x0), min(self.y0, other.y0), max(self.x1, other.x1), max(self.y1, other.y1)
        )

    def contains(self, other, tolerance=1e-10):
        return (
            self.x0 <= other.x0 + tolerance
            and self.y0 <= other.y0 + tolerance
            and self.x1 >= other.x1 - tolerance
            and self.y1 >= other.y1 - tolerance
        )

    def expanded(self, pad):
        return Rect(
            max(0.0, self.x0 - pad), max(0.0, self.y0 - pad), min(1.0, self.x1 + pad), min(1.0, self.y1 + pad)
        )

    def xywh(self):
        return self.x0, self.y0, self.width, self.height


def viewport(center, zoom, *, clip=False):
    edge = 0.5 / zoom
    x, y = center
    return (
        Rect(max(0.0, x - edge), max(0.0, y - edge), min(1.0, x + edge), min(1.0, y + edge))
        if clip
        else Rect(x - edge, y - edge, x + edge, y + edge)
    )


def plan_atlases(poses, depths=(2, 4, 8, 16, 32), *, region_limit=3.15, padding=0.15):
    """Cover every sampled view at the needed level (and all coarser levels).

    At level d the next finer needed band starts above d/2. A hold exactly
    on a boundary doesn't require allocation for the next band. Separated
    visits stay separate. Consecutive rectangles also split at region_limit
    normal-tile widths to avoid filling the bounding box of an entire pan.
    """
    if not 2.0 <= region_limit or padding < 0:
        raise ValueError("Atlas regions must fit two tiles and use nonnegative padding.")
    poses = tuple(poses)
    plan = {}
    for depth in depths:
        result = []
        current = None
        for center, zoom in poses:
            if zoom <= depth / 2:
                if current:
                    result.append(current)
                    current = None
                continue
            view = viewport(center, zoom, clip=True)
            if view.width <= 0 or view.height <= 0:
                continue
            if current:
                joined = current.union(view)
                if max(joined.width, joined.height) * depth > region_limit:
                    result.append(current)
                    current = view
                else:
                    current = joined
            else:
                current = view
        if current:
            result.append(current)
        plan[depth] = tuple(r.expanded(padding / depth) for r in result)
    return plan


def _smoothstep(value):
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


@dataclass
class RegisteredTile:
    """A registered texture; an atlas may contain many normal tile widths."""

    bounds: Rect
    zoom: int
    image: Image.Image
    core: bool = False
    join_feather: float = 0.0

    def __post_init__(self):
        self.image = self.image.convert("RGB")
        if self.bounds.width <= 0 or self.bounds.height <= 0 or self.zoom <= 0:
            raise ValueError("A registered tile needs a nonempty region and a positive zoom.")
        if not 0 <= self.join_feather <= 0.5 or (self.core and self.join_feather):
            raise ValueError("Join feather must lie within one half of a non-core tile.")
        self._mips = {}

    def projected(self, view, width, height):
        sx, sy = width / view.width, height / view.height
        x, y, w, h = (
            (self.bounds.x0 - view.x0) * sx,
            (self.bounds.y0 - view.y0) * sy,
            self.bounds.width * sx,
            self.bounds.height * sy,
        )
        return (0.0 if abs(x) < 1e-9 else x, 0.0 if abs(y) < 1e-9 else y, w, h)

    def sample(self, rect, roi):
        x, y, w, h = rect
        a, b, c, d = roi
        if abs(x - a) < 1e-9 and abs(y - b) < 1e-9 and abs(w - (c - a)) < 1e-9 and abs(h - (d - b)) < 1e-9:
            return np.asarray(self.image.resize((c - a, d - b), Image.Resampling.LANCZOS))
        native_w, native_h = self.image.size
        scale = 1
        while native_w // (scale * 2) >= max(w, 1) and native_h // (scale * 2) >= max(h, 1):
            scale *= 2
        iw, ih = max(1, native_w // scale), max(1, native_h // scale)
        if min(w, h) < 1:
            return np.float32(self.image.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)))[None, None, :]
        if scale not in self._mips:
            img = self.image if scale == 1 else self.image.resize((iw, ih), Image.Resampling.BOX)
            self._mips[scale] = Image.fromarray(
                np.pad(np.asarray(img), ((4, 4), (4, 4), (0, 0)), mode="edge")
            )
        q, r = iw / w, ih / h
        box = ((a - x) * q + 4, (b - y) * r + 4, (c - x) * q + 4, (d - y) * r + 4)
        return np.asarray(self._mips[scale].resize((c - a, d - b), Image.Resampling.LANCZOS, box=box))


    def sample_continuous(self, rect, roi):
        """One world-to-source filter, with no discrete mip switch on pullback."""
        x, y, w, h = rect
        a, b, c, d = roi
        if min(w, h) < 1:
            return self.sample(rect, roi)
        iw, ih = self.image.size
        sx, sy = iw / w, ih / h
        box = ((a - x) * sx, (b - y) * sy, (c - x) * sx, (d - y) * sy)
        if 0 <= box[0] < box[2] <= iw and 0 <= box[1] < box[3] <= ih:
            return np.asarray(self.image.resize((c - a, d - b), Image.Resampling.LANCZOS, box=box))
        # The geometric mask can include a fractional edge pixel. Crop only
        # the needed filter support before padding, never the whole atlas.
        left, top = floor(box[0] - 3 * max(1, sx)), floor(box[1] - 3 * max(1, sy))
        right, bottom = ceil(box[2] + 3 * max(1, sx)), ceil(box[3] + 3 * max(1, sy))
        u, v, r, t = max(0, left), max(0, top), min(iw, right), min(ih, bottom)
        patch = np.asarray(self.image.crop((u, v, r, t)))
        patch = np.pad(patch, ((v - top, bottom - t), (u - left, right - r), (0, 0)), mode="edge")
        local = (box[0] - left, box[1] - top, box[2] - left, box[3] - top)
        return np.asarray(Image.fromarray(patch).resize((c - a, d - b), Image.Resampling.LANCZOS, box=local))


def swept_pan_tile_opacity(camera_zoom, tile_zoom):
    """Keep swept detail opaque down to half its nominal zoom, independent of clipping.

    Below a quarter of the nominal zoom (and on broad levels below 8x), use
    the ordinary projected-tile area. Ease between those regimes.
    """
    base = projected_tile_opacity(camera_zoom, tile_zoom)
    if tile_zoom < 8 or base == 1.0:
        return base
    ramp = min(1.0, max(0.0, 4.0 * (camera_zoom / tile_zoom) - 1.0))
    return base + (1.0 - base) * ramp * ramp * (3.0 - 2.0 * ramp)


def _smootherstep(value):
    q = np.clip(value, 0.0, 1.0)
    return q**3 * (10 + q * (-15 + 6 * q))


def _fixed_zoom_opacity(camera_zoom, tile_zoom):
    opacity = projected_tile_opacity(camera_zoom, tile_zoom)
    # Preserve the full cover at the 1x start/return, then introduce detail.
    return opacity if tile_zoom == 1 else opacity * float(_smoothstep((camera_zoom - 1) / .25))


class AtlasCompositor:
    def __init__(self, tiles, *, opacity=projected_tile_opacity, soft_core_edges=False,
                 continuous_sampling=False, singleton_depth_edges=False):
        self._opacity = opacity
        self._soft_core_edges = soft_core_edges
        self._singleton_depth_edges = singleton_depth_edges
        self._sample = RegisteredTile.sample_continuous if continuous_sampling else RegisteredTile.sample
        self.levels = defaultdict(list)
        for tile in sorted(tiles, key=lambda t: (bool(t.join_feather), t.core)):
            self.levels[tile.zoom].append(tile)

    @classmethod
    def integrated_zoom(cls, images, anchor, *, handoff_zoom=1.25, shared_depth=0):
        """Build one display atlas for a fixed-anchor 2× zoom branch.

        Supply RGB source images from the 1× root through the deepest
        crop, all at the same resolution. The normalized (x, y) anchor is the
        point fixed at every doubling. Below or at handoff_zoom only the root
        contributes. Reuse that root and camera pose to change branches.
        Set shared_depth to keep a supplied prefix through 2**shared_depth
        unchanged and hold its descendants invisible through that zoom.
        """
        from .raster_integrated_zoom import integrated_branch

        tiles, opacity = integrated_branch(images, anchor, handoff_zoom, shared_depth=shared_depth)
        return cls(tiles, opacity=opacity, continuous_sampling=True)

    @classmethod
    def overscan_zoom(cls, plan, images):
        """Default strict full-view compositor for a new registered overscan branch.

        The legacy integrated/fixed/tiled modes remain unchanged. This
        returns an OverscanCompositor with actual geometry proof and exposure
        methods, not the spatially clipped AtlasCompositor draw path.
        """
        from .raster_overscan_zoom import OverscanCompositor

        return OverscanCompositor(plan, images)

    @classmethod
    def fast_zoom(cls, plan, images, *, compositor="integrated", handoff_zoom=1.25, anchor=None,
                  display_workspace=None, max_display_bytes=None, max_display_pixels=64_000_000, declared_final_zoom=None):
        """Fast default: historic integrated display on actual full-field overscan.

        Use compositor="strict" for the former adjacent-only blend. Large
        native stacks supply actual source paths and explicit derivative disk
        workspace/budget; no silent swap to a different artistic renderer.
        """
        if compositor == "strict":
            return cls.overscan_zoom(plan, images)
        if compositor != "integrated":
            raise ValueError("Unknown fast zoom compositor")
        from .integrated_full_field import IntegratedFullFieldCompositor, prepare_integrated_display_workspace
        if display_workspace is not None:
            return prepare_integrated_display_workspace(plan, images, display_workspace, anchor=anchor,
                handoff_zoom=handoff_zoom, max_display_bytes=max_display_bytes, declared_final_zoom=declared_final_zoom)
        return IntegratedFullFieldCompositor(plan, images, anchor=anchor, handoff_zoom=handoff_zoom,
            max_display_pixels=max_display_pixels, declared_final_zoom=declared_final_zoom)

    @classmethod
    def fixed_zoom(cls, tiles):
        """Use the smooth standalone-layer policy for the final camera render.

        Do not use this for generation inputs: child crops must use the full
        unblended parent texture. Shared pan atlases use their existing policy.
        """
        return cls(tiles, opacity=_fixed_zoom_opacity, continuous_sampling=True,
                   singleton_depth_edges=True)

    def _singleton_feather(self, tiles, view):
        """Return a world-space feather only when a normal tile edge is visible."""
        if not self._singleton_depth_edges or len(tiles) != 1:
            return None
        tile = tiles[0]
        b, depth = tile.bounds, tile.zoom
        if (depth <= 1 or tile.join_feather
                or not isclose(b.width * depth, 1.0, abs_tol=1e-8)
                or not isclose(b.height * depth, 1.0, abs_tol=1e-8)):
            return None
        if b.x0 >= view.x1 or b.x1 <= view.x0 or b.y0 >= view.y1 or b.y1 <= view.y0:
            return None
        # Keep the mask fixed in tile space. Shrinking it as the tile fills
        # the view makes stationary features brighten at every depth.
        fraction = .235
        fx, fy = b.width * fraction, b.height * fraction
        if Rect(b.x0 + fx, b.y0 + fy, b.x1 - fx, b.y1 - fy).contains(view, tolerance=0):
            return None
        return fx, fy

    def depth_opacities(self, zoom):
        """Return the display weight at each registered tile zoom."""
        return {depth: self._opacity(zoom, depth) for depth in self.levels}

    def draw(self, view, size, camera_zoom, background, *, join_strength=1.0, detail_zoom=None):
        """Blend each depth once. Clip spatially without changing its depth weight."""
        if not 0 <= join_strength <= 1:
            raise ValueError("Join strength must be between zero and one.")
        width, height = size
        projections = {}
        singleton_feathers = {}
        lod = camera_zoom if detail_zoom is None else detail_zoom
        opacities = self.depth_opacities(lod)
        baseline = None
        base_depth = opaque_depth = 0
        for depth, tiles in sorted(self.levels.items()):
            if not opacities[depth]:
                continue
            tiles = [tile for tile in tiles if join_strength or not tile.join_feather]
            join_visible = any(
                tile.join_feather and tile.bounds.x0 < view.x1 and tile.bounds.x1 > view.x0
                and tile.bounds.y0 < view.y1 and tile.bounds.y1 > view.y0
                for tile in tiles
            )
            feather = self._singleton_feather(tiles, view)
            if feather is not None:
                singleton_feathers[depth] = feather
            if opacities[depth] == 1 and feather is None:
                for tile in tiles:
                    if (not tile.join_feather and tile.bounds.contains(view)
                            and not (self._soft_core_edges and tile.core and depth > 1)):
                        opaque_depth = depth
                        # A fully fitting original tile remains exact. If an
                        # atlas is the only full coverage, retain its same-depth
                        # overlaps above a blank base, skipping hidden ancestors.
                        if not join_visible and (tile.core or len(tiles) == 1):
                            base_depth, baseline = depth, tile
            projections[depth] = [(tile, tile.projected(view, width, height)) for tile in tiles]
        if opaque_depth > base_depth:
            out = np.zeros((height, width, 3), np.float32)
            start = opaque_depth
        elif baseline is not None:
            rect = baseline.projected(view, width, height)
            out = self._sample(baseline, rect, (0, 0, width, height)).astype(np.float32)
            start = base_depth + 1
        else:
            out = np.asarray(background(), dtype=np.float32).copy()
            start = 1
        for depth, items in sorted(projections.items()):
            if depth < start:
                continue
            opacity = np.float32(opacities[depth])
            visible = []
            for tile, rect in items:
                x, y, w, h = rect
                a, b, c, d = (
                    max(0, floor(x)),
                    max(0, floor(y)),
                    min(width, ceil(x + w)),
                    min(height, ceil(y + h)),
                )
                if a < c and b < d:
                    visible.append((tile, rect, (a, b, c, d)))
            if not visible:
                continue
            left = min(r[0] for _, _, r in visible)
            top = min(r[1] for _, _, r in visible)
            right = max(r[2] for _, _, r in visible)
            bottom = max(r[3] for _, _, r in visible)
            cov = np.zeros((bottom - top, right - left), np.float32)
            rgba = np.zeros((bottom - top, right - left, 3), np.float32)
            for tile, rect, roi in visible:
                a, b, c, d = roi
                x, y, w, h = rect
                wx, wy = pixel_coverage(a, c, x, w), pixel_coverage(b, d, y, h)
                geometry = wy[:, None] * wx[None, :]
                ys, xs = slice(b - top, d - top), slice(a - left, c - left)
                old = cov[ys, xs]
                if depth in singleton_feathers:
                    # Evaluate at pixel centres in world coordinates. The local
                    # weight stays spatial; nominal depth opacity is unchanged.
                    fx, fy = singleton_feathers[depth]
                    bounds = tile.bounds
                    xx = view.x0 + (np.arange(a, c, dtype=np.float64) + .5) * view.width / width
                    yy = view.y0 + (np.arange(b, d, dtype=np.float64) + .5) * view.height / height
                    ax = _smootherstep(np.minimum(xx - bounds.x0, bounds.x1 - xx) / fx)
                    ay = _smootherstep(np.minimum(yy - bounds.y0, bounds.y1 - yy) / fy)
                    weight = geometry * (ay[:, None] * ax[None, :]).astype(np.float32)
                elif tile.join_feather:
                    px = np.arange(a, c, dtype=np.float32) + 0.5 - x
                    py = np.arange(b, d, dtype=np.float32) + 0.5 - y
                    fx = _smoothstep(np.minimum(px, w - px) / (w * tile.join_feather))
                    fy = _smoothstep(np.minimum(py, h - py) / (h * tile.join_feather))
                    weight = geometry * fx[None, :] * fy[:, None] * join_strength
                elif self._soft_core_edges and tile.core and depth > 1:
                    # Only the old, localized 2x/4x guides need a feather;
                    # persistent atlas layers cover the whole sampled view.
                    feather = max(1.0, 0.10 * min(w, h))
                    px = np.arange(a, c, dtype=np.float32) + 0.5 - x
                    py = np.arange(b, d, dtype=np.float32) + 0.5 - y
                    fx = _smoothstep(np.minimum(px, w - px) / feather)
                    fy = _smoothstep(np.minimum(py, h - py) / feather)
                    weight = geometry * fx[None, :] * fy[:, None]
                elif tile.core:
                    # Match original endpoints; feather only the *join between
                    # same-depth images*, never the alpha of partly clipped depth.
                    seam = max(1.0, 0.075 * min(w, h))
                    px, py = np.arange(a, c, dtype=np.float32) + 0.5, np.arange(b, d, dtype=np.float32) + 0.5
                    ex = (1 - _smoothstep(x / seam) * (1 - _smoothstep((px - x) / seam))) * (
                        1 - _smoothstep((width - x - w) / seam) * (1 - _smoothstep((x + w - px) / seam))
                    )
                    ey = (1 - _smoothstep(y / seam) * (1 - _smoothstep((py - y) / seam))) * (
                        1 - _smoothstep((height - y - h) / seam) * (1 - _smoothstep((y + h - py) / seam))
                    )
                    weight = geometry * (1 - old * (1 - ey[:, None] * ex[None, :]))
                else:
                    # An atlas region has an overlapping neighboring region only
                    # at a split. Blend those textures without adding a second depth.
                    weight = geometry
                    if len(visible) > 1 and np.any(old):
                        edge_x = np.minimum(np.arange(a, c) + 0.5 - x, x + w - (np.arange(a, c) + 0.5))
                        edge_y = np.minimum(np.arange(b, d) + 0.5 - y, y + h - (np.arange(b, d) + 0.5))
                        seam = max(1.0, 0.08 * min(w, h))
                        feather = _smoothstep(edge_y / seam)[:, None] * _smoothstep(edge_x / seam)[None, :]
                        weight = geometry * (1 - old * (1 - feather))
                patch = rgba[ys, xs]
                sample = self._sample(tile, rect, roi).astype(np.float32)
                patch *= 1 - weight[..., None]
                patch += weight[..., None] * sample
                old *= 1 - weight
                old += weight
            target = out[top:bottom, left:right]
            target += opacity * (rgba - cov[..., None] * target)
        return out

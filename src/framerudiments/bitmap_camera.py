"""Source-space camera for local Deep Zoom pyramids, with bounded tile retention."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import ceil, floor, isclose, ldexp, log2
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image

from .fractal_camera import VIEWPORT_FIELDS, validate_viewport_camera, viewport_parameter_descriptors
from .io import sha256

BITMAP_FIELDS = frozenset({"bitmap_manifest", "bitmap_manifest_sha256"})
NAMESPACE = "{http://schemas.microsoft.com/deepzoom/2008}"
CACHE_BYTES = 64 * 1024**2  # Decoded tile retention, not a source/image size limit.


def validate_bitmap_camera(config, input_count=1):
    if set(config) - (VIEWPORT_FIELDS - {"field_camera_border"} | BITMAP_FIELDS | {
        "id", "type", "inputs", "opacity",
    }):
        raise ValueError("unknown bitmap_camera property")
    validate_viewport_camera({k: v for k, v in config.items() if k not in BITMAP_FIELDS}, input_count)
    path = config.get("bitmap_manifest")
    if not isinstance(path, str) or Path(path).suffix.lower() != ".dzi" or "://" in path or "\0" in path:
        raise ValueError("bitmap_camera requires a local .dzi bitmap_manifest")
    if "bitmap_manifest_sha256" in config:
        value = config["bitmap_manifest_sha256"]
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("bitmap_manifest_sha256 must be a lowercase SHA-256 digest")


def bitmap_parameter_descriptors(config, *, input_count=1):
    validate_bitmap_camera(config, input_count)
    rows = viewport_parameter_descriptors(
        {k: v for k, v in config.items() if k not in BITMAP_FIELDS}, input_count=input_count,
    )
    del rows["field_camera_border"]
    for key in ("field_camera_pan.x", "field_camera_pan.y", "field_camera_anchor.x", "field_camera_anchor.y",
                "field_camera_drift.x", "field_camera_drift.y"):
        rows[key]["units"] = "fitted_axis_fraction"
    return rows


@dataclass(frozen=True)
class TileWindow:
    level: int
    # Destination rectangle, and inverse source mapping in level pixel-edge coordinates.
    destination: tuple
    left: float
    top: float
    step: float
    roi: tuple


class DeepZoomBitmap:
    """Sample an immutable project asset. Planning never opens a tile."""

    def __init__(self, manifest, *, digest=None):
        self.manifest = Path(manifest).resolve()
        self.root = self.manifest.with_name(self.manifest.stem + "_files")
        # A DZI descriptor contains dimensions and encoding, not image data.
        with self.manifest.open("rb") as stream:
            payload = stream.read(65_537)
        if len(payload) > 65_536 or b"<!" in payload or b"\0" in payload:
            raise ValueError("invalid Deep Zoom descriptor")
        if digest is not None and sha256(self.manifest) != digest:
            raise ValueError("Deep Zoom descriptor SHA-256 mismatch")
        try:
            image = ElementTree.fromstring(payload)
            prefix = NAMESPACE if image.tag == NAMESPACE + "Image" else ""
            size, = image
            if image.tag != prefix + "Image" or size.tag != prefix + "Size" or len(size):
                raise ValueError
            self.width, self.height = (int(size.attrib[k]) for k in ("Width", "Height"))
            self.tile_size = int(image.attrib["TileSize"])
            self.overlap = int(image.attrib["Overlap"])
            self.format = image.attrib["Format"].lower()
        except (ElementTree.ParseError, KeyError, ValueError) as exc:
            raise ValueError("invalid or sparse Deep Zoom descriptor") from exc
        if (not 1 <= min(self.width, self.height) <= max(self.width, self.height) <= 2**53 - 1
                or not 1 <= self.tile_size <= 4096 or not 0 <= self.overlap < self.tile_size
                or self.format not in {"jpg", "jpeg", "png", "webp"}):
            raise ValueError("unsupported Deep Zoom dimensions, tile geometry or format")
        self.max_level = (max(self.width, self.height) - 1).bit_length()
        # Per-asset LRU. Even a single unusually large tile is valid without
        # retaining it in the cache. No mutable playback/timing state.
        bytes_per_tile = (self.tile_size + 2*self.overlap)**2 * 4
        self._cached_tile = lru_cache(maxsize=CACHE_BYTES // bytes_per_tile)(self._read_tile)

    def native_zoom(self, size):
        """Zoom ratio where one output pixel spans exactly one source pixel."""
        return max(self.width / size[0], self.height / size[1])

    def level_size(self, level):
        scale = 1 << (self.max_level - level)
        return ((self.width + scale - 1) // scale, (self.height + scale - 1) // scale)

    def _level_divisor(self, level):
        return ldexp(1.0, self.max_level - level)

    def plan(self, size, config, *, level=None):
        w, h = size
        zoom = config.get("field_camera_zoom", 1)
        px, py = config.get("field_camera_pan", (0, 0))
        ax, ay = config.get("field_camera_anchor", (0, 0))
        dx, dy = config.get("field_camera_drift", (0, 0))
        spp = self.native_zoom(size) / zoom
        if level is None:
            level = max(0, min(self.max_level, self.max_level - floor(log2(spp))))
        div = self._level_divisor(level)
        step = spp / div
        left = (self.width * (.5 + px + ax + (dx-ax)/zoom) - w*.5*spp) / div
        top = (self.height * (.5 + py + ay + (dy-ay)/zoom) - h*.5*spp) / div
        if step == 1:
            # Integer camera targets expressed as fractions may round a few
            # ulps off their grid. Do not filter these as fractional crops.
            if isclose(left, round(left), rel_tol=0, abs_tol=1e-9):
                left = float(round(left))
            if isclose(top, round(top), rel_tol=0, abs_tol=1e-9):
                top = float(round(top))
        # Clip at source pixel centres using the *physical* image extent,
        # not padded/rounded dimensions of an odd-sized pyramid level.
        x0, x1 = (max(0, min(w, ceil((x - left)/step - .5))) for x in (0, self.width / div))
        y0, y1 = (max(0, min(h, ceil((y - top)/step - .5))) for y in (0, self.height / div))
        if x1 <= x0 or y1 <= y0:
            return None
        lw, lh = self.level_size(level)
        # Include the bicubic halo even when the view straddles a tile seam.
        halo = 0 if step == 1 and left == int(left) and top == int(top) else 2
        roi = (max(0, floor(left+x0*step)-halo), max(0, floor(top+y0*step)-halo),
               min(lw, ceil(left+x1*step)+halo), min(lh, ceil(top+y1*step)+halo))
        return TileWindow(level, (x0, y0, x1, y1), left, top, step, roi)

    def tiles(self, window):
        """Return intersecting tile keys (level, column, row), including the filter halo."""
        if window is not None:
            x0, y0, x1, y1 = window.roi
            t = self.tile_size
            for y in range(y0//t, (y1-1)//t + 1):
                for x in range(x0//t, (x1-1)//t + 1):
                    yield window.level, x, y

    def tile_name(self, level, x, y):
        return f"{level}/{x}_{y}.{self.format}"

    def _read_tile(self, level, x, y):
        tile = self.root / self.tile_name(level, x, y)
        width, height = self.level_size(level)
        t, o = self.tile_size, self.overlap
        left, top = t*x, t*y
        x0, y0 = max(0, left-o), max(0, top-o)
        x1, y1 = min(width, left+t+o), min(height, top+t+o)
        try:
            # Reject an incorrect header before requesting a full decode.
            formats = ["JPEG"] if self.format.startswith("jp") else [self.format.upper()]
            with Image.open(tile, formats=formats) as decoded:
                if decoded.size != (x1-x0, y1-y0):
                    raise ValueError(f"invalid tile dimensions: {tile}")
                rgba = decoded.convert("RGBA")
        except OSError as exc:
            raise ValueError(f"missing or unreadable Deep Zoom tile: {tile}") from exc
        return rgba, (x0, y0)

    def windows(self, size, config):
        """Return the samples used for one frame, coarsest first."""
        fine = self.plan(size, config)
        if fine is None:
            return ()
        if fine.level > 0 and fine.step > 1.5:
            coarse = self.plan(size, config, level=fine.level - 1)
            weight = (2 - fine.step) * 2
            # Blend over a quarter of the octave rather than flashing details
            # when a level changes. At native 1:1 only original tiles are used.
            return ((coarse, 1-weight), (fine, weight))
        return ((fine, 1),)

    def render(self, size, config):
        windows = self.windows(size, config)
        if not windows:
            return Image.new("RGBA", size)
        a = self._render_window(size, windows[0][0])
        if len(windows) == 1:
            return a
        b = self._render_window(size, windows[1][0])
        weight = windows[1][1]
        return Image.blend(a.convert("RGBa"), b.convert("RGBa"), weight).convert("RGBA")

    def read_region(self, level, box):
        left, top, right, bottom = box
        roi = Image.new("RGBA", (right-left, bottom-top))
        ts = self.tile_size
        for y in range(top//ts, (bottom-1)//ts + 1):
            for x in range(left//ts, (right-1)//ts + 1):
                tile, (tx, ty) = self._cached_tile(level, x, y)
                lx, ly = max(left, x*ts), max(top, y*ts)
                rx, ry = min(right, (x+1)*ts), min(bottom, (y+1)*ts)
                roi.paste(tile.crop((lx-tx, ly-ty, rx-tx, ry-ty)), (lx-left, ly-top))
        return roi

    def _render_window(self, size, plan, *, prepare=None):
        result = Image.new("RGBA", size)
        x0, y0, x1, y1 = plan.destination
        left, top = plan.roi[:2]
        roi = self.read_region(plan.level, plan.roi)
        if prepare is not None:
            roi = prepare(roi)
        delta_x, delta_y = plan.left + x0*plan.step - left, plan.top + y0*plan.step - top
        if plan.step == 1 and delta_x == int(delta_x) and delta_y == int(delta_y):
            ox, oy = int(delta_x), int(delta_y)
            view = roi.crop((ox, oy, ox+x1-x0, oy+y1-y0))
        else:
            view = roi.transform((x1-x0, y1-y0), Image.Transform.AFFINE,
                                 (plan.step, 0, delta_x, 0, plan.step, delta_y),
                                 resample=Image.Resampling.BICUBIC)
        result.paste(view, (x0, y0))
        return result

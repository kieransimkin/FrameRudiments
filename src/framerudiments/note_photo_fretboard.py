"""Calibrated, still-photo string and fret overlay on the source MIDI clock."""

from bisect import bisect_right
from dataclasses import dataclass
import math

from PIL import Image, ImageDraw, ImageOps

from .io import fields, integer, number
from .note_fingering import FingeringView
from .note_view_support import font

MAX_IMAGE_PIXELS = 60_000_000
MAX_LAYER_PIXELS = 36 * 1024**2


def xy(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Each fret landmark needs [x, y] normalized to the oriented photograph")
    return tuple(number(v, "Photo point", minimum=0, maximum=1) for v in value)


@dataclass(frozen=True)
class Perspective:
    coeff: tuple

    @classmethod
    def create(cls, corners):
        # Source unit-square order: first/start, first/end, last/end, last/start.
        crosses = []
        for i in range(4):
            a, b, c = (corners[(i + j) % 4] for j in range(3))
            crosses.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
        if not (min(crosses) > 1e-8 or max(crosses) < -1e-8):
            raise ValueError("Fret landmarks must form non-crossing, nondegenerate quadrilaterals")
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = corners
        dx1, dx2, dx3 = x1 - x2, x3 - x2, x0 - x1 + x2 - x3
        dy1, dy2, dy3 = y1 - y2, y3 - y2, y0 - y1 + y2 - y3
        denom = dx1 * dy2 - dx2 * dy1
        g, h = (dx3 * dy2 - dx2 * dy3) / denom, (dx1 * dy3 - dx3 * dy1) / denom
        if min(1 + g, 1 + h, 1 + g + h) <= 1e-6:
            raise ValueError("Fret perspective cannot cross the camera plane")
        return cls((x1 * (1 + g) - x0, x3 * (1 + h) - x0, x0, y1 * (1 + g) - y0, y3 * (1 + h) - y0, y0, g, h))

    def __call__(self, u, v):
        a, b, c, d, e, f, g, h = self.coeff
        denom = g * u + h * v + 1
        return (a * u + b * v + c) / denom, (d * u + e * v + f) / denom


def scale_distance(fret, capo):
    """Equal-tempered fret spacing measured from the physical nut."""
    return 1 - 2 ** (-(fret + capo) / 12)


class FretCalibration:
    def __init__(self, landmarks, frets, strings, capo, offsets=None):
        if not isinstance(landmarks, list) or not 2 <= len(landmarks) <= frets + 1:
            raise ValueError("Photo fretboard needs at least two visible fret landmarks")
        rows = []
        directions = []
        for item in landmarks:
            fields(item, {"fret", "first", "last"}, "photo fret landmark")
            f = integer(item.get("fret"), "Photo fret", minimum=0, maximum=frets)
            first, last = xy(item.get("first")), xy(item.get("last"))
            directions.append((last[0] - first[0], last[1] - first[1]))
            rows.append((f, first, last))
        self.frets = tuple(r[0] for r in rows)
        if any(a >= b for a, b in zip(self.frets, self.frets[1:])):
            raise ValueError("Photo fret numbers must increase")
        if any(dx * directions[0][0] + dy * directions[0][1] <= 0 for dx, dy in directions):
            raise ValueError("Every landmark must preserve first-to-last string order")
        self.rows = tuple(rows)
        self.planes = tuple(Perspective.create((a[1], b[1], b[2], a[2])) for a, b in zip(rows, rows[1:]))
        self.capo = capo
        if strings < 2:
            raise ValueError("Photo calibrations require at least two strings")
        if offsets is None:
            self.offsets = tuple(i / (strings - 1) for i in range(strings))
        else:
            if not isinstance(offsets, list) or len(offsets) != strings:
                raise ValueError("Photo string_offsets must match the declared tuning")
            self.offsets = tuple(number(v, "Photo string offset", minimum=0, maximum=1) for v in offsets)
            if (
                self.offsets[0] != 0
                or self.offsets[-1] != 1
                or any(a >= b for a, b in zip(self.offsets, self.offsets[1:]))
            ):
                raise ValueError("Photo string_offsets must increase from 0 to 1")
        self.lateral = min(b - a for a, b in zip(self.offsets, self.offsets[1:]))

    def locate(self, fret, string):
        if not self.frets[0] <= fret <= self.frets[-1]:
            return None
        lo_fret = max(self.frets[0], fret - 1)
        d = scale_distance(fret, self.capo)
        prior = scale_distance(lo_fret, self.capo)
        at = 0.74 * d + 0.26 * prior
        i = max(0, min(len(self.planes) - 1, bisect_right(self.frets, lo_fret) - 1))
        d0, d1 = (scale_distance(value, self.capo) for value in self.frets[i : i + 2])
        u = (at - d0) / (d1 - d0)
        cell = (d - prior) / (d1 - d0) if d > prior else 0.18 / (self.frets[i + 1] - self.frets[i])
        return self.planes[i], u, self.offsets[string - 1], cell


class PhotoFretboardView:
    def __init__(self, layer, settings):
        self.layer = layer
        fields(
            settings,
            {
                "photo",
                "landmarks",
                "fingering",
                "string_offsets",
                "crop",
                "fit",
                "marker_size",
                "show_calibration",
            },
            "photo fretboard",
        )
        if "photo" not in settings:
            raise ValueError("Photo fretboard requires a pinned photo")
        self.image_ref = layer.project.ref(settings["photo"])
        self.fingering = FingeringView(layer, settings.get("fingering", {}))
        self.calibration = FretCalibration(
            settings.get("landmarks"),
            self.fingering.frets,
            len(self.fingering.tuning),
            self.fingering.capo,
            settings.get("string_offsets"),
        )
        crop = settings.get("crop", [0, 0, 1, 1])
        if not isinstance(crop, list) or len(crop) != 4:
            raise ValueError("Photo crop needs [left, top, right, bottom] normalized to the oriented image")
        self.crop = tuple(number(v, "Photo crop", minimum=0, maximum=1) for v in crop)
        if not (self.crop[0] < self.crop[2] and self.crop[1] < self.crop[3]):
            raise ValueError("Photo crop must have positive width and height")
        self.fit = settings.get("fit", "contain")
        if self.fit not in ("contain", "cover"):
            raise ValueError("Photo fit must be contain or cover")
        self.marker = number(
            settings.get("marker_size", 0.36), "Photo marker size", minimum=0.12, maximum=0.49
        )
        self.guide = settings.get("show_calibration", False)
        if type(self.guide) is not bool:
            raise ValueError("Photo show_calibration must be a boolean")
        a, b, c, d = layer.bounds
        if (c - a) * (d - b) * layer.project.output_quality.vector_scale**2 > MAX_LAYER_PIXELS:
            raise ValueError("Photo fretboard raster too large; lower vector spatial scale or layer bounds")
        with Image.open(self.image_ref["path"]) as photo:
            if photo.width * photo.height > MAX_IMAGE_PIXELS or getattr(photo, "n_frames", 1) != 1:
                raise ValueError("Photo fretboard needs a single still image up to 60 megapixels")
            oriented = ImageOps.exif_transpose(photo)
            self.image = oriented.convert("RGBA")
        self.cached = None
        self.frame_report = {}
        self.evidence = dict(
            **self.fingering.evidence,
            photo_sha256=self.image_ref["sha256"],
            landmarks=list(self.calibration.frets),
            layout="perspective-correct interpolation between measured fret wires",
            motion="still-camera calibration; no tracking or automatic frets",
        )

    def close(self):
        if self.cached is not None:
            self.cached[1].close()
            self.cached = None
        self.image.close()

    def query_window(self, now):
        return now, now

    def _prepare(self, size):
        if self.cached is not None and self.cached[0] == size:
            return self.cached
        if self.cached is not None:
            self.cached[1].close()
        ow, oh = self.image.size
        left, top, right, bottom = self.crop
        width, height = (right - left) * ow, (bottom - top) * oh
        # Compute the single source->display affine transform first. Resample only
        # the visible output viewport, not a potentially huge offscreen crop.
        scale = (min if self.fit == "contain" else max)(size[0] / width, size[1] / height)
        x, y = (size[0] - width * scale) / 2, (size[1] - height * scale) / 2
        xa, ya = max(0, round(x)), max(0, round(y))
        xb, yb = min(size[0], round(x + width * scale)), min(size[1], round(y + height * scale))
        if xb <= xa or yb <= ya:
            # Very narrow strips can round to zero pixels without a valid raster.
            raise ValueError("Photo crop produces a subpixel viewport")
        src = (
            max(left * ow, left * ow + (xa - x) / scale),
            max(top * oh, top * oh + (ya - y) / scale),
            min(right * ow, left * ow + (xb - x) / scale),
            min(bottom * oh, top * oh + (yb - y) / scale),
        )
        if src[2] <= src[0] or src[3] <= src[1]:
            raise ValueError("Photo crop does not intersect its output viewport")
        backdrop = self.image.resize((xb - xa, yb - ya), Image.Resampling.LANCZOS, box=src)

        def transform(p):
            return xa + (p[0] * ow - src[0]) * (xb - xa) / (src[2] - src[0]), ya + (p[1] * oh - src[1]) * (
                yb - ya
            ) / (src[3] - src[1])

        self.cached = size, backdrop, (xa, ya), transform
        return self.cached

    def draw(self, canvas, now, notes, active, sounding):
        w, h = canvas.size
        _, backdrop, offset, transform = self._prepare(canvas.size)
        canvas.alpha_composite(backdrop, offset)
        draw = ImageDraw.Draw(canvas)
        if self.guide:
            for fret, first, last in self.calibration.rows:
                p, q = transform(first), transform(last)
                draw.line((p, q), fill="#7ef7f6", width=max(1, round(w * 0.002)))
                if self.layer.labels:
                    draw.text(
                        p,
                        str(fret),
                        font=font(self.layer, min(w * 0.023, h * 0.041)),
                        fill="#8bfff7",
                        anchor="rb",
                    )
        visible, off_camera = [], []
        labels = self.layer.labels
        for n in sorted(sounding, key=lambda note: note.velocity):
            i = self.fingering.lookup[id(n)]
            p = self.fingering.positions[i]
            item = dict(note_index=i, key=n.key, string=p["string"], fret=p["fret"])
            placed = self.calibration.locate(p["fret"], p["string"])
            if placed is None:
                off_camera.append({**item, "reason": "outside_calibration"})
                continue
            plane, u, v, span = placed
            px, py = transform(plane(u, v))
            if not (
                offset[0] <= px < offset[0] + backdrop.width and offset[1] <= py < offset[1] + backdrop.height
            ):
                off_camera.append({**item, "reason": "outside_viewport"})
                continue
            visible.append(dict(**item, x=round(px / w, 6), y=round(py / h, 6)))
            # A small ellipse on the board plane becomes perspective-correct in the photograph.
            du, dv = min(span * self.marker, 0.25), self.calibration.lateral * self.marker
            points = [
                transform(
                    plane(
                        max(0, min(1, u + du * math.cos(i * math.tau / 24))),
                        max(0, min(1, v + dv * math.sin(i * math.tau / 24))),
                    )
                )
                for i in range(24)
            ]
            # Outer strings and the nut are on an edge of the calibrated surface.
            # Preserve a compact visible marker there even if most of the ellipse clips.
            colour = self.layer._colour(n)
            if min(w, h) >= 10:
                draw.polygon(points, fill=colour)
                draw.line([*points, points[0]], fill="#edffff", width=max(1, round(w * 0.0014)))
                r = max(1, round(min(w, h) * 0.006))
                draw.ellipse((px - r, py - r, px + r, py + r), fill="#fbffff")
                if labels:
                    message = f"{p['string']}:{p['fret']}"
                    face = font(self.layer, min(w * 0.020, h * 0.038))
                    outward = -1 if py > h * 0.50 else 1
                    draw.text(
                        (px, py + outward * min(h * 0.045, w * 0.027)),
                        message,
                        font=face,
                        anchor="mb" if outward < 0 else "mt",
                        fill="#ffffff",
                        stroke_width=max(1, round(w * 0.0013)),
                        stroke_fill="#071b2a",
                    )
        self.frame_report = dict(
            photo_positions=visible,
            off_camera_positions=off_camera,
            fingering_inferred=self.fingering.inferred,
            fretboard_photo_sha256=self.image_ref["sha256"],
        )

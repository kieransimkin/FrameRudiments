"""Perspective keyboard and guitar neck driven directly by the note timeline."""

from array import array
import math

from PIL import ImageDraw

from .io import fields, number
from .note_fingering import FingeringView
from .note_spatial import FACES, MAX_RASTER_PIXELS, box_corners, raster_box
from .note_view_support import label
from .solid_spatial_renderers import _project, _rotate


class InstrumentView:
    def __init__(self, layer, settings):
        self.layer = layer
        self.guitar = layer.view == "guitar-3d"
        fields(
            settings,
            {
                "camera",
                "yaw_degrees",
                "pitch_degrees",
                "orbit_degrees",
                "orbit_seconds",
                *({"fingering"} if self.guitar else set()),
            },
            "3D instrument",
        )
        self.camera = settings.get("camera", "fixed")
        if self.camera not in ("fixed", "orbit"):
            raise ValueError("Instrument camera must be fixed or orbit")
        if self.camera == "fixed" and {"orbit_degrees", "orbit_seconds"} & settings.keys():
            raise ValueError("Instrument orbit settings require camera: orbit")
        self.yaw = number(settings.get("yaw_degrees", -18), "Instrument yaw", minimum=-48, maximum=48)
        self.pitch = number(settings.get("pitch_degrees", 49), "Instrument pitch", minimum=24, maximum=76)
        self.orbit = number(settings.get("orbit_degrees", 16), "Instrument orbit", minimum=1, maximum=30)
        self.period = number(
            settings.get("orbit_seconds", 10), "Instrument orbit period", minimum=2, maximum=120
        )
        self.distance = 13.5
        left, top, right, bottom = layer.bounds
        scale = layer.project.output_quality.vector_scale
        if (right - left) * (bottom - top) * scale**2 > MAX_RASTER_PIXELS:
            raise ValueError(
                "Instrument depth buffer too large; lower vector spatial scale or use smaller bounds"
            )
        self.fingering = FingeringView(layer, settings.get("fingering", {})) if self.guitar else None
        self.keys = (
            tuple(
                (key, 8.8 * (a - 0.5), 8.8 * (b - 0.5), black)
                for key, (a, b, black) in layer.geometry.items()
            )
            if not self.guitar
            else ()
        )
        self.fitted = {}
        self.frame_report = {}
        self.evidence = dict(
            instrument="guitar fretboard" if self.guitar else "piano keyboard",
            camera=self.camera,
            backend="CPU perspective reciprocal-depth triangles",
            clock="same output seconds as MIDI; no input, simulation or alternate clock",
            articulation="physical key press vs pedal-only sound"
            if not self.guitar
            else "fret markers follow sounding intervals; string and fret stay fixed",
        )
        if self.fingering is not None:
            self.evidence.update(self.fingering.evidence)

    def query_window(self, now):
        return now, now

    def _yaw_at(self, now):
        amount = self.orbit * math.sin(math.tau * now / self.period) if self.camera == "orbit" else 0
        return math.radians(self.yaw + amount)

    def _focal(self, size):
        if size not in self.fitted:
            extent_x = extent_y = 0.0
            angles = (
                [self._yaw_at(self.period * i / 24) for i in range(24)]
                if self.camera == "orbit"
                else [self._yaw_at(0)]
            )
            for yaw in angles:
                for p in box_corners(-4.9, 4.9, -0.55, 0.52, -1.65, 1.7):
                    a, b, z = _rotate(*p, yaw, math.radians(self.pitch))
                    extent_x = max(extent_x, abs(a) / (self.distance - z))
                    extent_y = max(extent_y, abs(b) / (self.distance - z))
            self.fitted[size] = min(size[0] * 0.45 / extent_x, size[1] * 0.405 / extent_y)
        return self.fitted[size]

    def draw(self, canvas, now, notes, active, sounding):
        yaw, pitch = self._yaw_at(now), math.radians(self.pitch)
        self.frame_report = {
            "camera_yaw_degrees": round(math.degrees(yaw), 5),
            "instrument_output_seconds": now,
        }
        active_by_key, sounding_by_key = {}, {}
        for source, target in ((active, active_by_key), (sounding, sounding_by_key)):
            for n in sorted(source, key=lambda n: n.velocity):
                target[n.key] = n
        if not self.guitar:
            self.frame_report.update(
                pressed_keys=sorted(active_by_key),
                pedal_only_keys=sorted(sounding_by_key.keys() - active_by_key.keys()),
            )
        else:
            self.frame_report.update(
                fingering_inferred=self.fingering.inferred,
                sounding_positions=[
                    {"key": n.key, **self.fingering.positions[self.fingering.lookup[id(n)]]} for n in sounding
                ],
            )
        w, h = canvas.size
        if min(canvas.size) < 16:
            return
        pixels = canvas.load()
        depth = array("f", [math.inf]) * (w * h)
        focal = self._focal(canvas.size)
        eye_x = -math.sin(yaw) * math.cos(pitch) * self.distance
        eye_y = math.sin(pitch) * self.distance
        eye_z = math.cos(yaw) * math.cos(pitch) * self.distance
        count = 0

        def project(point):
            return _project(_rotate(*point, yaw, pitch), canvas.size, focal, self.distance)

        def box(xa, xb, ya, yb, za, zb, rgb):
            nonlocal count
            faces = tuple(
                f
                for f, shown in zip(
                    FACES,
                    (
                        eye_z < za,
                        eye_z > zb,
                        eye_x < xa,
                        eye_x > xb,
                        eye_y < ya,
                        eye_y > yb,
                    ),
                )
                if shown
            )
            vertices = tuple(project(p) for p in box_corners(xa, xb, ya, yb, za, zb))
            count += raster_box(pixels, depth, canvas.size, vertices, (*rgb, 255), faces)

        if self.guitar:
            self._draw_guitar(box, sounding)
        else:
            self._draw_keys(box, active_by_key, sounding_by_key)
        self.frame_report["depth_pixel_writes"] = count
        if self.layer.labels:
            draw = ImageDraw.Draw(canvas)
            title = "GUITAR FRETBOARD" if self.guitar else "PIANO KEYBOARD"
            label(
                draw,
                (w * 0.045, h * 0.063),
                title + (" / ORBIT" if self.camera == "orbit" else ""),
                self.layer,
                min(w * 0.041, h * 0.064),
                max_width=w * 0.73,
                fill="#e9f4ff",
            )
            label(
                draw,
                (w * 0.82, h * 0.071),
                f"{now:.2f} s",
                self.layer,
                min(w * 0.033, h * 0.047),
                max_width=w * 0.145,
                fill="#b6cbe0",
            )
            legend = (
                ("SUGGESTED STRING / FRET" if self.fingering.inferred else "AUTHORED STRING / FRET")
                if self.guitar
                else "BRIGHT: HELD KEY   •   DIM: PEDAL SUSTAIN"
            )
            label(
                draw,
                (w * 0.045, h * 0.89),
                legend,
                self.layer,
                min(w * 0.023, h * 0.036),
                max_width=w * 0.9,
                fill="#a8bed2",
            )
            if self.guitar:
                for string in range(1, len(self.fingering.tuning) + 1):
                    z = self._string(string)
                    x, y, _ = project((-4.83, 0.13, z))
                    label(
                        draw,
                        (x, y),
                        self.fingering.names[string - 1],
                        self.layer,
                        min(w * 0.017, h * 0.027),
                        fill="#dceafb",
                    )
                for fret in (3, 5, 7, 9, 12, 15, 17, 19, 21, 24, 27, 30, 33, 36):
                    if fret <= self.fingering.frets:
                        x, y, _ = project((self._marker(fret), 0.09, 1.48))
                        label(draw, (x, y), str(fret), self.layer, min(w * 0.018, h * 0.031), fill="#dceafb")

    def _draw_keys(self, box, active, sounding):
        box(-4.59, 4.59, -0.44, -0.15, -1.37, 1.26, (29, 45, 65))
        box(-4.59, 4.59, -0.17, 0.16, -1.37, -0.91, (41, 63, 85))
        for key, a, b, black in self.keys:
            rest = (34, 45, 62) if black else (207, 219, 228)
            top = 0.32 if black else 0.05
            if key in active:
                rgb = self.layer._colour(active[key])[:3]
                tint = tuple(round(c * 0.78 + 45) for c in rgb)
                top -= 0.065
            elif key in sounding:
                rgb = self.layer._colour(sounding[key])[:3]
                tint = tuple(round(c * 0.45 + r * 0.5) for c, r in zip(rgb, rest))
            else:
                tint = rest
            left = a + min(0.028, (b - a) * 0.09)
            right = b - min(0.028, (b - a) * 0.09)
            box(left, right, -0.14, top, -0.90, 0.37 if black else 1.13, tint)

    def _fret(self, fret):
        return -4.10 + 8.48 * (1 - 2 ** (-fret / 12)) / (1 - 2 ** (-self.fingering.frets / 12))

    def _marker(self, fret):
        if fret == 0:
            return -4.41
        return self._fret(fret) * 0.72 + self._fret(fret - 1) * 0.28

    def _string(self, string):
        return -1.03 + 2.06 * (string - 0.5) / len(self.fingering.tuning)

    def _draw_guitar(self, box, sounding):
        box(-4.59, 4.51, -0.30, -0.06, -1.17, 1.17, (105, 63, 53))
        box(-4.59, 4.51, -0.06, 0.04, -1.17, 1.17, (109, 75, 65))
        for fret in range(self.fingering.frets + 1):
            x = self._fret(fret)
            width = 0.037 if fret == 0 else 0.014
            box(
                x - width,
                x + width,
                0.04,
                0.11,
                -1.15,
                1.15,
                (227, 220, 201) if fret == 0 else (151, 157, 164),
            )
        for i in range(1, len(self.fingering.tuning) + 1):
            z = self._string(i)
            r = min(0.028, 0.012 + i * 0.0018)
            box(-4.55, 4.48, 0.12, 0.14, z - r, z + r, (195, 185, 169))
        highlighted = {}
        for n in sorted(sounding, key=lambda n: n.velocity):
            position = self.fingering.positions[self.fingering.lookup[id(n)]]
            highlighted[position["string"], position["fret"]] = n
        for (string, fret), n in highlighted.items():
            x, z = self._marker(fret), self._string(string)
            rgb = self.layer._colour(n)[:3]
            radius = min(0.12, 0.70 / len(self.fingering.tuning))
            width = min(0.13, (self._fret(fret) - self._fret(fret - 1)) * 0.22) if fret else 0.13
            box(
                x - width,
                x + width,
                0.14,
                0.32,
                z - radius,
                z + radius,
                tuple(round(c * 0.83 + 38) for c in rgb),
            )
            box(x - width, x + width, 0.32, 0.36, z - radius * 0.55, z + radius * 0.55, (216, 251, 255))

"""Walk-through MIDI score: source-time prisms in a depth-tested camera."""

from array import array
import math

from PIL import ImageDraw

from .io import fields, integer, number
from .note_view_support import label, window
from .solid_spatial_renderers import _project, _raster_triangle, _rotate

# Each face is split into two triangles sharing the existing reciprocal-Z raster.
FACES = (
    ((0, 1, 3, 2), 0.56),  # far z
    ((4, 5, 7, 6), 0.87),  # near z
    ((0, 4, 6, 2), 0.74),  # x start
    ((1, 5, 7, 3), 0.62),  # x end
    ((0, 1, 5, 4), 0.51),  # y bottom
    ((2, 3, 7, 6), 1.13),  # y top
)
MAX_RASTER_PIXELS = 36 * 1024**2


def box_corners(x0, x1, y0, y1, z0, z1):
    return tuple((x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1))


def raster_box(pixels, depth, size, vertices, tint, faces=FACES):
    """Draw a true box with order-independent depth; return changed pixel count."""
    count = 0
    for (i, j, k, m), light in faces:
        shaded = tuple(min(255, round(c * light)) for c in tint[:3]) + (tint[3],)
        count += _raster_triangle(pixels, depth, size, (vertices[i], vertices[j], vertices[k]), shaded)
        count += _raster_triangle(pixels, depth, size, (vertices[i], vertices[k], vertices[m]), shaded)
    return count


class SpatialScoreView:
    def __init__(self, layer, settings):
        fields(
            settings,
            {
                "group_by",
                "time_mode",
                "camera",
                "yaw_degrees",
                "pitch_degrees",
                "orbit_degrees",
                "orbit_seconds",
                "track_spacing",
                "max_visible_notes",
            },
            "spatial score",
        )
        self.layer = layer
        left, top, right, bottom = layer.bounds
        scale = layer.project.output_quality.vector_scale
        if (right - left) * (bottom - top) * scale**2 > MAX_RASTER_PIXELS:
            raise ValueError(
                "Spatial score depth buffer too large; lower vector spatial scale or use smaller bounds"
            )
        self.group_by = settings.get("group_by", "track")
        self.mode = settings.get("time_mode", "scroll")
        self.camera = settings.get("camera", "fixed")
        if (
            self.group_by not in ("track", "channel")
            or self.mode not in ("scroll", "overview")
            or self.camera not in ("fixed", "orbit")
        ):
            raise ValueError("Spatial score requires track/channel, scroll/overview and fixed/orbit")
        if self.camera == "fixed" and ({"orbit_degrees", "orbit_seconds"} & settings.keys()):
            raise ValueError("Spatial orbit settings require camera: orbit")
        self.yaw = number(settings.get("yaw_degrees", -25), "Spatial yaw", minimum=-60, maximum=60)
        self.pitch = number(settings.get("pitch_degrees", 15), "Spatial pitch", minimum=-40, maximum=40)
        self.orbit = number(settings.get("orbit_degrees", 16), "Spatial orbit", minimum=1, maximum=35)
        self.period = number(
            settings.get("orbit_seconds", 14), "Spatial orbit period", minimum=2, maximum=120
        )
        self.spacing = number(
            settings.get("track_spacing", 0.62), "Spatial track spacing", minimum=0.25, maximum=1.4
        )
        self.limit = integer(
            settings.get("max_visible_notes", 512), "Spatial score note budget", minimum=1, maximum=2048
        )
        selected = [n for n in layer.timeline.notes if layer._selected(n)]
        self.groups = tuple(sorted({self.group(n) for n in selected}))
        if not 1 <= len(self.groups) <= 16:
            raise ValueError("Spatial score needs 1..16 selected track/channel planes")
        if self.mode == "overview" and len(selected) > self.limit:
            raise ValueError("Spatial score overview exceeds note budget; use scroll or select fewer tracks")
        self.z = {
            group: (i - (len(self.groups) - 1) * 0.5) * self.spacing for i, group in enumerate(self.groups)
        }
        source_names = layer.timeline.data["provenance"].get("track_names")
        source_names = source_names if isinstance(source_names, dict) else {}
        self.names = {}
        for group in self.groups:
            name = source_names.get(str(group)) if self.group_by == "track" else None
            fallback = f"{self.group_by.title()} {group}"
            self.names[group] = (
                name[:48] if isinstance(name, str) and name.strip() and name.isprintable() else fallback
            )
        self.colours = {g: layer.palette[i % len(layer.palette)] for i, g in enumerate(self.groups)}
        low = min(n.key for n in selected)
        high = max(n.key for n in selected)
        self.centre = (low + high) * 0.5
        self.pitch_step = 2.5 / max(12, high - low)
        self.axes = (-4.35, 4.35)
        self.floor = (low - self.centre) * self.pitch_step - 0.25
        self.ceiling = (high - self.centre) * self.pitch_step + 0.23
        self.z_extent = max(abs(min(self.z.values())), abs(max(self.z.values()))) + 0.16
        radius = math.sqrt(self.axes[1] ** 2 + 1.55**2 + self.z_extent**2)
        self.distance = radius * 2.65
        self.frame_report = {}
        self.evidence = dict(
            layout="3D prisms: X continuous seconds, Y MIDI pitch, Z track/channel plane",
            axes=["output_seconds", "midi_key", self.group_by],
            camera=self.camera,
            time_mode=self.mode,
            backend="CPU perspective reciprocal-depth triangles",
            planes=[dict(id=g, name=self.names[g], depth=self.z[g]) for g in self.groups],
            physical_release="solid body; pedal-only continuation darker",
            zero_length="small visible diamond-like prism at the onset; no added duration",
        )
        self.last_size = None
        self.focal = None

    def group(self, note):
        return note.track if self.group_by == "track" else note.channel

    def query_window(self, now):
        return window(self.layer, now, self.mode)

    def _yaw_at(self, now):
        sweep = self.orbit * math.sin(math.tau * now / self.period) if self.camera == "orbit" else 0
        return math.radians(self.yaw + sweep)

    def _fit(self, size):
        # One safe focal length for the whole orbit, so the camera never "breathes".
        w, h = size
        extent_x, extent_y = 0.0, 0.0
        yaws = (
            [self._yaw_at(self.period * i / 20) for i in range(20)]
            if self.camera == "orbit"
            else [self._yaw_at(0)]
        )
        for yaw in yaws:
            for x, y, z in box_corners(*self.axes, self.floor, self.ceiling, -self.z_extent, self.z_extent):
                a, b, c = _rotate(x, y, z, yaw, math.radians(self.pitch))
                extent_x = max(extent_x, abs(a) / (self.distance - c))
                extent_y = max(extent_y, abs(b) / (self.distance - c))
        return min(w * 0.43 / max(0.001, extent_x), h * 0.355 / max(0.001, extent_y))

    def draw(self, canvas, now, notes, active, sounding):
        w, h = canvas.size
        low, high = self.query_window(now)
        report = {
            "planes": [
                dict(id=g, sounding_keys=sorted({n.key for n in sounding if self.group(n) == g}))
                for g in self.groups
            ],
            "camera_yaw_degrees": round(math.degrees(self._yaw_at(now)), 5),
            "playhead_output_seconds": now,
            "window_output_seconds": [low, high],
        }
        self.frame_report = report
        if len(notes) > self.limit:
            raise ValueError(
                "Spatial score viewport exceeds its note budget; select fewer tracks or shorten lookahead/history"
            )
        if min(w, h) < 16:
            return
        if self.last_size != canvas.size:
            self.focal = self._fit(canvas.size)
            self.last_size = canvas.size
        depth = array("f", [math.inf]) * (w * h)
        pixels = canvas.load()
        yaw, pitch = self._yaw_at(now), math.radians(self.pitch)
        x0, x1 = self.axes
        eye_x = -math.sin(yaw) * math.cos(pitch) * self.distance
        eye_y = math.sin(pitch) * self.distance
        eye_z = math.cos(yaw) * math.cos(pitch) * self.distance

        def time_x(t):
            return x0 + (t - low) / (high - low) * (x1 - x0)

        def draw_box(xa, xb, ya, yb, za, zb, tint):
            verts = tuple(
                _project(_rotate(*vertex, yaw, pitch), canvas.size, self.focal, self.distance)
                for vertex in box_corners(xa, xb, ya, yb, za, zb)
            )
            visible_faces = tuple(
                face
                for face, present in zip(
                    FACES, (eye_z < za, eye_z > zb, eye_x < xa, eye_x > xb, eye_y < ya, eye_y > yb)
                )
                if present
            )
            return raster_box(pixels, depth, canvas.size, verts, tint, visible_faces)

        for g in self.groups:
            z = self.z[g]
            tint = self.colours[g]
            rail = tuple(round(c * 0.34 + 12) for c in tint[:3]) + (255,)
            draw_box(x0, x1, self.floor, self.floor + 0.019, z - 0.024, z + 0.024, rail)
        # Sparse rails in three-dimensional space; no opaque sheet obscures the notes.
        mark = time_x(now)
        playhead = (208, 242, 255, 255)
        if x0 <= mark <= x1:
            for z in (-self.z_extent, self.z_extent):
                draw_box(mark - 0.012, mark + 0.012, self.floor, self.ceiling, z - 0.011, z + 0.011, playhead)
            for y in (self.floor, self.ceiling):
                draw_box(
                    mark - 0.012, mark + 0.012, y - 0.009, y + 0.009, -self.z_extent, self.z_extent, playhead
                )
        # Whole-second ticks are visual ruler marks, never a beat/quantization grid.
        step = max(1, math.ceil((high - low) / 9))
        for tick in range(
            math.ceil(max(0, low) / step),
            math.floor(min(high, float(self.layer.project.duration)) / step) + 1,
        ):
            px = time_x(tick * step)
            draw_box(
                px - 0.006,
                px + 0.006,
                self.floor - 0.01,
                self.floor + 0.004,
                -self.z_extent,
                self.z_extent,
                (26, 45, 62, 255),
            )
        sounding_ids = {id(n) for n in sounding}
        bodies = tails = chips = 0
        note_pixels = 0
        for n in notes:
            xc = time_x(n.start_seconds)
            end = time_x(n.end_seconds)
            if end < x0 or xc > x1:
                continue
            g = self.group(n)
            z = self.z[g]
            y = (n.key - self.centre) * self.pitch_step
            h2 = max(0.012, min(0.071, self.pitch_step * 0.37))
            rgb = self.colours[g]
            bright = 0.55 + 0.45 * n.velocity / 127
            if id(n) in sounding_ids:
                bright = min(1.35, bright * 1.4)
            colour = tuple(min(255, round(c * bright)) for c in rgb[:3]) + (rgb[3],)
            dark = tuple(round(c * 0.49) for c in colour[:3]) + (colour[3],)
            start, stop = max(x0, xc), min(x1, end)
            if n.start_seconds == n.end_seconds:
                chips += 1
                note_pixels += draw_box(
                    max(x0, xc - 0.021), min(x1, xc + 0.021), y - h2, y + h2, z - 0.085, z + 0.085, colour
                )
                continue
            release = min(stop, max(start, time_x(n.release_seconds)))
            if start < release:
                bodies += 1
                note_pixels += draw_box(start, release, y - h2, y + h2, z - 0.085, z + 0.085, colour)
            if release < stop:
                tails += 1
                note_pixels += draw_box(
                    release, stop, y - h2 * 0.61, y + h2 * 0.61, z - 0.048, z + 0.048, dark
                )
        report.update(
            body_prisms=bodies, pedal_prisms=tails, onset_chips=chips, depth_pixel_writes=note_pixels
        )
        if not self.layer.labels:
            return
        overlay = ImageDraw.Draw(canvas)
        label(
            overlay,
            (w * 0.045, h * 0.036),
            "SPATIAL SCORE   /   " + ("ORBIT" if self.camera == "orbit" else "READING CAMERA"),
            self.layer,
            min(h * 0.048, w * 0.031),
            fill="#f0f8ff",
            max_width=w * 0.77,
        )
        label(
            overlay,
            (w * 0.84, h * 0.045),
            f"{now:.2f} s",
            self.layer,
            min(h * 0.038, w * 0.024),
            fill="#bacadb",
            max_width=w * 0.13,
        )
        columns = min(len(self.groups), 4)
        rows = math.ceil(len(self.groups) / columns)
        for i, g in enumerate(self.groups):
            lx = w * (0.045 + 0.235 * (i % columns))
            ly = h * (0.955 - 0.034 * (rows - i // columns))
            swatch = max(1, round(min(h, w) * 0.012))
            overlay.rectangle((lx, ly + swatch * 0.3, lx + swatch, ly + swatch * 1.3), fill=self.colours[g])
            label(
                overlay,
                (lx + swatch * 1.65, ly),
                self.names[g],
                self.layer,
                min(h * 0.031, w * 0.023),
                max_width=w * 0.219 - swatch * 1.65,
            )

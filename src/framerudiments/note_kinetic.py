"""A clock-driven 3D marble instrument. Contact is calculated from each MIDI onset."""

from array import array
from dataclasses import dataclass
import math

from PIL import ImageDraw

from .io import fields, integer, number
from .note_spatial import FACES, MAX_RASTER_PIXELS, box_corners, raster_box
from .note_view_support import label
from .solid_spatial_renderers import _project, _raster_triangle, _rotate

BANKS = ("bells", "strings", "drums")
COLOURS = {"bells": (219, 171, 93), "strings": (100, 188, 206), "drums": (222, 120, 160)}


@dataclass(frozen=True)
class Target:
    bank: str
    key: int
    x: float
    z: float
    top: float
    half_width: float


def marble_path(target, age, travel, bounce, arc, radius, side):
    """Return the 3D marble centre; the low point at age zero is exact contact."""
    if age < -travel or age >= bounce:
        return None
    if age < 0:
        u = 1 + age / travel
        return (
            target.x + side * 0.56 * (1 - u),
            target.top + radius + 0.38 * (1 - u) + 4 * arc * u * (1 - u),
            target.z - 0.92 * (1 - u),
        )
    q = age / bounce
    return (target.x + side * 0.22 * q, target.top + radius + arc * 1.1 * q * (1 - q), target.z + 0.5 * q)


def _sphere():
    """Low-poly unit sphere; actual triangle depth, not a screen-space sprite."""
    rings, sectors = 4, 10
    vertices = [
        (
            math.sin(math.pi * j / rings) * math.cos(math.tau * i / sectors),
            math.cos(math.pi * j / rings),
            math.sin(math.pi * j / rings) * math.sin(math.tau * i / sectors),
        )
        for j in range(rings + 1)
        for i in range(sectors)
    ]
    triangles = []
    for j in range(rings):
        for i in range(sectors):
            a, b = j * sectors + i, j * sectors + (i + 1) % sectors
            c, d = a + sectors, b + sectors
            if j:
                triangles.append((a, b, c))
            if j + 1 < rings:
                triangles.append((b, d, c))
    return tuple(vertices), tuple(triangles)


SPHERE, TRIANGLES = _sphere()


class KineticInstrumentView:
    def __init__(self, layer, settings):
        self.layer = layer
        fields(
            settings,
            {
                "track_instruments",
                "travel_seconds",
                "bounce_seconds",
                "ring_seconds",
                "arc_height",
                "max_events",
                "camera",
                "orbit_seconds",
            },
            "kinetic instrument",
        )
        self.travel = number(settings.get("travel_seconds", 0.48), "Marble travel", minimum=0.08, maximum=2)
        self.bounce = number(settings.get("bounce_seconds", 0.32), "Marble bounce", minimum=0.05, maximum=1.5)
        self.ring = number(settings.get("ring_seconds", 0.33), "Target ring", minimum=0.025, maximum=2)
        self.arc = number(settings.get("arc_height", 1.13), "Marble arc height", minimum=0.25, maximum=2.5)
        self.limit = integer(settings.get("max_events", 96), "Kinetic event budget", minimum=1, maximum=256)
        self.camera = settings.get("camera", "fixed")
        if self.camera not in ("fixed", "orbit"):
            raise ValueError("Kinetic camera must be fixed or orbit")
        if self.camera == "fixed" and "orbit_seconds" in settings:
            raise ValueError("Kinetic orbit timing requires camera: orbit")
        self.period = number(settings.get("orbit_seconds", 12), "Kinetic orbit period", minimum=3, maximum=60)
        left, top, right, bottom = layer.bounds
        if (right - left) * (bottom - top) * layer.project.output_quality.vector_scale**2 > MAX_RASTER_PIXELS:
            raise ValueError(
                "Kinetic depth buffer too large; lower vector spatial scale or use smaller bounds"
            )
        mapping = settings.get("track_instruments", {})
        if not isinstance(mapping, dict) or any(
            k not in {str(i) for i in range(128)} or v not in BANKS for k, v in mapping.items()
        ):
            raise ValueError("Kinetic track instruments map canonical track IDs to bells, strings or drums")
        self.track_map = {int(k): v for k, v in mapping.items()}
        selected = tuple(n for n in layer.timeline.notes if layer._selected(n))
        groups = {bank: sorted({n.key for n in selected if self.bank(n) == bank}) for bank in BANKS}
        count = sum(map(len, groups.values()))
        if not 1 <= count <= 64:
            raise ValueError("Kinetic instrument needs 1..64 distinct bank/pitch targets; select fewer notes")
        occupied = [bank for bank in BANKS if groups[bank]]
        self.targets = {}
        for row, bank in enumerate(occupied):
            keys = groups[bank]
            spacing = min(1.35, 8.4 / max(1, len(keys)))
            z = (row - (len(occupied) - 1) / 2) * 1.65 + 0.18
            y = {"bells": 0.02, "strings": -0.14, "drums": -0.02}[bank]
            for i, key in enumerate(keys):
                x = (i - (len(keys) - 1) / 2) * spacing
                self.targets[bank, key] = Target(bank, key, x, z, y, min(0.57, spacing * 0.42))
        self.distance = 14
        self.fitted = None
        self.frame_report = {}
        self.evidence = dict(
            backend="CPU perspective reciprocal-depth triangles",
            camera=self.camera,
            targets=count,
            banks=occupied,
            contact="each marble touches its target at the original MIDI onset; no simulation step",
            clock="continuous output seconds; source audio unchanged",
        )

    def bank(self, note):
        return self.track_map.get(note.track, "drums" if note.channel == 10 else "bells")

    def query_window(self, now):
        return now - max(self.bounce, self.ring), now + self.travel

    def _yaw(self, now):
        return math.radians(
            -17 + (15 * math.sin(math.tau * now / self.period) if self.camera == "orbit" else 0)
        )

    def draw(self, canvas, now, notes, active, sounding):
        events = [
            (n, now - n.start_seconds)
            for n in notes
            if -self.travel <= now - n.start_seconds < max(self.bounce, self.ring)
        ]
        if len(events) > self.limit:
            raise ValueError(
                "Kinetic instrument exceeds its event budget; select fewer tracks or shorten the motion"
            )
        strikes, marbles, response = [], [], {}
        for n, age in events:
            index = self.layer._indices[id(n)]
            bank = self.bank(n)
            target = self.targets[bank, n.key]
            radius = 0.10 + 0.068 * n.velocity / 127
            position = marble_path(
                target, age, self.travel, self.bounce, self.arc, radius, (-1 if index % 2 else 1)
            )
            if position is not None:
                marbles.append((position, radius, self.layer._colour(n), n, age, index))
            if 0 <= age < self.ring:
                envelope = (1 - age / self.ring) ** 2 * n.velocity / 127
                response[bank, n.key] = max(response.get((bank, n.key), 0.0), envelope)
                strikes.append(dict(note_index=index, key=n.key, bank=bank, impact_seconds=n.start_seconds))
        self.frame_report = dict(
            kinetic_output_seconds=now,
            incoming_marbles=sum(age < 0 for _, _, _, _, age, _ in marbles),
            bouncing_marbles=sum(age >= 0 for _, _, _, _, age, _ in marbles),
            visible_marble_indices=[i for _, _, _, _, _, i in marbles],
            ringing_strikes=strikes,
        )
        w, h = canvas.size
        if min(w, h) < 16:
            return
        yaw, pitch = self._yaw(now), math.radians(34)
        if self.fitted is None or self.fitted[0] != canvas.size:
            poses = (0, self.period / 4, 3 * self.period / 4) if self.camera == "orbit" else (0,)
            corners = box_corners(-4.8, 4.8, -0.85, self.arc + 0.52, -2.58, 2.49)
            sizes = [_rotate(*v, self._yaw(t), pitch) for t in poses for v in corners]
            extent_x = max(abs(x) / (self.distance - z) for x, y, z in sizes)
            extent_y = max(abs(y - 0.27) / (self.distance - z) for x, y, z in sizes)
            self.fitted = canvas.size, min(0.455 * w / extent_x, 0.49 * h / extent_y)
        focal = self.fitted[1]
        depth = array("f", [math.inf]) * (w * h)
        pixels = canvas.load()
        eye_z = math.cos(pitch) * self.distance - 0.27 * math.sin(pitch)
        eye = (
            -math.sin(yaw) * eye_z,
            math.sin(pitch) * self.distance + 0.27 * math.cos(pitch),
            math.cos(yaw) * eye_z,
        )

        def project(v):
            x, y, z = _rotate(*v, yaw, pitch)
            return _project((x, y - 0.27, z), canvas.size, focal, self.distance)

        def box(xa, xb, ya, yb, za, zb, rgb):
            f = tuple(
                face
                for face, visible in zip(
                    FACES, (eye[2] < za, eye[2] > zb, eye[0] < xa, eye[0] > xb, eye[1] < ya, eye[1] > yb)
                )
                if visible
            )
            return raster_box(
                pixels,
                depth,
                canvas.size,
                tuple(project(v) for v in box_corners(xa, xb, ya, yb, za, zb)),
                (*rgb, 255),
                f,
            )

        def round_body(x, z, y0, y1, r0, r1, rgb):
            ring = [(math.cos(math.tau * i / 14), math.sin(math.tau * i / 14)) for i in range(14)]
            bottom = [project((x + r0 * a, y0, z + r0 * b)) for a, b in ring]
            top = [project((x + r1 * a, y1, z + r1 * b)) for a, b in ring]
            centre = project((x, y1, z))
            for i, (a, b) in enumerate(ring):
                j = (i + 1) % len(ring)
                if eye[1] > y1:
                    _raster_triangle(
                        pixels,
                        depth,
                        canvas.size,
                        (centre, top[i], top[j]),
                        (*[min(255, round(c * 1.12)) for c in rgb], 255),
                    )
                a2, b2 = ring[j]
                if (eye[0] - x) * (a + a2) + (eye[2] - z) * (b + b2) <= 0:
                    continue
                light = 0.68 + max(0, 0.12 * (b + b2) - 0.08 * (a + a2))
                colour = (*[min(255, round(c * light)) for c in rgb], 255)
                _raster_triangle(pixels, depth, canvas.size, (bottom[i], bottom[j], top[i]), colour)
                _raster_triangle(pixels, depth, canvas.size, (top[i], bottom[j], top[j]), colour)

        for bank in BANKS:
            row = tuple(t for t in self.targets.values() if t.bank == bank)
            if not row:
                continue
            z = row[0].z
            x0, x1 = row[0].x - row[0].half_width, row[-1].x + row[-1].half_width
            box(x0 - 0.17, x1 + 0.17, -0.70, -0.47, z - 0.43, z + 0.43, (48, 64, 80))
            for x in (x0, x1):
                box(x - 0.083, x + 0.083, -0.83, -0.50, z - 0.18, z + 0.18, (53, 72, 91))
            for t in row:
                x, y, a = t.x, t.top, t.half_width
                energy = response.get((bank, t.key), 0.0)
                colour = tuple(round(c + (255 - c) * energy * 0.88) for c in COLOURS[bank])
                if bank == "bells":
                    box(
                        x - a * 0.40, x + a * 0.40, -0.46, y - 0.20, z - a * 0.40, z + a * 0.40, (104, 74, 52)
                    )
                    round_body(x, z, y - 0.21, y - 0.04, a * 0.9, a * 0.46, colour)
                    round_body(x, z, y - 0.045, y, a * 0.33, a * 0.37, colour)
                elif bank == "strings":
                    box(x - a, x + a, -0.46, y - 0.04, z - 0.34, z + 0.34, (37, 101, 123))
                    for d in (-0.25, 0, 0.25):
                        k = x + d * a
                        box(k - 0.012, k + 0.012, y - 0.04, y, z - 0.31, z + 0.31, colour)
                    for d in (-0.26, 0.26):
                        box(
                            x - a * 0.82,
                            x + a * 0.82,
                            y - 0.04,
                            y - 0.009,
                            z + d - 0.026,
                            z + d + 0.026,
                            (155, 210, 217),
                        )
                else:
                    round_body(x, z, -0.45, y - 0.07, a * 0.81, a * 0.83, (152, 72, 108))
                    round_body(x, z, y - 0.07, y, a * 0.89, a * 0.91, colour)
        count = 0
        for centre, radius, rgb, _, age, _ in marbles:
            verts = [project(tuple(c + radius * v for c, v in zip(centre, p))) for p in SPHERE]
            for i, j, k in TRIANGLES:
                normal = tuple((SPHERE[i][a] + SPHERE[j][a] + SPHERE[k][a]) / 3 for a in range(3))
                if sum((e - c) * n for e, c, n in zip(eye, centre, normal)) <= 0:
                    continue
                lift = max(0, 0.65 * normal[1] + 0.35 * normal[2] - 0.25 * normal[0])
                scale = 0.66 + 0.47 * lift
                if age > 0:
                    scale *= 1 - 0.35 * age / self.bounce
                clr = (*[round(min(255, c * scale + 30 * lift)) for c in rgb[:3]], 255)
                count += _raster_triangle(pixels, depth, canvas.size, (verts[i], verts[j], verts[k]), clr)
        self.frame_report["marble_pixel_writes"] = count
        if self.layer.labels:
            draw = ImageDraw.Draw(canvas)
            label(
                draw,
                (w * 0.045, h * 0.047),
                "KINETIC MIDI SCULPTURE",
                self.layer,
                min(w * 0.04, h * 0.062),
                fill="#eaf5ff",
                max_width=w * 0.78,
            )
            label(
                draw,
                (w * 0.84, h * 0.055),
                f"{now:.2f} s",
                self.layer,
                min(w * 0.027, h * 0.045),
                max_width=w * 0.12,
            )
            for i, bank in enumerate(self.evidence["banks"]):
                label(
                    draw,
                    (w * (0.045 + 0.23 * i), h * 0.902),
                    bank.upper(),
                    self.layer,
                    min(w * 0.026, h * 0.041),
                    fill=(*COLOURS[bank], 255),
                    max_width=w * 0.204,
                )

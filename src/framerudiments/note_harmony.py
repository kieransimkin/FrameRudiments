"""A true-depth triangular interval lattice over the pinned note timeline."""

from array import array
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
import math

from PIL import ImageDraw

from .io import fields, integer, number
from .note_pitch_wheel import PITCH_NAMES
from .note_spatial import FACES, MAX_RASTER_PIXELS, box_corners, raster_box
from .note_view_support import font, label
from .solid_spatial_renderers import _project, _rotate

NEW = (72, 180, 229)
COMMON = (245, 185, 84)
RELEASED = (175, 108, 206)
REST = (44, 67, 94)


@dataclass(frozen=True)
class Site:
    pitch: int
    x: float
    z: float


def pitch_classes(mask):
    return [i for i in range(12) if mask & (1 << i)]


def lattice(anchor):
    """Adjacent sites are a fifth, major third or minor third apart."""
    grid = {
        (i, j): Site((anchor + 7 * i + 4 * j) % 12, i * 1.65 + j * 0.825, j * 1.43)
        for j in range(-1, 2)
        for i in range(-2, 3)
    }
    edges = [
        (site, grid[ii, jj], interval)
        for (i, j), site in grid.items()
        for di, dj, interval in ((1, 0, 7), (0, 1, 4), (1, -1, 3))
        if (ii := i + di, jj := j + dj) in grid
    ]
    return tuple(grid.values()), tuple(edges)


class HarmonyTransitions:
    """Immutable state changes, with exact simultaneous ends and starts grouped."""

    def __init__(self, notes, gate):
        events = defaultdict(list)
        for n in notes:
            end = n.end_seconds if gate == "sounding" else n.release_seconds
            if end > n.start_seconds:
                events[n.start_seconds].append((n.key % 12, 1))
                events[end].append((n.key % 12, -1))
        counts = [0] * 12
        prior = mask = 0
        self.times, self.states = [], []
        for time, changes in sorted(events.items()):
            for key, delta in changes:
                counts[key] += delta
            mask = sum(1 << key for key, count in enumerate(counts) if count)
            if mask != prior:
                self.times.append(time)
                self.states.append((mask, prior & mask, prior & ~mask))
                prior = mask
        self.times, self.states = tuple(self.times), tuple(self.states)

    def at(self, now):
        idx = bisect_right(self.times, now) - 1
        if idx < 0:
            return None, 0, 0, 0
        return self.times[idx], *self.states[idx]


def _blend(a, b, factor):
    return tuple(round(x * (1 - factor) + y * factor) for x, y in zip(a, b))


class HarmonicLatticeView:
    def __init__(self, layer, settings):
        fields(
            settings,
            {"anchor_pitch_class", "gate", "trail_seconds", "camera", "orbit_seconds", "height_by"},
            "harmonic lattice",
        )
        self.layer = layer
        self.anchor = integer(settings.get("anchor_pitch_class", 0), "Lattice anchor", minimum=0, maximum=11)
        self.gate = settings.get("gate", "sounding")
        if self.gate not in ("sounding", "pressed"):
            raise ValueError("Harmonic gate must be sounding or pressed")
        self.trail = number(
            settings.get("trail_seconds", 0.42), "Harmony release trail", minimum=0, maximum=3
        )
        self.camera = settings.get("camera", "fixed")
        if self.camera not in ("fixed", "orbit"):
            raise ValueError("Harmonic camera must be fixed or orbit")
        if self.camera == "fixed" and "orbit_seconds" in settings:
            raise ValueError("Harmonic orbit timing requires camera: orbit")
        self.period = number(
            settings.get("orbit_seconds", 10), "Harmonic orbit period", minimum=3, maximum=60
        )
        self.height_by = settings.get("height_by", "voices")
        if self.height_by not in ("voices", "velocity", "fixed"):
            raise ValueError("Harmony height_by must be voices, velocity or fixed")
        left, top, right, bottom = layer.bounds
        if (right - left) * (bottom - top) * layer.project.output_quality.vector_scale**2 > MAX_RASTER_PIXELS:
            raise ValueError(
                "Harmonic depth buffer too large; lower vector spatial scale or use smaller bounds"
            )
        self.sites, self.edges = lattice(self.anchor)
        self.transitions = HarmonyTransitions(
            (n for n in layer.timeline.notes if layer._selected(n)), self.gate
        )
        self.frame_report = {}
        self.evidence = dict(
            geometry="finite triangular Tonnetz; octave equivalent labels repeat at boundaries",
            intervals_semitones={"fifth": 7, "major_third": 4, "minor_third": 3},
            anchor_pitch_class=self.anchor,
            classification="pitch-class set differences only; no chord name, key detection or voice assignment",
            gate=self.gate,
            camera=self.camera,
            height_by=self.height_by,
            backend="CPU perspective reciprocal-depth triangles",
        )

    def query_window(self, now):
        return now, now

    def draw(self, canvas, now, notes, active, sounding):
        change, mask, common, departed = self.transitions.at(now)
        age = now - change if change is not None else math.inf
        ghost = max(0, 1 - age / self.trail) if self.trail else 0
        # Reading the actual admitted intervals preserves octave/voice/velocity evidence.
        pitches = defaultdict(list)
        for n in sounding if self.gate == "sounding" else active:
            pitches[n.key % 12].append(n)
        sounding_sites = set(pitch_classes(mask))
        shared = set(pitch_classes(common))
        faded = set(pitch_classes(departed)) if ghost > 0 else set()
        self.frame_report = dict(
            sounding_pitch_classes=sorted(sounding_sites),
            arriving_pitch_classes=sorted(sounding_sites - shared),
            common_pitch_classes=sorted(shared),
            fading_pitch_classes=sorted(faded),
            last_change_seconds=change,
            pitch_class_voicings={str(key): sorted(n.key for n in pitches[key]) for key in sorted(pitches)},
            active_edges=sorted(
                {
                    tuple(sorted((a.pitch, b.pitch)))
                    for a, b, _ in self.edges
                    if a.pitch in sounding_sites and b.pitch in sounding_sites
                }
            ),
        )
        w, h = canvas.size
        if min(w, h) < 20:
            return
        height, styles = {}, {}
        for pc in range(12):
            if pc in sounding_sites:
                n = pitches[pc]
                strength = (
                    min(1, len(n) / 3)
                    if self.height_by == "voices"
                    else max((v.velocity for v in n), default=0) / 127
                    if self.height_by == "velocity"
                    else 0.65
                )
                height[pc] = 0.23 + 0.92 * strength
                styles[pc] = COMMON if pc in shared else NEW
            elif pc in faded:
                height[pc] = 0.075 + 0.30 * ghost
                styles[pc] = _blend(REST, RELEASED, ghost)
            else:
                height[pc] = 0.075
                styles[pc] = REST
        yaw = math.radians(
            -13 + (10 * math.sin(math.tau * now / self.period) if self.camera == "orbit" else 0)
        )
        pitch, distance = math.radians(52), 13.5
        focal = min(w * 1.22, h * 2.12)
        eye = (
            -math.sin(yaw) * math.cos(pitch) * distance,
            math.sin(pitch) * distance,
            math.cos(yaw) * math.cos(pitch) * distance,
        )
        pixels = canvas.load()
        depth = array("f", [math.inf]) * (w * h)

        def project(v):
            return _project(_rotate(*v, yaw, pitch), canvas.size, focal, distance)

        def box(x0, x1, y0, y1, z0, z1, tint):
            faces = tuple(
                f
                for f, visible in zip(
                    FACES, (eye[2] < z0, eye[2] > z1, eye[0] < x0, eye[0] > x1, eye[1] < y0, eye[1] > y1)
                )
                if visible
            )
            raster_box(
                pixels,
                depth,
                canvas.size,
                tuple(project(v) for v in box_corners(x0, x1, y0, y1, z0, z1)),
                (*tint, 255),
                faces,
            )

        def beam(a, b, ya, yb, width, tint):
            dx, dz = b.x - a.x, b.z - a.z
            length = math.hypot(dx, dz)
            ox, oz = -dz * width / length, dx * width / length
            pts = tuple(
                project((site.x + side * ox, y + level * width, site.z + side * oz))
                for side in (-1, 1)
                for level in (-1, 1)
                for site, y in ((a, ya), (b, yb))
            )
            raster_box(pixels, depth, canvas.size, pts, (*tint, 255))

        for a, b, interval in self.edges:
            rail = (36, 61, 82) if interval == 7 else (42, 52, 71)
            beam(a, b, 0.02, 0.02, 0.014, rail)
            if a.pitch in sounding_sites and b.pitch in sounding_sites:
                tint = (228, 182, 98) if a.pitch in shared and b.pitch in shared else (111, 166, 188)
                beam(a, b, height[a.pitch] - 0.025, height[b.pitch] - 0.025, 0.022, tint)
        for s in self.sites:
            y = height[s.pitch]
            box(s.x - 0.32, s.x + 0.32, -0.12, 0, s.z - 0.24, s.z + 0.24, (32, 48, 66))
            box(s.x - 0.25, s.x + 0.25, 0, y, s.z - 0.18, s.z + 0.18, styles[s.pitch])
        if self.layer.labels:
            draw = ImageDraw.Draw(canvas)
            size = min(w * 0.022, h * 0.036)
            for site in self.sites:
                x, y, _ = project((site.x, height[site.pitch] + 0.10, site.z))
                if not (0.025 * w < x < 0.975 * w and 0.13 * h < y < 0.84 * h):
                    continue
                tint = "#f8f1e3" if site.pitch in sounding_sites or site.pitch in faded else "#8ba1b8"
                draw.text(
                    (x, y),
                    PITCH_NAMES[site.pitch],
                    font=font(self.layer, size),
                    anchor="ms",
                    fill=tint,
                    stroke_width=max(1, round(size * 0.13)),
                    stroke_fill="#0c1929",
                )
            label(
                draw,
                (w * 0.04, h * 0.052),
                "HARMONIC LATTICE",
                self.layer,
                min(w * 0.045, h * 0.064),
                fill="#ecf6ff",
                max_width=w * 0.8,
            )
            for i, (caption, tint) in enumerate(
                (("ARRIVED", NEW), ("COMMON TONE", COMMON), ("RELEASED", RELEASED))
            ):
                label(
                    draw,
                    (w * (0.045 + 0.27 * i), h * 0.89),
                    caption,
                    self.layer,
                    min(w * 0.025, h * 0.045),
                    fill=(*tint, 255),
                    max_width=w * 0.25,
                )

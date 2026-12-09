"""Measure signed MIDI hit offsets against the project's existing beat clock."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math

from PIL import ImageDraw

from .io import fields, integer, number
from .note_view_support import axis, colour, ids, label, text, validate_axis, window
from .particle_timing import BeatCells, seconds_for_beat

EARLY = "#77d8fa"
LATE = "#ffa979"
ON = "#e7f9ad"


@dataclass(frozen=True)
class Reference:
    beat: float
    seconds: float


class GrooveReference:
    """Nearest in elapsed seconds; each repeat uses the same source-grid phase."""

    def __init__(self, project, subdivisions=2, swing=0, phase=0):
        if swing and (subdivisions < 2 or subdivisions % 2):
            raise ValueError("Groove swing needs an even subdivision of at least two")
        self.cells = BeatCells(dict(subdivision=subdivisions, swing=swing, phase_beats=phase))
        self.clock = project.clock
        self.start = project.start_sample / project.sample_rate
        self.end = project.end_sample / project.sample_rate
        self.span = float(project.slice_duration)
        self.repeats = project.repeats
        self.start_beat = self.clock.beat_at(self.start)
        self.end_beat = self.clock.beat_at(self.end)
        self.seconds = lru_cache(maxsize=16384)(self._seconds)

    def _seconds(self, index):
        beat = self.cells.cell(index)
        if not self.start_beat - 1e-9 <= beat <= self.end_beat + 1e-9:
            return None
        return seconds_for_beat(self.clock, beat, self.start, self.end)

    def nearest(self, output_seconds):
        # A mathematically exact repeat boundary belongs to the new cycle.
        quotient = output_seconds / self.span
        nearest = round(quotient)
        cycle = nearest if abs(nearest - quotient) < 1e-10 else math.floor(quotient)
        cycle = max(0, min(self.repeats - 1, cycle))
        clip_offset = cycle * self.span
        source = min(self.end, max(self.start, self.start + output_seconds - clip_offset))
        reference = self.nearest_source(source)
        return (
            Reference(reference.beat, clip_offset + reference.seconds - self.start)
            if reference is not None
            else None
        )

    def nearest_source(self, source):
        """Closest grid reference in true source seconds, regardless of excerpt repeats."""
        beat = self.clock.beat_at(source)
        n = math.floor((beat - self.cells.phase) / self.cells.step)
        candidates = [(t, i) for i in range(n - 2, n + 4) if (t := self.seconds(i)) is not None]
        if not candidates:
            return None
        distance = min(abs(t - source) for t, _ in candidates)
        elapsed, index = min((t, i) for t, i in candidates if abs(t - source) <= distance + 1e-10)
        return Reference(self.cells.cell(index), elapsed)


@dataclass(frozen=True)
class Lane:
    name: str
    tint: tuple


class GrooveMicroscopeView:
    def __init__(self, layer, settings):
        fields(
            settings,
            {
                "lanes",
                "group_by",
                "subdivision",
                "swing",
                "phase_beats",
                "time_mode",
                "offset_limit_ms",
                "on_time_ms",
                "match_window_ms",
                "grid_seconds",
                "label_fraction",
            },
            "groove microscope",
        )
        validate_axis(settings)
        self.layer, self.settings = layer, settings
        self.mode = settings.get("time_mode", "scroll")
        if self.mode not in ("scroll", "overview"):
            raise ValueError("Groove time_mode must be scroll or overview")
        if (
            self.mode == "overview"
            and "grid_seconds" in settings
            and float(layer.project.duration) / settings["grid_seconds"] > 2500
        ):
            raise ValueError("Groove overview grid is too dense; increase grid_seconds")
        self.subdivision = integer(
            settings.get("subdivision", 2), "Groove subdivision", minimum=1, maximum=32
        )
        self.swing = number(settings.get("swing", 0), "Groove swing", minimum=0, maximum=0.49)
        self.phase = number(settings.get("phase_beats", 0), "Groove phase", minimum=-4096, maximum=4096)
        self.limit = number(
            settings.get("offset_limit_ms", 85), "Groove visual offset scale", minimum=5, maximum=600
        )
        self.on_time = number(
            settings.get("on_time_ms", 5), "Groove on-grid tolerance", minimum=0, maximum=30
        )
        self.match = (
            number(settings["match_window_ms"], "Groove matching distance", minimum=1, maximum=1000)
            if "match_window_ms" in settings
            else None
        )
        self.reference = GrooveReference(layer.project, self.subdivision, self.swing, self.phase)
        self.selected = tuple((i, n) for i, n in enumerate(layer.timeline.notes) if layer._selected(n))
        if not self.selected:
            raise ValueError("Groove microscope needs selected MIDI hits")
        self.lanes, self.assignments = self._lanes(settings)
        self.events = {}
        for i, n in self.selected:
            target = self.reference.nearest(n.start_seconds)
            ms = (n.start_seconds - target.seconds) * 1000 if target is not None else None
            if ms is not None and self.match is not None and abs(ms) > self.match + 1e-9:
                target, ms = None, None
            verdict = (
                "unmatched"
                if ms is None
                else "early"
                if ms < -self.on_time - 1e-9
                else "late"
                if ms > self.on_time + 1e-9
                else "on_grid"
            )
            self.events[i] = (target, ms, verdict)
        self.frame_report = {}
        clock = layer.project.data["clock"]
        self.evidence = dict(
            analysis="nearest elapsed-time reference, never quantizes notes",
            clock_authority=clock["authority"],
            clock_status=clock["status"],
            subdivision=self.subdivision,
            odd_cell_swing=self.swing,
            phase_beats=self.phase,
            offset_limit_ms=self.limit,
            match_window_ms=self.match,
            lanes=[lane.name for lane in self.lanes],
            scope="each repeat uses the same source-slice grid",
        )

    def _lanes(self, settings):
        rows = settings.get("lanes")
        lanes, which = [], {}
        if "lanes" not in settings:
            group = settings.get("group_by", "key")
            if group not in ("key", "track", "channel"):
                raise ValueError("Groove group_by must be key, track or channel")
            from .note_voice_ribbons import pitch_name

            groups = defaultdict(list)
            for i, n in self.selected:
                groups[getattr(n, group)].append(i)
            if len(groups) > 16:
                raise ValueError("Groove microscope supports 1..16 MIDI lanes; filter the note layer")
            for k, (value, indices) in enumerate(sorted(groups.items())):
                name = pitch_name(value) if group == "key" else f"{group.title()} {value}"
                lanes.append(Lane(name, self.layer.palette[k % len(self.layer.palette)]))
                which.update({i: k for i in indices})
            return lanes, which
        if "group_by" in settings:
            raise ValueError("Choose groove group_by or explicit lanes, not both")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
            raise ValueError("Groove microscope supports 1..16 explicit MIDI lanes")
        for k, row in enumerate(rows):
            fields(row, {"name", "keys", "tracks", "channels", "colour"}, "groove lane")
            name = text(row.get("name"), "Groove lane name", 48)
            if name in {lane.name for lane in lanes}:
                raise ValueError("Groove lane names must be unique")
            if not any(key in row for key in ("keys", "tracks", "channels")):
                raise ValueError("A groove lane needs explicit keys, tracks or channels")
            matches = {}
            for field, attr, min_value, max_value in (
                ("keys", "key", 0, 127),
                ("tracks", "track", 0, 127),
                ("channels", "channel", 1, 16),
            ):
                if field in row:
                    matches[attr] = ids(row[field], f"Groove {field}", low=min_value, high=max_value)
            indexes = [
                i for i, n in self.selected if all(getattr(n, a) in options for a, options in matches.items())
            ]
            if not indexes or any(i in which for i in indexes):
                raise ValueError("Groove lanes must each match MIDI hits without overlapping")
            which.update({i: k for i in indexes})
            tint = (
                colour(row["colour"], "Groove lane colour")
                if "colour" in row
                else self.layer.palette[k % len(self.layer.palette)]
            )
            lanes.append(Lane(name, tint))
        if len(which) != len(self.selected):
            raise ValueError("Every selected MIDI hit must belong to one groove lane")
        return lanes, which

    def query_window(self, now):
        return window(self.layer, now, self.mode)

    def draw(self, canvas, now, notes, active, sounding):
        low, high = self.query_window(now)
        # The shared interval query also returns notes extending into the
        # window. Deliberately admit only attacks here, including zero-length taps.
        hits = [(self.layer._indices[id(n)], n) for n in notes if low <= n.start_seconds <= high]
        if len(hits) > 4096:
            raise ValueError("Groove window exceeds 4096 hits; shorten the viewport or select fewer tracks")
        public = []
        for i, n in hits:
            target, ms, verdict = self.events[i]
            public.append(
                dict(
                    note_index=i,
                    key=n.key,
                    lane=self.lanes[self.assignments[i]].name,
                    onset_seconds=n.start_seconds,
                    reference_seconds=target.seconds if target else None,
                    reference_beat=target.beat if target else None,
                    offset_ms=round(ms, 6) if ms is not None else None,
                    status=verdict,
                    display_clamped=ms is not None and abs(ms) > self.limit,
                )
            )
        self.frame_report = dict(hits=public, subdivision=self.subdivision, swing=self.swing)
        w, h = canvas.size
        if min(w, h) < 20:
            return
        draw = ImageDraw.Draw(canvas)
        left, top, right, bottom, x = axis(
            draw,
            self.layer,
            now,
            canvas.size,
            self.settings,
            mode=self.mode,
            bottom_fraction=0.81,
            fit_labels=True,
        )
        split = (bottom - top) / len(self.lanes)
        radius = max(1, min(h * 0.010, split * 0.12, w * 0.009))
        stroke = max(1, round(w * 0.0016))
        latest = {}
        for i, n in hits:
            if n.start_seconds <= now:
                latest[self.assignments[i]] = self.events[i]
        for k, lane in enumerate(self.lanes):
            y0 = top + k * split
            mid = y0 + split * 0.5
            draw.rectangle((left, y0 + 1, right, y0 + split - 1), fill=("#14263a" if k % 2 else "#192e43"))
            draw.line((left, mid, right, mid), fill="#698096", width=stroke)
            title_size = min(h * 0.042, split * 0.30, w * 0.028)
            label(
                draw,
                (w * 0.017, mid - title_size * 1.15),
                lane.name,
                self.layer,
                title_size,
                fill=lane.tint,
                max_width=left - w * 0.025,
            )
            if k in latest:
                _, ms, timing = latest[k]
                caption = "unmatched" if ms is None else "0 ms" if abs(ms) < 0.5 else f"{ms:+.0f} ms"
                tint = {"early": EARLY, "late": LATE, "on_grid": ON, "unmatched": "#e3daf1"}[timing]
                label(
                    draw,
                    (w * 0.017, mid + min(h * 0.011, split * 0.13)),
                    caption,
                    self.layer,
                    min(w * 0.018, h * 0.031, split * 0.2),
                    fill=tint,
                    max_width=left - w * 0.025,
                )
        for i, n in hits:
            target, ms, verdict = self.events[i]
            mid = top + (self.assignments[i] + 0.5) * split
            ax = x(n.start_seconds)
            dy = 0 if ms is None else max(-1, min(1, ms / self.limit)) * split * 0.38
            ay = mid + dy
            tint = {"early": EARLY, "late": LATE, "on_grid": ON, "unmatched": "#e3daf1"}[verdict]
            if target is not None:
                bx = x(target.seconds)
                # Keep actual marker on the hit timestamp, not the reference.
                clip = max(left, min(right, bx))
                draw.line((clip, mid, ax, ay), fill="#9db8cd", width=stroke)
                if left <= bx <= right:
                    draw.ellipse(
                        (bx - radius, mid - radius, bx + radius, mid + radius),
                        outline="#c0d4e2",
                        width=stroke,
                    )
            draw.ellipse((ax - radius, ay - radius, ax + radius, ay + radius), fill=tint)
            if ms is not None and abs(ms) > self.limit:
                direction = 1 if ms > 0 else -1
                draw.polygon(
                    ((ax, ay + direction * radius * 2), (ax - radius, ay), (ax + radius, ay)), fill=tint
                )
        if left <= x(now) <= right:
            draw.line((x(now), top, x(now), bottom), fill="#eaf7ff", width=stroke)
        if self.layer.labels:
            for j, (caption, tint) in enumerate((("EARLY ↑", EARLY), ("ON GRID", ON), ("LATE ↓", LATE))):
                label(
                    draw,
                    (w * (0.05 + j * 0.23), h * 0.86),
                    caption,
                    self.layer,
                    min(w * 0.023, h * 0.043),
                    fill=tint,
                )
            label(
                draw,
                (w * 0.75, h * 0.86),
                f"±{self.limit:g} ms",
                self.layer,
                min(w * 0.024, h * 0.043),
                max_width=w * 0.23,
                fill="#d2e2ee",
            )
            if self.swing:
                label(
                    draw,
                    (w * 0.05, h * 0.938),
                    f"Swing reference: {self.swing:.0%} substep delay on odd cells",
                    self.layer,
                    min(w * 0.021, h * 0.036),
                    max_width=w * 0.92,
                )
            else:
                label(
                    draw,
                    (w * 0.05, h * 0.938),
                    "Straight beat reference · circles = hits, outlines = targets",
                    self.layer,
                    min(w * 0.021, h * 0.036),
                    max_width=w * 0.92,
                )

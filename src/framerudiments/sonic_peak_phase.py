"""Causal audio-onset trails around the canonical source beat clock."""

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
import math
from statistics import median

from PIL import ImageColor, ImageDraw

from .io import fields, integer, number
from .note_groove import GrooveReference
from .note_view_support import font

MAX_VISIBLE = 128
MAX_SOURCE_HITS = 100_000
COLOURS = dict(early="#77d8fa", late="#ffa979", on_grid="#e7f9ad", unmatched="#9aaab9")


@dataclass(frozen=True, slots=True)
class Reading:
    seconds: float
    beat: float
    lane: int
    strength: float
    target_beat: float | None
    target_seconds: float | None
    offset_ms: float | None
    status: str

    def report(self, names):
        return dict(
            source_seconds=self.seconds,
            beat=self.beat,
            lane=names[self.lane],
            strength=self.strength,
            target_beat=self.target_beat,
            target_source_seconds=self.target_seconds,
            offset_ms=self.offset_ms,
            status=self.status,
        )


class PeakPhaseCompass:
    def __init__(self, project, settings, events, names):
        fields(
            settings,
            {
                "cycle_beats",
                "subdivision",
                "swing",
                "phase_beats",
                "history_beats",
                "on_time_ms",
                "match_window_ms",
                "labels",
            },
            "peak phase compass",
        )
        if not names:
            raise ValueError("Peak Phase Compass needs a named peak lane")
        if len(events) > MAX_SOURCE_HITS:
            raise ValueError("Peak Phase Compass exceeds its peak budget")
        self.project, self.clock, self.names = project, project.clock, tuple(names)
        self.cycle = integer(settings.get("cycle_beats", 1), "Compass cycle beats", minimum=1, maximum=8)
        self.subdivision = integer(
            settings.get("subdivision", 2), "Compass subdivisions", minimum=1, maximum=16
        )
        self.swing = number(settings.get("swing", 0), "Compass swing", minimum=0, maximum=0.49)
        self.phase = number(settings.get("phase_beats", 0), "Compass phase", minimum=-4096, maximum=4096)
        self.history = number(settings.get("history_beats", 8), "Compass history", minimum=0.25, maximum=64)
        self.tolerance = number(
            settings.get("on_time_ms", 8), "Compass on-grid tolerance", minimum=0, maximum=100
        )
        self.window = number(
            settings.get("match_window_ms", 160),
            "Compass matching window",
            minimum=max(1, self.tolerance),
            maximum=1000,
        )
        self.labels = settings.get("labels", bool(project.font_ref))
        if type(self.labels) is not bool or self.labels and not project.font_ref:
            raise ValueError("Compass labels need a boolean and pinned font")
        self.reference = GrooveReference(project, self.subdivision, self.swing, self.phase)
        self.rows = tuple(self._match(t, i, strength) for t, i, strength in events)
        self.times = tuple(r.seconds for r in self.rows)
        self.beats = tuple(r.beat for r in self.rows)
        self.evidence = dict(
            clock_authority=project.data["clock"]["authority"],
            clock_status=project.data["clock"]["status"],
            cycle_beats=self.cycle,
            subdivision=self.subdivision,
            swing=self.swing,
            history_beats=self.history,
            lanes=self.names,
            peaks=len(events),
            on_time_ms=self.tolerance,
            match_window_ms=self.window,
            policy="closest grid reference in source seconds inside the excerpt; never adjusts an audio peak",
        )

    def _match(self, seconds, lane, strength):
        target = self.reference.nearest_source(seconds)
        offset = (seconds - target.seconds) * 1000 if target is not None else None
        if offset is None or abs(offset) > self.window + 1e-9:
            status = "unmatched"
            target = offset = None
        else:
            status = (
                "early"
                if offset < -self.tolerance - 1e-9
                else "late"
                if offset > self.tolerance + 1e-9
                else "on_grid"
            )
        return Reading(
            seconds,
            self.clock.beat_at(seconds),
            lane,
            strength,
            target.beat if target else None,
            target.seconds if target else None,
            offset,
            status,
        )

    def at(self, now):
        beat = self.clock.beat_at(now)
        lo = bisect_left(self.beats, beat - self.history - 1e-9)
        hi = bisect_right(self.times, now + 1e-9)
        visible = self.rows[max(lo, hi - MAX_VISIBLE) : hi]
        by_lane = []
        for i, name in enumerate(self.names):
            settled = [row for row in visible if row.lane == i]
            offsets = [row.offset_ms for row in settled if row.offset_ms is not None]
            by_lane.append(
                dict(
                    name=name,
                    latest=settled[-1].report(self.names) if settled else None,
                    median_offset_ms=median(offsets) if offsets else None,
                    counts=dict(Counter(row.status for row in settled)),
                )
            )
        return dict(
            source_seconds=now,
            source_beat=beat,
            hits=[r.report(self.names) for r in visible],
            lanes=by_lane,
            omitted_hits=max(0, hi - lo - MAX_VISIBLE),
        ), visible

    def draw(self, canvas, now, palette):
        report, events = self.at(now)
        w, h = canvas.size
        if min(w, h) < 24:
            return report
        draw = ImageDraw.Draw(canvas)
        chart_width = w * (0.64 if self.labels else 1)
        unit = min(chart_width, h)
        center = chart_width / 2, h * 0.51
        radius = unit * 0.43
        line = max(1, round(unit * 0.005))

        def xy(beat, r):
            angle = math.tau * ((beat - self.phase) % self.cycle) / self.cycle - math.pi / 2
            return center[0] + r * math.cos(angle), center[1] + r * math.sin(angle)

        def label(x, y, value, size, colour, maximum):
            if not self.labels:
                return
            face = font(self, size)
            while value and draw.textlength(value, font=face) > maximum:
                value = value[:-1]
            if value:
                draw.text((x, y), value, font=face, fill=colour)

        for j in range(self.cycle * self.subdivision):
            cell = self.reference.cells.cell(j)
            big = j % self.subdivision == 0
            draw.line(
                (*xy(cell, radius * (0.87 if big else 0.95)), *xy(cell, radius)),
                fill="#b0d3e6" if big else "#42667d",
                width=line if big else 1,
            )
        spacing = radius * 0.62 / max(1, len(self.names))
        radii = [0.83 * radius - i * spacing for i in range(len(self.names))]
        for lane, r in enumerate(radii):
            color = palette[lane % len(palette)]
            draw.ellipse(
                (center[0] - r, center[1] - r, center[0] + r, center[1] + r), outline=(*color[:3], 80)
            )
        now_beat = report["source_beat"]
        draw.line((*center, *xy(now_beat, radius * 0.91)), fill=(211, 235, 248, 145), width=line)
        for hit in events:
            r = radii[hit.lane]
            opacity = max(0.17, 1 - (now_beat - hit.beat) / self.history)
            color = palette[hit.lane % len(palette)]
            xx, yy = xy(hit.beat, r)
            if hit.target_beat is not None:
                arc = (hit.beat - hit.target_beat + self.cycle / 2) % self.cycle - self.cycle / 2
                points = [xy(hit.target_beat + arc * k / 16, r) for k in range(17)]
                outline = (*ImageColor.getrgb(COLOURS[hit.status]), round(245 * opacity))
                draw.line(points, fill=outline, width=max(1, round(line * opacity)))
            dot = min(spacing * 0.38, unit * (0.009 + 0.013 * hit.strength))
            draw.ellipse(
                (xx - dot, yy - dot, xx + dot, yy + dot),
                fill=(*color[:3], round(220 * opacity)),
                outline=(*ImageColor.getrgb(COLOURS[hit.status]), round(245 * opacity)),
                width=1,
            )
        side = chart_width + w * 0.025
        max_width = w - side - w * 0.025
        label(side, h * 0.12, "PHASE COMPASS", min(h * 0.052, w * 0.035), "#edf7fe", max_width)
        label(side, h * 0.20, "Latest hit / median of trail", min(h * 0.031, w * 0.026), "#afc6d6", max_width)
        step = min(h * 0.119, h * 0.57 / max(1, len(self.names)))
        for lane, status in enumerate(report["lanes"]):
            y = h * 0.28 + step * lane
            label(
                side, y, status["name"], min(step * 0.47, w * 0.026), palette[lane % len(palette)], max_width
            )
            latest = status["latest"]
            recent = (
                "—" if latest is None or latest["offset_ms"] is None else f"{latest['offset_ms']:+.1f} ms"
            )
            mid = status["median_offset_ms"]
            mid_text = "—" if mid is None else f"{mid:+.1f} ms"
            label(
                side,
                y + step * 0.43,
                f"{recent}  /  {mid_text}",
                min(step * 0.43, w * 0.023),
                "#c9deeb" if latest is None else COLOURS[latest["status"]],
                max_width,
            )
        label(side, h * 0.90, "− early    + late", min(h * 0.032, w * 0.024), "#b5d1e5", max_width)
        return report

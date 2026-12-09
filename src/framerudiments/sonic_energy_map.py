"""Exact-cue overview of bounded, source-pinned low/mid/high analysis."""

from bisect import bisect_right
import math

from PIL import Image, ImageDraw

from .io import fields, number
from .note_view_support import font

MAX_BUCKETS = 8192
MAX_SECTIONS = 256


def section_boundaries(cues, start, end):
    """Last cue wins at the same timestamp, and an excerpt inherits its preceding cue."""
    by_time = {start: ""}
    for row in cues:
        if row["cycle"] != 0:
            continue
        when = max(start, row["source_seconds"])
        if when < end:
            by_time[when] = row["text"]
    result = sorted(by_time.items())
    if len(result) > MAX_SECTIONS:
        raise ValueError("Energy Map exceeds 256 sections")
    return result


def summarize_sections(rows, boundaries, end):
    """Time-weight the overlap; no bin shared by a boundary is double-counted."""
    out = []
    sections = [*boundaries, (end, "")]
    cursor = 0
    previous = None
    for (start, name), (stop, _) in zip(sections, sections[1:]):
        sums = [0.0] * 3
        peaks = [0.0] * 3
        while cursor < len(rows) and rows[cursor][1] <= start:
            cursor += 1
        i = cursor
        while i < len(rows) and rows[i][0] < stop:
            a, b, values = rows[i]
            overlap = min(stop, b) - max(start, a)
            if overlap > 0:
                for lane, val in enumerate(values):
                    sums[lane] += val * overlap
                    peaks[lane] = max(peaks[lane], val)
            i += 1
        average = tuple(x / (stop - start) for x in sums)
        out.append(
            dict(
                name=name,
                start_seconds=start,
                end_seconds=stop,
                mean=average,
                peak=tuple(peaks),
                delta=None if previous is None else tuple(a - b for a, b in zip(average, previous)),
            )
        )
        previous = average
    return out


class EnergyMap:
    def __init__(self, project, config, bands_at, events):
        fields(config, {"sample_seconds", "sections", "labels", "quiet_threshold"}, "section energy map")
        self.project = project
        self.start = project.start_sample / project.sample_rate
        self.stop = project.end_sample / project.sample_rate
        duration = self.stop - self.start
        requested = number(
            config.get("sample_seconds", 0.05), "Energy sample spacing", minimum=0.01, maximum=2
        )
        count = max(1, min(MAX_BUCKETS, math.ceil(duration / requested)))
        step = duration / count
        self.rows = tuple(
            (self.start + i * step, self.start + (i + 1) * step, bands_at(self.start + (i + 0.5) * step))
            for i in range(count)
        )
        self.threshold = number(
            config.get("quiet_threshold", 0.18), "Energy quiet threshold", minimum=0, maximum=1
        )
        self.labels = config.get("labels", bool(project.font_ref))
        sections = config.get("sections", True)
        if type(self.labels) is not bool or self.labels and not project.font_ref:
            raise ValueError("Energy Map labels need a boolean and a pinned project font")
        if type(sections) is not bool:
            raise ValueError("Energy Map sections must be a boolean")
        bounds = section_boundaries(project.cues if sections else (), self.start, self.stop)
        self.starts = tuple(t for t, _ in bounds)
        self.sections = summarize_sections(self.rows, bounds, self.stop)
        self.events = tuple(row for row in events if self.start <= row[0] < self.stop)
        self.evidence = dict(
            source_seconds=[self.start, self.stop],
            buckets=count,
            spacing_seconds=step,
            units="normalized saved band levels, not dB or loudness; within-band comparisons",
            cue_policy="exact source cue time; last simultaneous cue wins; current excerpt only",
            sections=self.sections,
            quiet_threshold=self.threshold,
            peak_ticks=len(self.events),
        )
        self._plate = None

    def report(self, now, current_bands):
        index = max(0, bisect_right(self.starts, now) - 1)
        return dict(
            section=self.sections[index],
            source_seconds=now,
            band_levels=tuple(current_bands),
            quieter_bands=[
                name for name, v in zip(("low", "mid", "high"), current_bands) if v < self.threshold
            ],
            display="full source excerpt overview, including upcoming sections",
        )

    def _label(self, painter, xy, value, size, tint, width):
        if self.labels:
            face = font(self, size)
            value = str(value)
            while value and painter.textlength(value, font=face) > width:
                value = value[:-1]
            if value:
                painter.text(xy, value, font=face, fill=tint)

    def _geometry(self, size):
        w, h = size
        left = w * (0.155 if self.labels else 0.045)
        right = w * 0.96
        top, bottom = h * 0.20, h * 0.73
        return left, right, top, bottom

    def _static(self, size, palette):
        plate = Image.new("RGBA", size)
        d = ImageDraw.Draw(plate)
        w, h = size
        left, right, top, bottom = self._geometry(size)
        duration = self.stop - self.start
        lane_h = (bottom - top) / 3
        width_px = max(1, int(right) - int(left))

        def x(time):
            return left + (time - self.start) * (right - left) / duration

        for lane, name in enumerate(("LOW", "MID", "HIGH")):
            tint = palette[lane]
            self._label(
                d,
                (w * 0.028, top + (lane + 0.33) * lane_h),
                name,
                min(h * 0.041, w * 0.037),
                tint,
                left - w * 0.039,
            )
            y0 = top + lane * lane_h + h * 0.011
            y1 = top + (lane + 1) * lane_h - h * 0.011
            for px in range(width_px):
                i = (px * len(self.rows)) // width_px
                j = min(len(self.rows), max(i + 1, math.ceil((px + 1) * len(self.rows) / width_px)))
                values = [row[2][lane] for row in self.rows[i:j]]
                avg, peak = sum(values) / len(values), max(values)
                baseline = tuple(round(14 + component * avg * 0.27) for component in tint[:3])
                bright = tuple(round(18 + component * (0.16 + 0.73 * peak)) for component in tint[:3])
                col = int(left) + px
                d.line((col, y0, col, y1), fill=(*baseline, min(210, tint[3])))
                d.line((col, y1 - peak * (y1 - y0), col, y1), fill=(*bright, tint[3]))
                cy = y1 - avg * (y1 - y0)
                d.point((col, cy), fill=(*tint[:3], min(tint[3], round(80 + avg * 145))))
            quiet_y = y1 - self.threshold * (y1 - y0)
            stride = max(4, round(w * 0.012))
            for px in range(int(left), int(right) - 1, stride):
                d.line((px, quiet_y, min(right, px + stride * 0.36), quiet_y), fill=(181, 210, 229, 125))
        for i, section in enumerate(self.sections):
            a, b = x(section["start_seconds"]), x(section["end_seconds"])
            if b - a >= 1:
                d.rectangle((a, h * 0.098, b, h * 0.162), fill="#24445c" if i % 2 == 0 else "#2e5067")
            if i:
                d.line((a, h * 0.098, a, bottom), fill=(199, 223, 238, 160), width=max(1, round(w * 0.0016)))
            if section["name"]:
                self._label(
                    d,
                    (a + w * 0.006, h * 0.112),
                    section["name"],
                    min(w * 0.023, h * 0.035),
                    "#edf6ff",
                    b - a - w * 0.01,
                )
        bins = {}
        for time, _, strength in self.events:
            px = round(x(time))
            bins[px] = max(bins.get(px, 0), strength)
        for px, strength in bins.items():
            d.line(
                (px, bottom + h * 0.018, px, bottom + h * (0.022 + 0.03 * strength)),
                fill=(231, 226, 168, 230),
            )
        for cell in range(6):
            time = self.start + cell * duration / 5
            stamp = f"{time:.1f}s" if duration < 20 else f"{time:.0f}s"
            px = min(right - w * 0.075, x(time))
            self._label(d, (px, h * 0.798), stamp, min(h * 0.033, w * 0.023), "#a9c2d6", w * 0.12)
        self._label(
            d, (left, h * 0.028), "SECTION ENERGY MAP", min(h * 0.05, w * 0.045), "#e6f4ff", right - left
        )
        return plate

    def draw(self, canvas, now, current_bands, palette):
        report = self.report(now, current_bands)
        w, h = canvas.size
        if min(w, h) < 25:
            return report
        if self._plate is None or self._plate.size != canvas.size:
            self._plate = self._static(canvas.size, palette)
        canvas.alpha_composite(self._plate)
        d = ImageDraw.Draw(canvas)
        left, right, top, bottom = self._geometry(canvas.size)
        px = left + (now - self.start) / (self.stop - self.start) * (right - left)
        d.line((px, top - h * 0.026, px, bottom + h * 0.015), fill="#f5fbff", width=max(1, round(w * 0.0025)))
        current = report["section"]
        values = "  ".join(f"{name} {v:.2f}" for name, v in zip(("LOW", "MID", "HIGH"), current["mean"]))
        size = min(h * 0.033, w * 0.023)
        self._label(
            d,
            (left, h * 0.875),
            f"{current['name'] or 'Section'} average  /  {values}",
            size,
            "#e2effa",
            right - left,
        )
        delta = current["delta"]
        compare = (
            "Normalized levels per band; not loudness"
            if delta is None
            else (
                "vs previous  /  "
                + "  ".join(f"{name} {v:+.2f}" for name, v in zip(("LOW", "MID", "HIGH"), delta))
            )
        )
        self._label(d, (left, h * 0.928), compare, size, "#a9c9df", right - left)
        return report

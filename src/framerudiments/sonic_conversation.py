"""Causal timing diagram for named, source-pinned onset lanes."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from PIL import ImageDraw

from .io import fields, number
from .note_view_support import font

EPSILON = 1e-9
MAX_VISIBLE = 128
MAX_GROUPS = 48
MAX_SOURCE_HITS = 100_000


@dataclass(frozen=True, slots=True)
class Cohort:
    first: float
    last: float
    closed: float
    lanes: tuple[int, ...]
    first_lane: int
    last_lane: int


def cohort_index(events, tolerance):
    """No chained grouping: each cohort's tolerance starts at its first hit."""
    groups = []
    offset = 0
    while offset < len(events):
        first, first_lane, _ = events[offset]
        last, lanes = first, set()
        stop = first + tolerance
        while offset < len(events) and events[offset][0] <= stop + EPSILON:
            last, lane, _ = events[offset]
            lanes.add(lane)
            offset += 1
        groups.append(Cohort(first, last, stop, tuple(sorted(lanes)), first_lane, lane))
    return tuple(groups)


class StemConversation:
    def __init__(self, project, settings, events, names):
        fields(
            settings,
            {"window_seconds", "together_seconds", "reply_seconds", "gap_seconds", "labels"},
            "stem conversation",
        )
        if len(names) < 2:
            raise ValueError("Stem Conversation needs at least two named peak lanes")
        if len(events) > MAX_SOURCE_HITS:
            raise ValueError(
                "Stem Conversation exceeds its peak budget; shorten the excerpt or raise peak thresholds"
            )
        self.project = project
        self.names = tuple(names)
        self.events = events
        self.times = tuple(row[0] for row in events)
        self.start = project.start_sample / project.sample_rate
        self.window = number(
            settings.get("window_seconds", 3.0), "Conversation history", minimum=0.5, maximum=12
        )
        self.together = number(
            settings.get("together_seconds", 0.045), "Conversation together window", minimum=0, maximum=0.2
        )
        self.reply = number(
            settings.get("reply_seconds", 0.75), "Conversation reply window", minimum=self.together, maximum=2
        )
        self.gap = number(
            settings.get("gap_seconds", 0.35), "Conversation gap threshold", minimum=0.04, maximum=4
        )
        self.labels = settings.get("labels", bool(project.font_ref))
        if type(self.labels) is not bool or self.labels and not project.font_ref:
            raise ValueError("Conversation labels require a boolean and a pinned project font")
        self.groups = cohort_index(events, self.together)
        self.closed = tuple(group.closed for group in self.groups)
        self.evidence = dict(
            clock="source seconds",
            lanes=self.names,
            peaks=len(events),
            window_seconds=self.window,
            together_seconds=self.together,
            reply_seconds=self.reply,
            gap_seconds=self.gap,
            policy="closed earliest-hit cohorts; reply only between adjacent disjoint lane sets; gaps count onset-free time",
        )

    def at(self, now):
        lo = max(self.start, now - self.window)
        first_event = bisect_left(self.times, lo - EPSILON)
        end_event = bisect_right(self.times, now + EPSILON)
        admitted = self.events[max(first_event, end_event - MAX_VISIBLE) : end_event]
        first_group = bisect_left(self.closed, lo - EPSILON)
        end_group = bisect_right(self.closed, now + EPSILON)
        groups = self.groups[max(first_group, end_group - MAX_GROUPS) : end_group]
        groups = tuple(row for row in groups if row.first >= lo - EPSILON)
        together, replies, gaps = [], [], []
        for group in groups:
            if len(group.lanes) > 1:
                together.append(group)
        for a, b in zip(groups, groups[1:]):
            delay = b.first - a.last
            if delay <= self.reply + EPSILON and set(a.lanes).isdisjoint(b.lanes):
                replies.append((a, b))
        # Gaps are measured directly from known hits, independently of the
        # cohort debounce. A new onset closes a shaded span without flicker.
        start_index = max(first_event, end_event - MAX_VISIBLE)
        previous = self.times[start_index - 1] if start_index else self.start
        for when, _, _ in admitted:
            if when - previous >= self.gap - EPSILON and when > lo:
                gaps.append((max(lo, previous), when))
            previous = when
        if now - previous >= self.gap - EPSILON:
            gaps.append((max(lo, previous), now))
        last_seen = self.times[end_event - 1] if end_event else None
        report = dict(
            source_seconds=now,
            history_start=lo,
            last_hit_seconds=last_seen,
            since_last_hit_seconds=None if last_seen is None else max(0.0, now - last_seen),
            visible_hits=[
                dict(source_seconds=time, lane=self.names[lane], strength=strength)
                for time, lane, strength in admitted
            ],
            together=[
                dict(start_seconds=row.first, end_seconds=row.last, lanes=[self.names[i] for i in row.lanes])
                for row in together
            ],
            replies=[
                dict(
                    from_seconds=a.last,
                    to_seconds=b.first,
                    delay_seconds=b.first - a.last,
                    from_lanes=[self.names[i] for i in a.lanes],
                    to_lanes=[self.names[i] for i in b.lanes],
                )
                for a, b in replies
            ],
            onset_free_spans=[dict(start_seconds=a, end_seconds=b) for a, b in gaps],
            omitted_hits=max(0, end_event - first_event - MAX_VISIBLE),
        )
        return report, admitted, together, replies, gaps

    def draw(self, canvas, now, palette):
        report, events, together, replies, gaps = self.at(now)
        w, h = canvas.size
        if min(w, h) < 22:
            return report
        surface = ImageDraw.Draw(canvas)
        left, right = w * (0.20 if self.labels else 0.06), w * 0.95
        top, bottom = h * 0.20, h * 0.86
        lane_height = (bottom - top) / len(self.names)
        scale = min(w, h)
        thick = max(1, round(scale * 0.006))

        def x(when):
            return right - (now - when) / self.window * (right - left)

        def y(lane):
            return top + (lane + 0.5) * lane_height

        def label(p, text, size, tint, *, max_width):
            if not self.labels:
                return
            face = font(self, size)
            while text and surface.textlength(text, font=face) > max_width:
                text = text[:-1]
            if text:
                surface.text(p, text, fill=tint, font=face)

        plot_start = max(left, x(self.start))
        for lane in range(len(self.names)):
            cy = y(lane)
            if lane % 2 == 0:
                surface.rectangle(
                    (left, cy - lane_height * 0.4, right, cy + lane_height * 0.4), fill=(18, 41, 58, 155)
                )
            surface.line((plot_start, cy, right, cy), fill=(113, 160, 181, 110), width=1)
            label(
                (w * 0.03, cy - h * 0.019),
                self.names[lane],
                min(h * 0.037, w * 0.032),
                palette[lane % len(palette)],
                max_width=left - w * 0.044,
            )
        for a, b in gaps:
            xa, xb = max(left, x(a)), min(right, x(b))
            # Keep onset endpoints visibly distinct when two gaps share one hit.
            margin = min(w * 0.005, (xb - xa) * .12)
            xa, xb = xa + margin, xb - margin
            if xb - xa < 2:
                continue
            surface.rectangle((xa, top, xb, bottom), fill=(94, 130, 160, 28))
            surface.line((xa, bottom, xb, bottom), fill=(144, 181, 205, 145), width=thick)
        for group in together:
            xx = x(group.first)
            surface.line(
                (xx, y(group.lanes[0]), xx, y(group.lanes[-1])), fill=(173, 233, 242, 200), width=thick
            )
        for a, b in replies:
            xa, xb = x(a.last), x(b.first)
            ya, yb = y(a.last_lane), y(b.first_lane)
            # Bend the handoff during the exact gap, without moving any hit dot.
            points = []
            for i in range(17):
                t = i / 16
                points.append((xa + (xb - xa) * t, ya + (yb - ya) * t * t * (3 - 2 * t)))
            tint = palette[b.first_lane % len(palette)]
            surface.line(points, fill=(*tint[:3], 165), width=thick)
        for when, lane, strength in events:
            xx, cy = x(when), y(lane)
            if not left - EPSILON <= xx <= right + EPSILON:
                continue
            tint = palette[lane % len(palette)]
            r = min(lane_height * 0.25, scale * (0.010 + 0.016 * strength))
            surface.ellipse(
                (xx - r, cy - r, xx + r, cy + r), fill=(*tint[:3], 245), outline="#f1f9ff", width=1
            )
        surface.line((right, top, right, bottom), fill="#dff6ff", width=thick)
        label(
            (left, h * 0.06), "STEM CONVERSATION", min(h * 0.047, w * 0.05), "#ddf6ff", max_width=right - left
        )
        label(
            (left, h * 0.895),
            "DOT  onset     |  together     CURVE  reply     SHADE  onset gap",
            min(h * 0.031, w * 0.023),
            "#b0c9dc",
            max_width=right - left,
        )
        stamp = f"{now:.2f}s"
        label((w * 0.82, h * 0.065), stamp, min(h * 0.035, w * 0.03), "#aad2e9", max_width=w * 0.13)
        return report

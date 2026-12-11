"""Transposition-aware motif map of one source-timed MIDI melody."""

from bisect import bisect_right
from collections import defaultdict
import math

from PIL import Image, ImageDraw

from .io import fields, integer, number
from .note_view_support import axis, label, validate_axis
from .note_voice_ribbons import pitch_name

MAX_NOTES = 4096
MAX_LINKS = 160


def find_motifs(notes, length, tolerance, max_gap, limit):
    """Cluster fixed windows by interval contour and normalized onset positions.

    Rhythm is always compared to the first signature in a cluster, not to the
    previous match. Resolve competing windows by disjoint recurrence count,
    then first source position; a note can belong to only one displayed motif.
    """
    contours = defaultdict(list)
    rhythms = {}

    def same_rhythm(a, b):
        return all(abs(x - y) <= tolerance + 1e-12 for x, y in zip(a, b))

    for start in range(len(notes) - length + 1):
        block = notes[start : start + length]
        times = tuple(n.start_seconds for n in block)
        if any(b - a > max_gap for a, b in zip(times, times[1:])):
            continue
        shape = tuple(n.key - block[0].key for n in block[1:])
        span = times[-1] - times[0]
        rhythm = tuple((t - times[0]) / span for t in times[1:-1])
        rhythms[start] = rhythm
        for representative, indices in contours[shape]:
            if same_rhythm(representative, rhythm):
                indices.append(start)
                break
        else:
            contours[shape].append((rhythm, [start]))

    def disjoint(indices, used):
        end = 0
        picked = []
        for i in indices:
            if (
                i >= end
                and not any(j in used for j in range(i, i + length))
                and (not picked or same_rhythm(rhythms[picked[0]], rhythms[i]))
            ):
                picked.append(i)
                end = i + length
        return picked

    ranked = []
    for groups in contours.values():
        for _, indices in groups:
            starts = disjoint(indices, ())
            if len(starts) >= 2:
                ranked.append((-len(starts), starts[0], indices))
    occupied, result = set(), []
    remaining = MAX_LINKS
    for _, _, indices in sorted(ranked):
        if len(result) >= limit or remaining == 0:
            break
        starts = disjoint(indices, occupied)[: remaining + 1]
        if len(starts) < 2:
            continue
        result.append(starts)
        remaining -= len(starts) - 1
        for i in starts:
            occupied.update(range(i, i + length))
    return result


class MotifMapView:
    def __init__(self, layer, settings):
        self.layer = layer
        fields(
            settings,
            {
                "length",
                "rhythm_tolerance",
                "max_gap_seconds",
                "max_families",
                "grid_seconds",
                "label_fraction",
            },
            "motif map",
        )
        validate_axis(settings)
        self.settings = settings
        self.duration = float(layer.project.duration)
        if "grid_seconds" in settings and self.duration / settings["grid_seconds"] > 2500:
            raise ValueError("Motif map grid is too dense; increase grid_seconds")
        length = integer(settings.get("length", 4), "Motif length", minimum=3, maximum=16)
        tolerance = number(
            settings.get("rhythm_tolerance", 0.025), "Motif rhythm tolerance", minimum=0, maximum=0.15
        )
        gap = number(settings.get("max_gap_seconds", 1.5), "Motif max onset gap", minimum=0.001, maximum=60)
        limit = integer(settings.get("max_families", 6), "Motif family limit", minimum=1, maximum=12)
        self.notes = tuple(n for n in layer.timeline.notes if layer._selected(n))
        if not 1 <= len(self.notes) <= MAX_NOTES:
            raise ValueError(f"Motif map needs 1..{MAX_NOTES} selected notes")
        if len({(n.track, n.channel) for n in self.notes}) != 1:
            raise ValueError("Motif map needs one MIDI track and channel; apply layer filters")
        if any(
            a.start_seconds >= b.start_seconds or a.release_seconds > b.start_seconds
            for a, b in zip(self.notes, self.notes[1:])
        ):
            raise ValueError("Motif map needs a monophonic MIDI line without overlapping keys")
        self.families = []
        self.by_note = {}
        occurrences = []
        for family, starts in enumerate(find_motifs(self.notes, length, tolerance, gap, limit)):
            tag = chr(ord("A") + family)
            origin = self.notes[starts[0]]
            rows = []
            for i in starts:
                first, last = self.notes[i], self.notes[i + length - 1]
                row = dict(
                    family=tag,
                    start_seconds=first.start_seconds,
                    last_onset_seconds=last.start_seconds,
                    end_seconds=last.release_seconds,
                    first_key=first.key,
                    semitones=first.key - origin.key,
                    reference_seconds=origin.start_seconds,
                    exemplar=i == starts[0],
                )
                rows.append(row)
                occurrences.append(row)
                self.by_note.update((j, family) for j in range(i, i + length))
            self.families.append(
                dict(
                    id=tag,
                    contour_semitones=[
                        n.key - origin.key for n in self.notes[starts[0] : starts[0] + length]
                    ],
                    occurrences=rows,
                )
            )
        self.occurrences = sorted(occurrences, key=lambda row: row["start_seconds"])
        self.starts = [row["start_seconds"] for row in self.occurrences]
        self.evidence = dict(
            families=self.families,
            length=length,
            rhythm_tolerance=tolerance,
            max_gap_seconds=gap,
            link_limit=MAX_LINKS,
            rhythm="normalized note-on positions; uniform time stretching is allowed",
            pitch="exact semitone contour; real MIDI keys and octaves displayed",
            policy="first-signature comparison; ranked disjoint windows; no note retiming or musical inference",
        )
        self.frame_report = {}
        self._plate = None

    def query_window(self, now):
        # The overview is cached independently of the playhead and compositor note query.
        return now, now

    def _static(self, size):
        w, h = size
        plate = Image.new("RGBA", size)
        draw = ImageDraw.Draw(plate)
        left, _, right, _, x = axis(
            draw, self.layer, 0, size, self.settings, mode="overview", bottom_fraction=0.9, fit_labels=True
        )
        low, high = min(n.key for n in self.notes), max(n.key for n in self.notes)
        middle = (low + high) / 2
        span = max(12, high - low + 4)

        def y(k):
            return h * (0.67 - 0.41 * (k - middle) / span)

        def caption(px, py, value, fill="#d7e5ef"):
            label(
                draw, (px, py), value, self.layer, min(h * 0.033, w * 0.025), fill=fill, max_width=right - px
            )

        for k in range(
            max(0, math.ceil((middle - span / 2) / 12) * 12), min(128, math.floor(middle + span / 2) + 1), 12
        ):
            draw.line((left, y(k), right, y(k)), fill="#344d62")
            label(
                draw,
                (w * 0.022, y(k) - h * 0.014),
                pitch_name(k),
                self.layer,
                min(h * 0.032, w * 0.026),
                max_width=left - w * 0.025,
            )
        for f, family in enumerate(self.families):
            tint = self.layer.palette[f % len(self.layer.palette)]
            rows = family["occurrences"]
            for row in reversed(rows[1:]):
                a, b = x(row["reference_seconds"]), x(row["start_seconds"])
                depth = h * (0.04 + 0.19 * min(1, (b - a) / (right - left)))
                base = h * 0.43
                draw.line(
                    [(a + (b - a) * t / 32, base - depth * math.sin(math.pi * t / 32)) for t in range(33)],
                    fill=(*tint[:3], min(170, tint[3])),
                    width=max(1, round(w * 0.002)),
                )
            previous_caption = -w
            for row in rows:
                px = x(row["start_seconds"])
                cy = y(row["first_key"])
                draw.line((px, h * 0.43, px, cy), fill=(*tint[:3], min(145, tint[3])))
                if px - previous_caption >= w * 0.085:
                    suffix = "" if row["exemplar"] else f" {row['semitones']:+d}st"
                    caption(px + w * 0.006, cy - h * 0.049, row["family"] + suffix, tint)
                    previous_caption = px

        thickness = max(1, round(h * 0.008))
        for i, n in enumerate(self.notes):
            tint = (
                self.layer.palette[self.by_note[i] % len(self.layer.palette)]
                if i in self.by_note
                else "#8899aa"
            )
            start, end = x(n.start_seconds), x(n.release_seconds)
            cy = y(n.key)
            draw.line((start, cy, end, cy), fill=tint, width=thickness)
            r = max(1, thickness * 0.64)
            draw.ellipse((start - r, cy - r, start + r, cy + r), fill=tint)
        caption(
            left,
            h * 0.935,
            "Motif map  /  same colour = same phrase" if self.families else "Motif map  /  no repeats found",
        )
        return plate, left, right

    def draw(self, canvas, now, notes, active, sounding):
        j = bisect_right(self.starts, now) - 1
        row = self.occurrences[j] if j >= 0 else None
        self.frame_report = dict(
            motif=row if row is not None and now < row["end_seconds"] else None,
            families=len(self.families),
        )
        w, h = canvas.size
        if min(w, h) < 20:
            return
        if self._plate is None or self._plate[0].size != canvas.size:
            self._plate = self._static(canvas.size)
        plate, left, right = self._plate
        canvas.alpha_composite(plate)
        x = left + now / self.duration * (right - left)
        draw = ImageDraw.Draw(canvas)
        draw.line((x, h * 0.13, x, h * 0.90), fill="#f4fbff", width=max(1, round(w * 0.002)))
        if self.frame_report["motif"] is not None:
            title = f"{row['family']}  /  " + (
                "first appearance" if row["exemplar"] else f"{row['semitones']:+d} semitones from first"
            )
            label(
                draw, (left, h * 0.128), title, self.layer, min(h * 0.042, w * 0.027), max_width=right - left
            )

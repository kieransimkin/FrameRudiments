"""Generate timing-faithful stave and guitar positions from admitted MIDI notes."""

from collections import defaultdict
from PIL import ImageDraw

from .io import fields
from .note_view_support import axis, label, validate_axis

STANDARD_TUNING = [64, 59, 55, 50, 45, 40]
SHARP = (
    (0, ""),
    (0, "#"),
    (1, ""),
    (1, "#"),
    (2, ""),
    (3, ""),
    (3, "#"),
    (4, ""),
    (4, "#"),
    (5, ""),
    (5, "#"),
    (6, ""),
)
FLAT = (
    (0, ""),
    (1, "b"),
    (1, ""),
    (2, "b"),
    (2, ""),
    (3, ""),
    (4, "b"),
    (4, ""),
    (5, "b"),
    (5, ""),
    (6, "b"),
    (6, ""),
)


def infer_positions(notes, tuning, capo, fret_count, span):
    """Bounded, deterministic beam search over active strings and recent hand position.

    Occupied strings remain unavailable until the original sounding end.
    Fractional or close onsets are not rounded into chords. No hand or
    technique is asserted; this is a suggested string/fret arrangement.
    """
    groups = defaultdict(list)
    for index, n in notes:
        candidates = tuple(
            sorted(
                (
                    (s, n.key - open_pitch - capo)
                    for s, open_pitch in enumerate(tuning, 1)
                    if 0 <= n.key - open_pitch - capo <= fret_count
                ),
                key=lambda item: (item[1], item[0]),
            )
        )
        if not candidates:
            raise ValueError(f"MIDI note {n.key} at {n.start_seconds:g}s has no string/fret in this tuning")
        groups[n.start_seconds].append((index, n, candidates))
    if not groups:
        raise ValueError("Generated tablature needs a selected pitched MIDI part")
    # Cost, per-string (end, fret), position, and persistent assignment link.
    states = [(0, (), 0, None)]
    for now, chord in sorted(groups.items()):
        if len(chord) > len(tuning):
            raise ValueError(f"Too many simultaneous MIDI notes for this guitar at {now:g}s")
        ordered = sorted(chord, key=lambda row: (len(row[2]), row[0]))
        next_states = {}
        for cost, prior, hand, history in states:
            live = {s: (end, fret) for s, end, fret in prior if end > now}
            work = [(0, live, ())]
            for index, note, candidates in ordered:
                expanded = []
                for local, occupied, assignments in work:
                    for string, fret in candidates:
                        if string in occupied:
                            continue
                        fretted = [f for _, f in occupied.values() if f] + ([fret] if fret else [])
                        if fretted and max(fretted) - min(fretted) > span:
                            continue
                        updated = {**occupied, string: (note.end_seconds, fret)}
                        distance = abs(hand - fret) if hand and fret else 0
                        expanded.append(
                            (local + fret + distance * 2, updated, (*assignments, (index, string, fret)))
                        )
                # Same onset: keep chord ordering stable and search bounded on dense imports.
                work = sorted(expanded, key=lambda row: (row[0], row[2]))[:32]
                if not work:
                    break
            for local, occupied, assignments in work:
                fretted = sorted(f for _, f in occupied.values() if f)
                position = fretted[0] if fretted else hand
                occupancy = tuple(sorted((s, end, fret) for s, (end, fret) in occupied.items() if end > now))
                key = (occupancy, position)
                candidate = (cost + local, occupancy, position, (history, assignments))
                if key not in next_states or next_states[key][0] > candidate[0]:
                    next_states[key] = candidate
        if not next_states:
            raise ValueError(
                f"No tablature assignment found at {now:g}s within the string, overlap and fret-span limits; "
                "select a guitar part, adjust tuning/span or use a manual mapping"
            )
        states = sorted(next_states.values(), key=lambda row: row[:3])[:24]
    history = states[0][3]
    result = {}
    while history is not None:
        history, assignments = history
        result.update({i: dict(string=s, fret=f, finger=None, technique="none") for i, s, f in assignments})
    return result


class MidiStaveView:
    def __init__(self, layer, settings):
        fields(settings, {"clef", "spelling", "grid_seconds", "label_fraction"}, "MIDI stave")
        validate_axis(settings)
        self.layer, self.settings = layer, settings
        self.clef = settings.get("clef", "grand")
        self.spelling = settings.get("spelling", "sharps")
        if self.clef not in ("grand", "treble", "bass") or self.spelling not in ("sharps", "flats"):
            raise ValueError("MIDI stave needs bass, treble or grand clef and sharps or flats")
        notes = [n for n in layer.timeline.notes if layer._selected(n)]
        if not notes:
            raise ValueError("MIDI stave needs a selected pitched part")
        self.frame_report = {}
        self.evidence = dict(
            clef=self.clef,
            spelling=self.spelling,
            source="generated from timed MIDI note intervals",
            layout="time-proportional pitch notation with duration tails; no metre or rhythm quantisation",
        )
        staff_limits = []
        for clef in ("bass", "treble") if self.clef == "grand" else (self.clef,):
            bottom = self._pitch(43 if clef == "bass" else 64)[0]  # G2, E4
            positions = [self._pitch(n.key)[0] for n in notes if self._clef(n.key) == clef]
            low = min([bottom - 2, *positions])
            high = max([bottom + 10, *positions])
            staff_limits.append((clef, bottom, low, high))
        self.staff_limits = tuple(staff_limits)

    def _pitch(self, key):
        scale = FLAT if self.spelling == "flats" else SHARP
        step, accidental = scale[key % 12]
        return key // 12 * 7 + step, accidental

    def _clef(self, key):
        if self.clef != "grand":
            return self.clef
        return "bass" if key < 60 else "treble"

    def query_window(self, now):
        return now - self.layer.history, now + self.layer.ahead

    def draw(self, canvas, now, notes, active, sounding):
        self.frame_report = dict(stave_clef=self.clef, keys_on_stave=sorted({n.key for n in sounding}))
        w, h = canvas.size
        if min(w, h) < 16:
            return
        draw = ImageDraw.Draw(canvas)
        left, _, right, _, x = axis(draw, self.layer, now, canvas.size, self.settings)
        positions = {}
        line_width = max(1, round(w / 630))
        for row, (clef, base, low, high) in enumerate(reversed(self.staff_limits)):
            height = h * 0.75 / len(self.staff_limits)
            top = h * 0.15 + row * height
            step = height * 0.93 / max(1, high - low)
            origin = top + height * 0.04 + high * step
            positions[clef] = (base, step, origin)
            for line in range(0, 9, 2):
                py = origin - (base + line) * step
                draw.line((left, py, right, py), fill="#6c8194", width=line_width)
            label(
                draw,
                (w * 0.012, origin - (base + 5) * step),
                clef.upper(),
                self.layer,
                min(h * 0.042, w * 0.04),
                max_width=left - w * 0.024,
            )
        sounding_ids = {id(n) for n in sounding}
        for n in notes:
            px, end = x(n.start_seconds), x(n.end_seconds)
            if end < left or px > right:
                continue
            degree, accidental = self._pitch(n.key)
            base, step, origin = positions[self._clef(n.key)]
            y = origin - degree * step
            rx, ry = min(w * 0.015, step * 1.15), min(h * 0.024, step * 0.67)
            tint = self.layer._colour(n)
            draw.line((max(left, px), y, min(right, end), y), fill=tint, width=line_width)
            if px < left:
                continue
            ledgers = range(base - 2, degree - 1, -2) if degree < base else range(base + 10, degree + 1, 2)
            for ledger in ledgers:
                py = origin - ledger * step
                draw.line(
                    (max(left, px - 1.5 * rx), py, min(right, px + 1.5 * rx), py),
                    fill="#9fb6c5",
                    width=line_width,
                )
            if accidental:
                # Accidentals encode pitch, so they remain visible without text labels.
                ax = max(0, px - rx * 2.5)
                ink = "#dceeff"
                if accidental == "#":
                    for dx in (0, rx * 0.48):
                        draw.line(
                            (ax + dx, y - step * 0.95, ax + dx, y + step * 0.82), fill=ink, width=line_width
                        )
                    for dy in (-step * 0.29, step * 0.34):
                        draw.line(
                            (ax - rx * 0.25, y + dy, ax + rx * 0.73, y + dy - step * 0.2),
                            fill=ink,
                            width=line_width,
                        )
                else:
                    draw.line((ax, y - step * 1.15, ax, y + step * 0.53), fill=ink, width=line_width)
                    draw.arc(
                        (ax - rx * 0.15, y - step * 0.19, ax + rx * 0.67, y + step * 0.59),
                        -135,
                        115,
                        fill=ink,
                        width=line_width,
                    )
            draw.ellipse(
                (px - rx, y - ry, px + rx, y + ry),
                fill=tint,
                outline="#efffff" if id(n) in sounding_ids else None,
                width=line_width,
            )
        draw.line((x(now), h * 0.13, x(now), h * 0.91), fill="#efffff", width=line_width * 2)

"""Authored, source-clocked singing, keyboard and rhythm guides (not scoring engines)."""

from PIL import ImageDraw

from .io import fields, integer, number
from .note_timeline import NoteTimeline
from .note_view_support import colour, font, ids, label, text

NOTE_NAMES = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")


def _annotations(layer, settings, field, allowed):
    """Bind note annotations to canonical occurrence indices, not just pitches."""
    rows = settings.get(field, [])
    if not isinstance(rows, list) or len(rows) > len(layer.timeline.notes):
        raise ValueError(f"{field} needs a bounded occurrence list")
    pin = settings.get("notes_sha256")
    if (rows or "notes_sha256" in settings) and (
        not isinstance(pin, str) or pin.lower() != layer.timeline.evidence["sha256"]
    ):
        raise ValueError(f"{field} notes_sha256 must match the exact target note timeline")
    result = {}
    for row in rows:
        fields(row, {"note_index", *allowed}, field)
        index = integer(row.get("note_index"), f"{field} note index", maximum=len(layer.timeline.notes) - 1)
        if index in result:
            raise ValueError(f"{field} note indices must be unique")
        result[index] = row
    return result


def _mix(rgb, scale):
    return (*rgb[:3], round(rgb[3] * scale))


class VocalGuideView:
    def __init__(self, layer, settings):
        fields(settings, {"notes_sha256", "syllables", "performance", "performance_colour"}, "vocal guide")
        self.layer = layer
        self.syllables = {}
        for index, row in _annotations(layer, settings, "syllables", {"text", "accent"}).items():
            accent = row.get("accent", False)
            if type(accent) is not bool:
                raise ValueError("Vocal accent must be a boolean")
            self.syllables[index] = (text(row.get("text"), "Vocal syllable", 48), accent)
        pitches = [n.key for n in layer.timeline.notes if layer._selected(n)]
        self.take = (
            NoteTimeline.load(layer.project, settings["performance"]) if "performance" in settings else None
        )
        self.performance_colour = colour(
            settings.get("performance_colour", "#ed9eea"), "Vocal performance colour"
        )
        if self.take is not None:
            pitches += [n.key for n in self.take.notes if layer.low <= n.key <= layer.high]
        # Stable, padded range inferred from the selected occurrences, not from the moving window.
        self.low = max(0, min(pitches, default=layer.low) - 1)
        self.high = min(127, max(pitches, default=layer.high) + 1)
        self.frame_report = {}
        self.evidence = dict(
            pitch_axis="MIDI semitones; higher pitch is higher on screen",
            time_axis="continuous output seconds",
            annotated_occurrences=len(self.syllables),
            performance_sha256=self.take.evidence["sha256"] if self.take is not None else None,
            performance="separate pinned MIDI intervals, no live singing or scoring"
            if self.take is not None
            else None,
        )

    def query_window(self, now):
        return now - self.layer.history, now + self.layer.ahead

    def draw(self, canvas, now, notes, active, sounding):
        low, high = self.query_window(now)
        take_notes = (
            tuple(n for n in self.take.window(low, now) if self.layer.low <= n.key <= self.layer.high)
            if self.take is not None
            else ()
        )
        # Reference intervals reflect the sounding end, not physical key-up.
        annotated = [
            (self.layer._indices[id(n)], self.syllables[self.layer._indices[id(n)]][0])
            for n in sounding
            if self.layer._indices[id(n)] in self.syllables
        ]
        self.frame_report = dict(
            current_syllables=[syllable for _, syllable in annotated],
            target_sounding_keys=sorted({n.key for n in sounding}),
            performance_keys=sorted({n.key for n in take_notes if n.start_seconds <= now < n.end_seconds}),
        )
        w, h = canvas.size
        if min(w, h) < 12:
            return
        draw = ImageDraw.Draw(canvas)
        left, right = w * 0.10, w * 0.978
        top, bottom = h * 0.15, h * 0.75
        step = (bottom - top) / (self.high - self.low + 1)
        stroke = max(1, round(w / 560))

        def x(t):
            return left + (t - low) / (high - low) * (right - left)

        def y(key):
            return top + (self.high - key + 0.5) * step

        label(draw, (left, h * 0.035), "VOCAL GUIDE", self.layer, h * 0.055, fill="#effbff")
        if self.take is not None:
            label(
                draw,
                (w * 0.60, h * 0.052),
                "TARGET + COMPARISON TAKE",
                self.layer,
                h * 0.031,
                fill=self.performance_colour,
                max_width=w * 0.38,
            )
        for key in range(self.low, self.high + 1):
            cy = y(key)
            if key % 12 in (0, 1, 3, 5, 6, 8, 10):
                draw.rectangle((left, cy - 0.5 * step, right, cy + 0.5 * step), fill="#13273a")
            draw.line((left, cy, right, cy), fill="#314d62" if key % 12 == 0 else "#20394e", width=stroke)
            if self.high - self.low <= 16 or key % 12 == 0:
                caption = f"{NOTE_NAMES[key % 12]}{key // 12 - 1}"
                label(
                    draw,
                    (w * 0.014, cy - min(step, h * 0.075) * 0.32),
                    caption,
                    self.layer,
                    min(step * 0.54, h * 0.032),
                    max_width=left - w * 0.024,
                )
        active_ids = {id(n) for n in sounding}
        lyrics = []
        for n in notes:
            start, end = max(left, x(n.start_seconds)), min(right, x(n.end_seconds))
            if end <= start:
                continue
            index = self.layer._indices[id(n)]
            syllable, accent = self.syllables.get(index, ("", False))
            tint = "#ffc967" if accent else self.layer._colour(n)
            cy = y(n.key)
            r = min(step * 0.30, h * 0.026)
            draw.rounded_rectangle(
                (start, cy - r, end, cy + r),
                radius=min(r, (end - start) * 0.5),
                fill=tint,
                outline="#f1ffff" if id(n) in active_ids else None,
                width=stroke,
            )
            if syllable and n.start_seconds >= low:
                lyrics.append((start, end, syllable, tint if accent else "#e4f4ff"))
        for n in take_notes:
            start, end = max(left, x(n.start_seconds)), min(right, x(min(now, n.end_seconds)))
            if end > start:
                cy = y(n.key)
                draw.line(
                    (start, cy, end, cy), fill=self.performance_colour, width=max(1, round(step * 0.15))
                )
        playhead = x(now)
        draw.line((playhead, top, playhead, bottom), fill="#f1ffff", width=stroke * 2)
        # Give syllables a dedicated non-overlapping timing row. Current text is also held below.
        previous = left
        for start, end, syllable, tint in lyrics:
            if start >= previous and end - start > w * 0.028:
                label(
                    draw,
                    (start, h * 0.79),
                    syllable,
                    self.layer,
                    h * 0.047,
                    fill=tint,
                    max_width=max(0, end - start - stroke),
                )
                previous = end
        current = " / ".join(dict.fromkeys(syllable for _, syllable in annotated))
        if current:
            label(
                draw, (left, h * 0.89), current, self.layer, h * 0.055, fill="#faffff", max_width=right - left
            )


# Normalized arrow points, facing up. Geometry remains legible without colour or a font.
ARROW = ((0, -1), (1, -0.02), (0.43, -0.02), (0.43, 0.86), (-0.43, 0.86), (-0.43, -0.02), (-1, -0.02))
ARROWS = {
    "up": ARROW,
    "right": tuple((-y, x) for x, y in ARROW),
    "down": tuple((-x, -y) for x, y in ARROW),
    "left": tuple((y, -x) for x, y in ARROW),
}


class RhythmReceptorsView:
    def __init__(self, layer, settings):
        fields(settings, {"lanes", "scroll", "flash_seconds"}, "rhythm receptors")
        self.layer = layer
        self.scroll = settings.get("scroll", "up")
        if self.scroll not in ("up", "down"):
            raise ValueError("Rhythm scroll must be up or down")
        self.flash = number(settings.get("flash_seconds", 0.12), "Rhythm flash", minimum=0.01, maximum=1)
        rows = settings.get("lanes")
        if not isinstance(rows, list) or not 2 <= len(rows) <= 8:
            raise ValueError("Rhythm receptors need 2..8 explicitly mapped lanes")
        self.lanes, self.mapping = [], {}
        for i, row in enumerate(rows):
            fields(row, {"keys", "direction", "label", "colour"}, "rhythm lane")
            direction = row.get("direction")
            if direction not in tuple(ARROWS):
                raise ValueError("Rhythm lane direction must be left, down, up or right")
            keys = ids(row.get("keys"), "Rhythm lane MIDI keys")
            if self.mapping.keys() & keys:
                raise ValueError("A rhythm key cannot map to multiple lanes")
            self.mapping.update({key: i for key in keys})
            self.lanes.append(
                (
                    direction,
                    text(row.get("label", direction.title()), "Rhythm lane label", 32),
                    colour(row["colour"], "Rhythm lane colour")
                    if "colour" in row
                    else layer.palette[i % len(layer.palette)],
                )
            )
        if any(n.key not in self.mapping for n in layer.timeline.notes if layer._selected(n)):
            raise ValueError("Every selected rhythm note needs an explicit lane")
        self.evidence = dict(
            mapping="explicit MIDI keys to directional lanes",
            scroll=self.scroll,
            flash_seconds=self.flash,
            holds="physical release; no pedal or game judgement",
        )
        self.frame_report = {}

    def query_window(self, now):
        return now - self.flash, now + self.layer.ahead

    def draw(self, canvas, now, notes, active, sounding):
        held = {self.mapping[n.key] for n in active}
        hits = {self.mapping[n.key] for n in notes if 0 <= now - n.start_seconds < self.flash}
        self.frame_report = dict(active_lanes=sorted(held), flash_lanes=sorted(hits))
        w, h = canvas.size
        if min(w, h) < 12:
            return
        draw = ImageDraw.Draw(canvas)
        left, right = w * 0.12, w * 0.88
        cw = (right - left) / len(self.lanes)
        strike, far = (h * 0.20, h * 0.91) if self.scroll == "up" else (h * 0.80, h * 0.09)
        limit = self.layer.ahead
        radius = min(cw * 0.32, h * 0.062)
        stroke = max(1, round(w / 500))

        def arrow(x, y, direction, scale, fill, outline):
            draw.polygon(
                [(x + a * scale, y + b * scale) for a, b in ARROWS[direction]],
                fill=fill,
                outline=outline,
                width=stroke,
            )

        for i, (direction, name, tint) in enumerate(self.lanes):
            x0 = left + i * cw
            draw.rectangle(
                (x0 + cw * 0.06, min(strike, far), x0 + cw * 0.94, max(strike, far)),
                fill="#152940" if i % 2 else "#1b3149",
            )
            label(
                draw,
                (x0 + cw * 0.14, h * (0.043 if self.scroll == "up" else 0.91)),
                name,
                self.layer,
                min(cw * 0.19, h * 0.045),
                max_width=cw * 0.78,
                fill=tint,
            )
        for dt in (0.25, 0.5, 0.75, 1):
            y = strike + (far - strike) * dt
            draw.line((left, y, right, y), fill="#34526b", width=stroke)
        for n in reversed(notes):
            if n.release_seconds <= now and n.start_seconds < now:
                continue
            i = self.mapping[n.key]
            direction, _, tint = self.lanes[i]
            x = left + (i + 0.5) * cw
            head = strike + (far - strike) * min(1, max(0, (n.start_seconds - now) / limit))
            tail = strike + (far - strike) * min(1, max(0, (n.release_seconds - now) / limit))
            tint = _mix(tint, 0.48 + 0.52 * n.velocity / 127)
            if head != tail:
                draw.rectangle(
                    (x - radius * 0.23, min(head, tail), x + radius * 0.23, max(head, tail)), fill=tint
                )
            if head != strike:
                arrow(x, head, direction, radius * 0.82, tint, "#12243a")
        draw.line((left, strike, right, strike), fill="#7593ac", width=stroke)
        for i, (direction, _, tint) in enumerate(self.lanes):
            arrow(
                left + (i + 0.5) * cw,
                strike,
                direction,
                radius,
                tint if i in hits or i in held else "#102035",
                "#ffffff" if i in hits else tint,
            )


class KeyboardPracticeView:
    def __init__(self, layer, settings):
        fields(settings, {"notes_sha256", "parts", "fingers"}, "keyboard practice")
        self.layer = layer
        self.parts, self.by_track = {}, {}
        rows = settings.get("parts")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 2:
            raise ValueError("Keyboard practice needs one or two explicitly assigned hands")
        for row in rows:
            fields(row, {"hand", "tracks", "colour"}, "keyboard part")
            hand = row.get("hand")
            if hand not in ("left", "right") or hand in self.parts:
                raise ValueError("Keyboard hand must be unique and left or right")
            tracks = ids(row.get("tracks"), "Keyboard hand tracks")
            if self.by_track.keys() & tracks:
                raise ValueError("A keyboard track cannot belong to both hands")
            fallback = "#58d1e2" if hand == "left" else "#ffaf6c"
            self.parts[hand] = colour(row.get("colour", fallback), "Keyboard hand colour")
            self.by_track.update({t: hand for t in tracks})
        if any(n.track not in self.by_track for n in layer.timeline.notes if layer._selected(n)):
            raise ValueError("Every selected keyboard practice note needs a hand")
        self.fingers = {
            index: integer(row.get("finger"), "Keyboard finger", minimum=1, maximum=5)
            for index, row in _annotations(layer, settings, "fingers", {"finger"}).items()
        }
        self.evidence = dict(
            hands=[
                dict(hand=k, tracks=sorted(t for t, h in self.by_track.items() if h == k)) for k in self.parts
            ],
            finger_occurrences=len(self.fingers),
            mode="fixed-time visual practice; no automatic fingering or lesson input",
        )
        self.frame_report = {}

    def query_window(self, now):
        return now, now + self.layer.ahead

    def note_colour(self, n):
        return _mix(self.parts[self.by_track[n.track]], 0.62 + 0.38 * n.velocity / 127)

    def note_label(self, draw, note, bounds):
        x0, y0, x1, y1 = bounds
        finger = self.fingers.get(self.layer._indices[id(note)])
        size = min((x1 - x0) * 0.58, (y1 - y0) * 0.72)
        if self.layer.labels and finger is not None and size >= 7:
            draw.text(
                ((x0 + x1) * 0.5, (y0 + y1) * 0.5),
                str(finger),
                anchor="mm",
                font=font(self.layer, size),
                fill="#071a2a",
            )

    def draw(self, canvas, now, notes, active, sounding):
        self.frame_report = dict(
            hands={
                hand: sorted({n.key for n in active if self.by_track[n.track] == hand}) for hand in self.parts
            },
            active_fingers=[
                dict(key=n.key, hand=self.by_track[n.track], finger=self.fingers[self.layer._indices[id(n)]])
                for n in active
                if self.layer._indices[id(n)] in self.fingers
            ],
        )
        self.layer._piano(canvas, now, notes, active, coach=self)
        w, h = canvas.size
        draw = ImageDraw.Draw(canvas)
        for i, hand in enumerate(k for k in ("left", "right") if k in self.parts):
            x = w * (0.025 + 0.29 * i)
            label(
                draw,
                (x, h * 0.025),
                f"{hand.upper()} HAND",
                self.layer,
                h * 0.042,
                fill=self.parts[hand],
                max_width=w * 0.26,
            )

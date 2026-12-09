"""Exact-pitch ribbons for supplied monophonic MIDI voices."""

from collections import defaultdict
from dataclasses import dataclass
import math

from PIL import ImageDraw

from .io import fields, number
from .note_pitch_wheel import PITCH_NAMES
from .note_view_support import axis, colour, ids, label, text, validate_axis, window


@dataclass(frozen=True)
class Voice:
    name: str
    tint: tuple
    indices: tuple


def pitch_name(key):
    return f"{PITCH_NAMES[key % 12]}{key // 12 - 1}"


def _tint(rgb, alpha):
    return (*rgb[:3], round(rgb[3] * alpha))


def _selectors(row, note_count):
    return (
        ids(row["tracks"], "Ribbon tracks") if "tracks" in row else None,
        ids(row["channels"], "Ribbon channels", low=1, high=16) if "channels" in row else None,
        ids(row["note_indices"], "Ribbon note indices", high=note_count - 1)
        if "note_indices" in row
        else None,
    )


class VoiceRibbonsView:
    def __init__(self, layer, settings):
        self.layer = layer
        fields(
            settings,
            {
                "voices",
                "notes_sha256",
                "gate",
                "time_mode",
                "join_gap_seconds",
                "mark_motion",
                "grid_seconds",
                "label_fraction",
            },
            "voice ribbons",
        )
        validate_axis(settings)
        self.settings = settings
        self.gate = settings.get("gate", "pressed")
        if self.gate not in ("pressed", "sounding"):
            raise ValueError("Ribbon gate must be pressed or sounding")
        self.mode = settings.get("time_mode", "scroll")
        if self.mode not in ("scroll", "overview"):
            raise ValueError("Ribbon time_mode must be scroll or overview")
        if (
            self.mode == "overview"
            and "grid_seconds" in settings
            and float(layer.project.duration) / settings["grid_seconds"] > 2500
        ):
            raise ValueError("Overview ribbon grid is too dense; increase grid_seconds")
        self.join_gap = number(settings.get("join_gap_seconds", 0), "Ribbon join gap", minimum=0, maximum=0.6)
        self.mark_motion = settings.get("mark_motion", True)
        if type(self.mark_motion) is not bool:
            raise ValueError("Ribbon mark_motion must be a boolean")
        self.notes = layer.timeline.notes
        self.admitted = tuple(
            i for i, n in enumerate(self.notes) if layer._selected(n) and self.end(n) > n.start_seconds
        )
        if not self.admitted:
            raise ValueError("Voice ribbons need notes with positive duration in the selected gate")
        self.voices = self._voices(settings)
        self.index_to_voice = {}
        self.previous = {}
        for voice in self.voices:
            prior = None
            for i in voice.indices:
                n = self.notes[i]
                if prior is not None:
                    end = self.end(self.notes[prior])
                    if n.start_seconds < end:
                        raise ValueError(
                            f"Ribbon voice {voice.name!r} overlaps at {n.start_seconds:g}s; split the voices explicitly"
                        )
                    self.previous[i] = prior
                self.index_to_voice[i] = voice
                prior = i
        pitches = [self.notes[i].key for i in self.admitted]
        low, high = min(pitches), max(pitches)
        centre = (low + high) / 2
        stretch = max(5, (high - low) / 2 + 2)
        self.pitch_bottom, self.pitch_top = centre - stretch, centre + stretch
        self.frame_report = {}
        self.evidence = dict(
            voices=[dict(name=v.name, notes=len(v.indices)) for v in self.voices],
            voice_identity="authored selectors" if "voices" in settings else "MIDI track and channel",
            gate=self.gate,
            time_mode=self.mode,
            pitch="actual MIDI key, including octave",
            edges="touching note intervals join at the exact transition time; rests remain empty",
            motion="changes within supplied voices only, not inferred counterpoint or pitch bends",
        )

    def end(self, n):
        return n.release_seconds if self.gate == "pressed" else n.end_seconds

    def _voices(self, settings):
        rows = settings.get("voices")
        if rows is None and "voices" not in settings:
            named = defaultdict(list)
            for i in self.admitted:
                n = self.notes[i]
                named[n.track, n.channel].append(i)
            if len(named) > 16:
                raise ValueError("Voice ribbons support 1..16 voices; apply layer track/channel filters")
            names = self.layer.timeline.data["provenance"].get("track_names", {})
            names = names if isinstance(names, dict) else {}
            result = []
            for j, ((track, channel), indices) in enumerate(sorted(named.items())):
                raw = names.get(str(track))
                name = (
                    f"{raw[:29]} / ch {channel}"
                    if isinstance(raw, str) and raw.strip() and raw.isprintable()
                    else f"Track {track} / ch {channel}"
                )
                result.append(Voice(name, self.layer.palette[j % len(self.layer.palette)], tuple(indices)))
            return result
        if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
            raise ValueError("Voice ribbons support 1..16 explicitly declared voices")
        assigned = set()
        names = set()
        voices = []
        for j, row in enumerate(rows):
            fields(row, {"name", "tracks", "channels", "note_indices", "colour"}, "ribbon voice")
            name = text(row.get("name"), "Ribbon voice name", 48)
            if name in names:
                raise ValueError("Ribbon voice names must be unique")
            names.add(name)
            tracks, channels, indices = _selectors(row, len(self.notes))
            if tracks is None and channels is None and indices is None:
                raise ValueError("Every explicit ribbon needs a track, channel or note-index selector")
            if indices is not None and settings.get("notes_sha256") != self.layer.timeline.evidence["sha256"]:
                raise ValueError("Ribbon note_indices must bind the exact timeline via notes_sha256")
            matched = tuple(
                i
                for i in self.admitted
                if (tracks is None or self.notes[i].track in tracks)
                and (channels is None or self.notes[i].channel in channels)
                and (indices is None or i in indices)
            )
            if not matched or indices is not None and set(matched) != indices:
                raise ValueError(
                    f"Ribbon voice {name!r} names no notes or indexes excluded by its filters/gate"
                )
            if assigned.intersection(matched):
                raise ValueError("Each selected note can belong to only one ribbon voice")
            assigned.update(matched)
            tint = (
                colour(row["colour"], "Ribbon voice colour")
                if "colour" in row
                else self.layer.palette[j % len(self.layer.palette)]
            )
            voices.append(Voice(name, tint, matched))
        if len(assigned) != len(self.admitted):
            raise ValueError("Every selected positive-duration note must belong to an explicit ribbon")
        return voices

    def query_window(self, now):
        return window(self.layer, now, self.mode)

    def draw(self, canvas, now, notes, active, sounding):
        relevant = [
            (self.layer._indices[id(n)], n)
            for n in notes
            if self.layer._indices[id(n)] in self.index_to_voice
        ]
        current = {i: n for i, n in relevant if n.start_seconds <= now < self.end(n)}
        self.frame_report = dict(
            voices=[
                dict(
                    name=v.name,
                    active_keys=[n.key for i, n in current.items() if self.index_to_voice[i] is v],
                    movements=[
                        self._movement(i, n)
                        for i, n in current.items()
                        if i in self.previous and self.index_to_voice[i] is v
                    ],
                )
                for v in self.voices
            ]
        )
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
        label(
            draw,
            (w * 0.018, h * 0.039),
            "PITCH",
            self.layer,
            min(w * 0.024, h * 0.039),
            max_width=left - w * 0.022,
        )
        lo, hi = self.query_window(now)
        grid = range(math.ceil(self.pitch_bottom), math.floor(self.pitch_top) + 1)
        pitch_span = self.pitch_top - self.pitch_bottom
        step = (bottom - top) / pitch_span

        def y(k):
            return bottom - (k - self.pitch_bottom) * step

        for k in grid:
            if not 0 <= k <= 127:
                continue
            if k % 12 in (1, 3, 6, 8, 10):
                draw.rectangle((left, y(k) - step * 0.5, right, y(k) + step * 0.5), fill="#112237")
            if k % 12 == 0:
                draw.line((left, y(k), right, y(k)), fill="#39566e", width=max(1, round(w * 0.001)))
                label(
                    draw,
                    (w * 0.018, y(k) - step * 0.22),
                    pitch_name(k),
                    self.layer,
                    min(w * 0.024, h * 0.037),
                    max_width=left - w * 0.025,
                )
        active_ids = set(current)
        # Draw joins before ribbons. A true rest stays unfilled; an optional dashed edge reflects only the relationship.
        for i, n in relevant:
            if i not in self.previous or not lo <= n.start_seconds <= hi:
                continue
            p = self.notes[self.previous[i]]
            if p.key == n.key:
                continue
            end = self.end(p)
            gap = n.start_seconds - end
            if gap > self.join_gap:
                continue
            a, b = max(left, x(end)), x(n.start_seconds)
            y0, y1 = y(p.key), y(n.key)
            tint = self.index_to_voice[i].tint
            width_px = max(1, round(w * 0.0038))
            if gap:
                # Parameterize the entire guide, including pre-window part, then clip its visible dashes.
                aa = x(end)
                for dash in range(0, 10, 2):
                    f0, f1 = dash / 10, (dash + 1) / 10
                    if aa + (b - aa) * f1 < left:
                        continue
                    f0 = max(f0, (left - aa) / (b - aa))
                    draw.line(
                        (aa + (b - aa) * f0, y0 + (y1 - y0) * f0, aa + (b - aa) * f1, y0 + (y1 - y0) * f1),
                        fill=_tint(tint, 0.62),
                        width=width_px,
                    )
            else:
                draw.line((a, y0, b, y1), fill=_tint(tint, 0.89), width=width_px)
            if self.mark_motion:
                radius = max(1, round(w * 0.005))
                sign = 1 if y1 > y0 else -1
                draw.polygon(
                    [(b, y1), (b - radius, y1 - sign * radius * 2), (b + radius, y1 - sign * radius * 2)],
                    fill=tint,
                )
        for i, n in relevant:
            start, end = max(left, x(n.start_seconds)), min(right, x(self.end(n)))
            if not start < end:
                continue
            cy = y(n.key)
            tint = self.index_to_voice[i].tint
            radius = min(step * 0.34, h * 0.018) * (0.65 + 0.35 * n.velocity / 127)
            fill = _tint(tint, 0.89 if i in active_ids else 0.58)
            draw.rectangle((start, cy - radius, end, cy + radius), fill=fill)
            draw.line(
                (start, cy - radius, end, cy - radius), fill=_tint(tint, 1), width=max(1, round(w * 0.0017))
            )
        needle = x(now)
        draw.line((needle, top, needle, bottom), fill="#ebf9ff", width=max(1, round(w * 0.002)))
        if self.layer.labels:
            cols = min(4, len(self.voices))
            for j, voice in enumerate(self.voices):
                u = w * (0.044 + (j % cols) * (0.92 / cols))
                row = j // cols
                v = h * (0.845 + 0.036 * row)
                if v > h * 0.976:
                    continue
                draw.line(
                    (u, v + h * 0.012, u + w * 0.018, v + h * 0.012),
                    fill=voice.tint,
                    width=max(1, round(w * 0.003)),
                )
                label(
                    draw,
                    (u + w * 0.026, v),
                    voice.name,
                    self.layer,
                    min(w * 0.024, h * 0.032),
                    fill="#e6eef6",
                    max_width=w * (0.92 / cols - 0.034),
                )

    def _movement(self, i, n):
        p = self.notes[self.previous[i]]
        return dict(
            from_key=p.key,
            to_key=n.key,
            semitones=n.key - p.key,
            seconds=n.start_seconds,
            gap_seconds=n.start_seconds - self.end(p),
        )

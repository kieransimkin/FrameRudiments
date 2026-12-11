"""Property-wise source-time style ramps scoped to the current artwork impact."""

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from .io import fields, number
from .particle_timing import EPSILON
from .timeline import parse_cue, parse_lrc


@dataclass(frozen=True, slots=True)
class StyleKey:
    seconds: float
    name: str
    target: object
    duration: float
    unit: str
    easing: str
    end_name: str | None = None
    end_seconds: float | None = None

    def progress(self, now, clock):
        if not self.duration or (self.end_seconds is not None and now + EPSILON >= self.end_seconds):
            return 1.
        span = now - self.seconds
        if self.unit == "beats":
            span = clock.beat_at(now) - clock.beat_at(self.seconds)
        return min(1., max(0., span / self.duration))


def pinned_style_events(project):
    ref = project.data.get("cues")
    if ref is None:
        raise ValueError("Cue look style_cues requires a pinned project cue file")
    ref = project.ref(ref)
    path = ref["path"]
    entries = parse_cue(path) if Path(path).suffix.lower() == ".cue" else parse_lrc(path, lyrics=False)
    return ref, tuple(sorted(entries, key=lambda entry: (entry.source_seconds, entry.order)))


def _mix(start, stop, u):
    if not u:
        return start
    if u == 1.:
        return stop
    if isinstance(stop, tuple):
        return tuple(tuple(round(x + (y-x)*u) for x, y in zip(a, b, strict=True))
                     for a, b in zip(start, stop, strict=True))
    return start + (stop-start)*u


class StyleCues:
    def __init__(self, clock, entries, rules, controls, palette_size, parse_palette):
        if not isinstance(rules, dict) or not rules:
            raise ValueError("Cue look style_cues needs an object with named instructions")
        authored = {}
        for entry in entries:
            authored.setdefault(entry.text, []).append(entry.source_seconds)
        specs = {}
        for name, row in rules.items():
            if name not in authored:
                raise ValueError(f"Cue look style cue {name!r} must exist in the pinned cue file")
            fields(row, {"palette", "transition_seconds", "transition_beats", "easing",
                         "end_cue", "transition_clock", *controls},
                   "cue look style cue")
            spans = {"transition_seconds", "transition_beats"} & row.keys()
            end_name = row.get("end_cue")
            if "end_cue" in row:
                if not isinstance(end_name, str) or not end_name or end_name not in authored:
                    raise ValueError("Style ramp end_cue must name a cue in the pinned cue file")
                if spans:
                    raise ValueError("Choose end_cue or a fixed style transition, not both")
                unit = row.get("transition_clock", "beats")
                if unit not in ("beats", "seconds"):
                    raise ValueError("Style ramp transition_clock must be beats or seconds")
                span = 0  # Resolved from the matched pair below.
            else:
                if "transition_clock" in row:
                    raise ValueError("Style ramp transition_clock requires end_cue")
                if len(spans) > 1:
                    raise ValueError("Choose transition_seconds or transition_beats for each style cue")
                unit = "beats" if "transition_beats" in row else "seconds"
                span = number(row.get(f"transition_{unit}", 0), "Style cue transition", minimum=0)
            easing = row.get("easing", "smoothstep")
            if easing not in ("linear", "smoothstep"):
                raise ValueError("Style cue easing must be linear or smoothstep")
            targets = {k: number(row[k], f"Style cue {k}", minimum=0, maximum=1)
                       for k in controls if k in row}
            if "palette" in row:
                targets["palette"] = parse_palette(row["palette"], "Style cue palette")
                if len(targets["palette"]) != palette_size:
                    raise ValueError("Style cue palettes must keep the cue look's number of colours")
            if not targets:
                raise ValueError("Each style cue must change a palette or an artwork control")
            specs[name] = (targets, span, unit, easing, end_name)

        self.clock = clock
        keys = {}
        for cue in entries:
            if cue.text in specs:
                targets, span, unit, easing, end_name = specs[cue.text]
                end = None
                if end_name is not None:
                    candidates = authored[end_name]
                    index = bisect_right(candidates, cue.source_seconds + EPSILON)
                    if index == len(candidates):
                        continue  # No later target anywhere in the authored file.
                    end = candidates[index]
                    span = (clock.beat_at(end) - clock.beat_at(cue.source_seconds)
                            if unit == "beats" else end - cue.source_seconds)
                for prop, target in targets.items():
                    key = StyleKey(cue.source_seconds, cue.text, target, span, unit, easing, end_name, end)
                    keys.setdefault(prop, []).append(key)
        self.tracks = {prop: ([k.seconds for k in values], values) for prop, values in keys.items()}

    def landmarks(self, impact, end):
        """List start markers and any authored finish markers for an activation."""
        for prop, (times, keys) in self.tracks.items():
            start = bisect_right(times, impact + EPSILON)
            stop = bisect_right(times, end - EPSILON)
            for key in keys[start:stop]:
                eligible = key.end_seconds is None or key.end_seconds < end - EPSILON
                yield "style_start", prop, key, key.seconds, eligible
                if key.end_seconds is not None:
                    yield "style_end", prop, key, key.end_seconds, eligible

    def at(self, impact, end, now, base_at):
        """Rebuild from the current impact, with a separate live ramp per property."""
        updates, readings = {}, {}
        for prop, (times, keys) in self.tracks.items():
            start = bisect_right(times, impact + EPSILON)
            stop = bisect_right(times, now + EPSILON)
            if start >= stop:
                continue
            # Never start a cue-paired ramp whose target belongs to a later
            # activation or falls on the frame that removes this look.
            keys = [keys[i] for i in range(start, stop)
                    if keys[i].end_seconds is None or keys[i].end_seconds < end - EPSILON]
            if not keys:
                continue

            def progress_value(key, old, second):
                u = key.progress(second, self.clock)
                f = u*u*(3-2*u) if key.easing == "smoothstep" else u
                return _mix(old, key.target, f), u

            # The latest completed transition replaces all earlier history for
            # this property. Only replay contiguous, interrupted ramps.
            head = len(keys) - 1
            while head and keys[head-1].progress(keys[head].seconds, self.clock) < 1.:
                head -= 1
            previous = keys[head-1].target if head else base_at(prop, keys[head].seconds)
            for index in range(head, len(keys)-1):
                previous, _ = progress_value(keys[index], previous, keys[index+1].seconds)
            latest = keys[-1]
            updates[prop], progress = progress_value(latest, previous, now)
            readings[prop] = dict(name=latest.name, source_seconds=latest.seconds,
                                  progress=progress, unit=latest.unit, easing=latest.easing)
            if latest.end_name is not None:
                readings[prop].update(end_cue=latest.end_name, end_source_seconds=latest.end_seconds)
        return updates, readings

"""Bounded beat/cue sections that automate an existing procedural node."""
from bisect import bisect_right
from dataclasses import dataclass

from .io import fields, integer, number

MAX_SECTIONS = 24
MAX_WINDOWS = 4096
MAX_PROPERTIES = 32


@dataclass(frozen=True, slots=True)
class Section:
    beats: tuple | None
    cues: tuple
    until: tuple
    duration: float | None
    offset: float
    fade_in: float
    fade_out: float
    easing: str
    switch_at: float
    priority: int
    values: tuple

    def weight(self, beat, start, end):
        progress = 1.
        if self.fade_in:
            progress = min(progress, (beat - start) / self.fade_in)
        if self.fade_out:
            progress = min(progress, (end - beat) / self.fade_out)
        return progress * progress * (3 - 2 * progress) if self.easing == "smoothstep" else progress


def parse_sections(rows, config, *, owns_generation):
    from .cellular_automata import AUTOMATA
    from .effect_graph_fields import FIELD_ENUMS, field_control_apply
    from .field_choreography import _beat, _labels

    if not isinstance(rows, list) or len(rows) > MAX_SECTIONS:
        raise ValueError("field choreography supports at most 24 sections")
    result = []
    for row in rows:
        fields(row, {"beats", "cue_labels", "until_cue_labels", "duration_beats", "offset_beats",
                     "fade_in_beats", "fade_out_beats", "easing", "switch_at", "priority", "values"},
               "field section")
        if ("beats" in row) == ("cue_labels" in row):
            raise ValueError("field section requires exactly one of beats or cue_labels")
        beats, cues, until, duration, offset = None, (), (), None, 0.
        if "beats" in row:
            if set(row) & {"until_cue_labels", "duration_beats", "offset_beats"}:
                raise ValueError("field section uses cue-only timing options with explicit beats")
            raw = row["beats"]
            if not isinstance(raw, list) or len(raw) != 2:
                raise ValueError("field section beats must be [start, end]")
            beats = tuple(map(_beat, raw))
            if beats[1] <= beats[0]:
                raise ValueError("field section end beat must follow its start")
        else:
            cues = _labels(row["cue_labels"])
            if ("duration_beats" in row) == ("until_cue_labels" in row):
                raise ValueError("cue section needs duration_beats or until_cue_labels")
            if "duration_beats" in row:
                duration = number(row["duration_beats"], "field section duration", minimum=1/64, maximum=4096)
            else:
                until = _labels(row["until_cue_labels"])
            offset = number(row.get("offset_beats", 0), "field section offset", minimum=-32, maximum=32)
        fade_in = number(row.get("fade_in_beats", 0), "field section fade in", minimum=0, maximum=128)
        fade_out = number(row.get("fade_out_beats", 0), "field section fade out", minimum=0, maximum=128)
        switch_at = number(row.get("switch_at", .5), "field section switch threshold", minimum=.01, maximum=1)
        easing = row.get("easing", "smoothstep")
        if easing not in ("linear", "smoothstep"):
            raise ValueError("field section easing must be linear or smoothstep")
        values = row.get("values")
        if not isinstance(values, dict) or not 1 <= len(values) <= MAX_PROPERTIES:
            raise ValueError("field section needs 1–32 property values")
        pairs = []
        for name, value in values.items():
            if owns_generation and name == "field_ca_generation":
                raise ValueError("the field automaton clock owns field_ca_generation")
            if owns_generation and name == "field_type" and (not isinstance(value, str)
                    or AUTOMATA.get(value) != AUTOMATA[config["field_type"]]):
                raise ValueError("field section cannot change a clocked lattice's dimensionality")
            if name == "opacity":
                number(value, "field section opacity", minimum=0, maximum=1)
            else:
                field_control_apply(config, name, value)
            pairs.append((name, value, name in FIELD_ENUMS))
        priority = integer(row.get("priority", 0), "field section priority", minimum=-128, maximum=128)
        result.append(Section(beats, cues, until, duration, offset, fade_in, fade_out, easing, switch_at,
                              priority, tuple(pairs)))
    # Stable sort: later authored rows at the same priority blend last.
    return tuple(sorted(result, key=lambda item: item.priority))


@dataclass(frozen=True, slots=True)
class Lane:
    definition: Section
    starts: tuple
    ends: tuple

    def weight(self, beat):
        index = bisect_right(self.starts, beat) - 1
        if index < 0 or beat >= self.ends[index]:
            return 0.
        return self.definition.weight(beat, self.starts[index], self.ends[index])


def compile_sections(sections, cue_beats, excerpt, budget):
    lanes = []
    for section in sections:
        pairs = []
        if section.beats:
            pairs.append(section.beats)
        elif excerpt is not None:
            lo, hi, repeats = excerpt
            starts = cue_beats(section.cues)
            ends = cue_beats(section.until) if section.until else ()
            for cue in starts:
                local_start = cue + section.offset
                if section.duration is not None:
                    end = min(hi, local_start + section.duration)
                else:
                    pos = bisect_right(ends, cue)
                    end = ends[pos] if pos < len(ends) else hi
                start = max(lo, local_start)
                if start < end:
                    pairs.append((start, end))
        repeat_count = excerpt[2] if section.cues and excerpt is not None else 1
        budget["section_windows"] = budget.get("section_windows", 0) + len(pairs) * repeat_count
        if budget["section_windows"] > MAX_WINDOWS:
            raise ValueError("field choreography exceeds 4096 section windows across the graph")
        if not pairs:
            continue
        pairs.sort()
        span = excerpt[1] - excerpt[0] if excerpt is not None else 0.
        expanded = [(start + i * span, end + i * span) for i in range(repeat_count) for start, end in pairs]
        # A new occurrence supersedes the outgoing one in this same lane.
        lanes.append(Lane(section, tuple(start for start, _ in expanded), tuple(end for _, end in expanded)))
    return tuple(lanes)

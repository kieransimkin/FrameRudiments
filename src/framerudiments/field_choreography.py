"""Beat-grid choreography for procedural fields; no independent audio clock."""
from bisect import bisect_right
from dataclasses import dataclass
from math import ceil, floor

from .field_sections import compile_sections, parse_sections
from .fractal_camera import CameraTimeline

from .io import fields, integer, number
from .particle_timing import EPSILON, MAX_SIGNAL_SAMPLES, BeatCells, SignalSchedule

MAX_TRACKS = 32
MAX_INPUTS = 16
MAX_RULE_CHANGES = 24
MAX_CELLS = 4096
MAX_SCHEDULED_CELLS = 131_072
MAX_RESTARTS = 4096
MAX_TRIGGER_EVENTS = 131_072
MAX_RULE_WRITES = 32_768


def _beat(value):
    return number(value, "field choreography beat", minimum=-1_000_000, maximum=1_000_000)


def _beats(values):
    if not isinstance(values, list) or not 1 <= len(values) <= 512:
        raise ValueError("field choreography needs 1–512 explicit beats")
    return tuple(sorted(set(map(_beat, values))))


def _labels(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= 32
            or any(not isinstance(label, str) or not 1 <= len(label) <= 128 for label in values)):
        raise ValueError("field choreography needs 1–32 nonempty cue label patterns")
    return tuple(values)


@dataclass(frozen=True, slots=True)
class Track:
    origin: float
    period: float
    points: tuple
    phases: tuple
    interpolation: str
    playback: str
    swing: float
    accents: tuple

    def sample(self, beat):
        position = (beat - self.origin) / self.period
        cycle = floor(position)
        phase = position - cycle
        if phase >= 1 - EPSILON:
            phase, cycle = 0., cycle + 1
        # Swing delays the midpoint of a traversal but preserves its ends.
        mid = (1 + self.swing) / 2
        if self.swing:
            phase = .5 * phase / mid if phase <= mid else .5 + .5 * (phase - mid) / (1 - mid)
        if self.playback == "ping_pong" and cycle % 2:
            phase = 1 - phase
        if phase == 1:
            value = self.points[-1][1]
        else:
            index = min(len(self.points) - 2, bisect_right(self.phases, phase) - 1)
            start, value = self.points[index]
            if self.interpolation != "step":
                end, next_value = self.points[index + 1]
                u = (phase - start) / (end - start)
                if self.interpolation == "smoothstep":
                    u = u * u * (3 - 2 * u)
                value += (next_value - value) * u
        if self.accents != (1.,):
            base = self.points[0][1]
            value = base + self.accents[cycle % len(self.accents)] * (value - base)
        return value


@dataclass(frozen=True, slots=True)
class Lattice:
    origin: float
    step: float
    steps: int
    loop: bool
    swing: float

    def boundary(self, cycle, tick):
        elapsed = cycle * self.steps + tick
        return self.origin + self.step * (elapsed + (self.swing if tick % 2 else 0))

    def position(self, beat, *, snap=False):
        elapsed = (beat - self.origin) / self.step
        if snap and elapsed < -EPSILON:
            return None
        if not self.swing:
            pos = max(0, ceil(elapsed - EPSILON) if snap else floor(elapsed + EPSILON))
        else:
            # Odd ticks are late by less than one interval. Inspect the
            # nominal tick and its neighbours; cycle starts never move.
            nominal = max(0, floor(elapsed + EPSILON))
            cycle, tick = divmod(nominal, self.steps) if self.loop else (0, nominal)
            gap = (self.boundary(cycle, tick) - beat) / self.step
            if snap:
                pos = nominal if gap >= -EPSILON else nominal + 1
            else:
                pos = max(0, nominal - 1) if gap > EPSILON else nominal
        if self.loop:
            return divmod(pos, self.steps)
        if snap and pos > self.steps:
            return None
        return 0, min(self.steps, pos)


@dataclass(frozen=True, slots=True)
class Input:
    kind: str
    source: object
    values: tuple
    offset: float
    rule: bool = False


def _trigger(row, payload):
    allowed = {"beats", "signal", "grid", "cue_labels"}
    fields(row, allowed | {payload, "offset_beats"}, "field automaton input")
    kinds = allowed & row.keys()
    if len(kinds) != 1:
        raise ValueError("field input needs exactly one of beats, signal, grid or cue_labels")
    kind = kinds.pop()
    source = row[kind]
    offset = number(row.get("offset_beats", 0), "field input offset", minimum=-32, maximum=32)
    if kind == "beats":
        source = _beats(source)
    elif kind == "cue_labels":
        source = _labels(source)
    elif kind == "grid":
        source = BeatCells(source)
    elif not isinstance(source, dict):
        raise ValueError("field input signal must be an object")
    return kind, source, offset


def parse_choreography(config):
    # Imports are lazy; the field contract owns validation and scalar ranges.
    from .cellular_automata import AUTOMATA, authored_cells, timed_rule_fields
    from .effect_graph_fields import FIELD_ENUMS, field_control_apply

    raw = config.get("field_choreography", {})
    fields(raw, {"clock", "tracks", "automaton", "restart", "sections"}, "field_choreography")
    restart = raw.get("restart", {})
    fields(restart, {"beats", "cue_labels"}, "field restart")
    restart_beats = _beats(restart["beats"]) if "beats" in restart else ()
    restart_cues = _labels(restart["cue_labels"]) if "cue_labels" in restart else ()
    clock = raw.get("clock", "continuous")
    if clock not in ("source", "continuous"):
        raise ValueError("field choreography clock must be source or continuous")
    rows = raw.get("tracks", [])
    if not isinstance(rows, list) or len(rows) > MAX_TRACKS:
        raise ValueError("field choreography supports at most 32 tracks")
    tracks = {}
    for row in rows:
        fields(row, {"property", "period_beats", "origin_beat", "keyframes", "interpolation",
                     "playback", "swing", "accents"}, "field track")
        prop = row.get("property")
        if not isinstance(prop, str) or prop in tracks or prop in FIELD_ENUMS:
            raise ValueError("field tracks require distinct numeric properties")
        if "automaton" in raw and prop == "field_ca_generation":
            raise ValueError("the field automaton clock owns field_ca_generation")
        interp = row.get("interpolation", "linear")
        if interp not in ("linear", "smoothstep", "step"):
            raise ValueError("field track interpolation must be linear, smoothstep or step")
        playback = row.get("playback", "loop")
        if playback not in ("loop", "ping_pong"):
            raise ValueError("field track playback must be loop or ping_pong")
        swing = number(row.get("swing", 0), "field track swing", minimum=0, maximum=.49)
        accents = row.get("accents", [1])
        if not isinstance(accents, list) or not 1 <= len(accents) <= 32:
            raise ValueError("field track needs 1–32 accents")
        accents = tuple(number(v, "field track accent", minimum=0, maximum=1) for v in accents)
        keys = row.get("keyframes")
        if not isinstance(keys, list) or not 2 <= len(keys) <= 32:
            raise ValueError("field tracks need 2–32 [phase, value] keyframes")
        points = []
        for pair in keys:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("field track keyframes must be [phase, value]")
            phase = number(pair[0], "field track phase", minimum=0, maximum=1)
            value = number(pair[1], "field track value", minimum=-2**32, maximum=2**32)
            if prop == "opacity":
                number(value, "field track opacity", minimum=0, maximum=1)
            else:
                field_control_apply(config, prop, value)
            if points and phase <= points[-1][0]:
                raise ValueError("field track phases must strictly increase")
            points.append((phase, value))
        if points[0][0] != 0 or points[-1][0] != 1:
            raise ValueError("field track must span phases 0 through 1")
        period = number(row.get("period_beats", 1), "field track period", minimum=1/64, maximum=4096)
        tracks[prop] = Track(_beat(row.get("origin_beat", 0)), period, tuple(points),
                             tuple(p for p, _ in points), interp, playback, swing, accents)
    lattice, inputs = None, []
    if "automaton" in raw:
        if config.get("field_type") not in AUTOMATA:
            raise ValueError("field automaton choreography requires a cellular automaton")
        ca = raw["automaton"]
        fields(ca, {"origin_beat", "step_beats", "steps", "mode", "inputs", "swing", "rule_changes"}, "field automaton choreography")
        mode = ca.get("mode", "loop")
        if mode not in ("loop", "hold"):
            raise ValueError("field automaton mode must be loop or hold")
        lattice = Lattice(
            _beat(ca.get("origin_beat", 0)),
            number(ca.get("step_beats", .25), "field automaton step", minimum=1/64, maximum=128),
            integer(ca.get("steps", 16), "field automaton steps", minimum=1, maximum=512),
            mode == "loop",
            number(ca.get("swing", 0), "field automaton swing", minimum=0, maximum=.49),
        )
        rows = ca.get("inputs", [])
        if not isinstance(rows, list) or len(rows) > MAX_INPUTS:
            raise ValueError("field automaton supports at most 16 input bindings")
        count = 0
        for row in rows:
            kind, source, offset = _trigger(row, "cells")
            if not isinstance(row.get("cells"), list) or not row["cells"]:
                raise ValueError("field input needs nonempty cells")
            cells = authored_cells({**config, "field_ca_initial": row["cells"]})
            count += len(cells)
            if count > MAX_CELLS:
                raise ValueError("field input stamps exceed 4096 authored cells")
            inputs.append(Input(kind, source, cells, offset))

        rows = ca.get("rule_changes", [])
        if not isinstance(rows, list) or len(rows) > MAX_RULE_CHANGES:
            raise ValueError("field automaton supports at most 24 rule changes")
        allowed = timed_rule_fields(config["field_type"])
        for row in rows:
            kind, source, offset = _trigger(row, "values")
            values = row.get("values")
            if not isinstance(values, dict) or not values or set(values) - allowed:
                raise ValueError("field rule change needs supported transition properties for the selected automaton")
            # Preserve field validators and integer rounding. Null releases this
            # property back to its authored or independently modulated base.
            canonical = tuple((name, None if value is None else field_control_apply(config, name, value)[name])
                              for name, value in sorted(values.items()))
            inputs.append(Input(kind, source, canonical, offset, rule=True))

    sections = parse_sections(raw.get("sections", []), config, owns_generation=lattice is not None)
    if not tracks and lattice is None and not sections and "field_choreography" in config:
        raise ValueError("field choreography needs tracks, sections or an automaton clock")
    return clock, tracks, lattice, tuple(inputs), restart_beats, restart_cues, sections


class FieldChoreography:
    """Immutable beat schedules selected by context, with deterministic CA replay."""

    def __init__(self, config):
        (self.clock, self.tracks, self.lattice, self.inputs, self.restart_beats, self.restart_cues,
         self.sections) = parse_choreography(config)
        self.config = config
        self.camera = CameraTimeline(config) if "field_camera_timeline" in config else None
        self.section_lanes = ()
        self.requires_cues = bool(self.restart_cues or any(row.kind == "cue_labels" for row in self.inputs)
                                  or any(section.cues for section in self.sections))
        self.cycles = {}
        self.rule_cycles = {}
        self.restarts = ()
        self.bound_project = False

    def bind(self, project=None, budget=None, *, schedule=True):
        cycles, rule_cycles, files = {}, {}, []
        budget = {"samples": 0, "cells": 0} if budget is None else budget
        if project is not None:
            start = project.start_sample / project.sample_rate
            end = project.end_sample / project.sample_rate
            lo, hi = project.clock.beat_at(start), project.clock.beat_at(end)
            span = hi - lo
            repeats = project.repeats if self.clock == "continuous" else 1

        cues = ()
        if project is not None and self.requires_cues:
            from .particle_engine import _read_cues

            ref = project.data.get("cues")
            if ref is None:
                raise ValueError("field cue choreography needs a pinned project cues file")
            pin = project.ref(ref)
            cues = tuple((project.clock.beat_at(float(event.second)), event)
                         for event in _read_cues(pin["path"], source_sha=project.audio_ref["sha256"])
                         if project.start_sample <= event.second * project.sample_rate < project.end_sample)

        cue_cache = {}

        def cue_positions(labels):
            if not cues:
                return ()
            from .particle_engine import _selected

            if labels not in cue_cache:
                cue_cache[labels] = tuple(sorted({beat for beat, event in cues if _selected(event, labels)}))
            return cue_cache[labels]

        def cue_beats(labels):
            hits = cue_positions(labels)
            if not hits:
                return
            for repeat in range(repeats):
                for beat in hits:
                    yield beat + repeat * span

        # A section boundary begins a fresh lattice and rephases all tracks.
        restarts = set(self.restart_beats)
        if schedule:
            for beat in cue_beats(self.restart_cues) if self.restart_cues else ():
                restarts.add(beat)
                if len(restarts) > MAX_RESTARTS:
                    raise ValueError("field choreography exceeds 4096 scheduled restarts")
        restarts = tuple(sorted(restarts))
        budget["restarts"] = budget.get("restarts", 0) + len(restarts)
        if budget["restarts"] > MAX_RESTARTS:
            raise ValueError("field choreography exceeds 4096 scheduled restarts across the graph")

        for ordinal, row in enumerate(self.inputs):
            if row.kind == "beats":
                beats = row.source
            elif project is None:
                continue
            elif row.kind == "cue_labels":
                beats = cue_beats(row.source)
            elif row.kind == "grid":
                # The grid uses the same phase, accents and odd-cell swing
                # as particle targets. Zero accent skips the input entirely.
                beats = (beat for beat, _ in row.source.grid(lo, lo + span * repeats)) if schedule else ()
            else:
                driver = SignalSchedule(row.source, project)
                files.extend(driver.motion.files)
                budget["samples"] += ceil((end - start) * driver.hz) * repeats
                if budget["samples"] > MAX_SIGNAL_SAMPLES:
                    raise ValueError("field input signals exceed 360,000 samples; narrow the excerpt or lower sample_hz")
                if not schedule:
                    continue
                beats = (hit for repeat in range(repeats)
                         for hit in driver.crossings(project.clock, start, end, repeat * span))
            for hit in beats if schedule else ():
                budget["triggers"] = budget.get("triggers", 0) + 1
                if budget["triggers"] > MAX_TRIGGER_EVENTS:
                    raise ValueError("field choreography exceeds 131,072 candidate input events across the graph")
                hit += row.offset
                section = bisect_right(restarts, hit + EPSILON)
                anchor = restarts[section - 1] if section else 0.
                position = self.lattice.position(hit - anchor, snap=True)
                if position is None:
                    continue
                cycle, tick = position
                due = anchor + self.lattice.boundary(cycle, tick)
                if section < len(restarts) and due >= restarts[section] - EPSILON:
                    continue  # A hit in the outgoing section cannot seed the incoming one.
                if row.rule:
                    budget["rule_writes"] = budget.get("rule_writes", 0) + len(row.values)
                    if budget["rule_writes"] > MAX_RULE_WRITES:
                        raise ValueError("field inputs exceed 32,768 scheduled rule writes")
                    rule_cycles.setdefault((section, cycle), []).append((tick, hit, ordinal, row.values))
                else:
                    budget["cells"] += len(row.values)
                    if budget["cells"] > MAX_SCHEDULED_CELLS:
                        raise ValueError("field inputs exceed 131,072 scheduled cell writes")
                    cycles.setdefault((section, cycle), []).append((tick, hit, ordinal, row.values))
        lanes = compile_sections(self.sections, cue_positions,
                                 (lo, hi, repeats) if project is not None else None, budget)
        if schedule:
            self.section_lanes = lanes
            self.restarts = restarts
            # Chronological last write wins at shared ticks; ties use authored order.
            self.cycles = {cycle: tuple((tick, cells) for tick, _, _, cells in sorted(rows))
                           for cycle, rows in cycles.items()}
            self.rule_cycles = {cycle: tuple((tick, changes) for tick, _, _, changes in sorted(rows))
                                for cycle, rows in rule_cycles.items()}
            self.bound_project = project is not None
        return files

    def beat(self, context):
        if self.clock == "continuous":
            return context.beat
        beat = getattr(context, "source_beat", None)
        if beat is None:
            raise ValueError("source field choreography requires a source beat in the graph context")
        return beat

    def local_position(self, context):
        beat = self.beat(context)
        section = bisect_right(self.restarts, beat + EPSILON)
        return section, beat - (self.restarts[section - 1] if section else 0.)

    def property_values(self, context, *, position=None):
        from .effect_graph_fields import field_control_base

        if not self.bound_project and (self.requires_cues or any(row.kind != "beats" for row in self.inputs)):
            raise ValueError("field input, restart and section schedules require a bound project")
        values = self.camera.values(context) if self.camera else {}
        if not self.tracks and not self.section_lanes:
            return values
        _, local = self.local_position(context) if position is None else position
        values.update({name: track.sample(local) for name, track in self.tracks.items()})
        beat = self.beat(context)
        for lane in self.section_lanes:
            weight = lane.weight(beat)
            if weight <= 0:
                continue
            for prop, target, discrete in lane.definition.values:
                if discrete:
                    if weight >= lane.definition.switch_at:
                        values[prop] = target
                elif weight == 1:
                    values[prop] = target
                else:
                    if prop in values:
                        base = values[prop]
                    elif prop == "opacity":
                        base = self.config.get("opacity", 1)
                    else:
                        base = field_control_base(self.config, prop)
                    values[prop] = base + weight * (target - base)
        return values

    def values(self, context):
        if self.lattice is None:
            return self.property_values(context), (), ()
        section, beat = position = self.local_position(context)
        values = self.property_values(context, position=position)
        events, edits = (), ()
        cycle, tick = self.lattice.position(beat)
        values["field_ca_generation"] = tick
        if beat >= self.lattice.origin - EPSILON:
            events = tuple((step, cells) for step, cells in self.cycles.get((section, cycle), ()) if step <= tick)
            edits = tuple((step, updates) for step, updates in self.rule_cycles.get((section, cycle), ())
                          if step <= tick)
        return values, events, edits

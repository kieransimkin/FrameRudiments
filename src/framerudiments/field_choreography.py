"""Beat-grid choreography for procedural fields; no independent audio clock."""
from bisect import bisect_right
from dataclasses import dataclass
from math import ceil, floor

from .io import fields, integer, number
from .particle_timing import EPSILON, MAX_SIGNAL_SAMPLES, SignalSchedule

MAX_TRACKS = 32
MAX_INPUTS = 16
MAX_CELLS = 4096
MAX_SCHEDULED_CELLS = 131_072


def _beat(value):
    return number(value, "field choreography beat", minimum=-1_000_000, maximum=1_000_000)


@dataclass(frozen=True, slots=True)
class Track:
    property: str
    origin: float
    period: float
    points: tuple
    phases: tuple
    step: bool

    def sample(self, beat):
        phase = ((beat - self.origin) / self.period) % 1
        if phase >= 1 - EPSILON:
            phase = 0.
        index = min(len(self.points) - 2, bisect_right(self.phases, phase) - 1)
        start, value = self.points[index]
        if self.step:
            return value
        end, next_value = self.points[index + 1]
        return value + (next_value - value) * (phase - start) / (end - start)


@dataclass(frozen=True, slots=True)
class Lattice:
    origin: float
    step: float
    steps: int
    loop: bool

    def position(self, beat, *, snap=False):
        elapsed = (beat - self.origin) / self.step
        if snap and elapsed < -EPSILON:
            return None
        tick = max(0, ceil(elapsed - EPSILON) if snap else floor(elapsed + EPSILON))
        if self.loop:
            return divmod(tick, self.steps)
        if snap and tick > self.steps:
            return None
        return 0, min(self.steps, tick)


def parse_choreography(config):
    # Imports are lazy; the field contract owns validation and scalar ranges.
    from .cellular_automata import AUTOMATA, authored_cells
    from .effect_graph_fields import FIELD_ENUMS, field_control_apply

    raw = config["field_choreography"]
    fields(raw, {"clock", "tracks", "automaton"}, "field_choreography")
    clock = raw.get("clock", "continuous")
    if clock not in ("source", "continuous"):
        raise ValueError("field choreography clock must be source or continuous")
    rows = raw.get("tracks", [])
    if not isinstance(rows, list) or len(rows) > MAX_TRACKS:
        raise ValueError("field choreography supports at most 32 tracks")
    tracks = {}
    for row in rows:
        fields(row, {"property", "period_beats", "origin_beat", "keyframes", "interpolation"}, "field track")
        prop = row.get("property")
        if not isinstance(prop, str) or prop in tracks or prop in FIELD_ENUMS:
            raise ValueError("field tracks require distinct numeric properties")
        if "automaton" in raw and prop == "field_ca_generation":
            raise ValueError("the field automaton clock owns field_ca_generation")
        interp = row.get("interpolation", "linear")
        if interp not in ("linear", "step"):
            raise ValueError("field track interpolation must be linear or step")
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
        tracks[prop] = Track(prop, _beat(row.get("origin_beat", 0)), period, tuple(points),
                             tuple(p for p, _ in points), interp == "step")
    lattice, inputs = None, []
    if "automaton" in raw:
        if config.get("field_type") not in AUTOMATA:
            raise ValueError("field automaton choreography requires a cellular automaton")
        ca = raw["automaton"]
        fields(ca, {"origin_beat", "step_beats", "steps", "mode", "inputs"}, "field automaton choreography")
        mode = ca.get("mode", "loop")
        if mode not in ("loop", "hold"):
            raise ValueError("field automaton mode must be loop or hold")
        lattice = Lattice(
            _beat(ca.get("origin_beat", 0)),
            number(ca.get("step_beats", .25), "field automaton step", minimum=1/64, maximum=128),
            integer(ca.get("steps", 16), "field automaton steps", minimum=1, maximum=512),
            mode == "loop",
        )
        rows = ca.get("inputs", [])
        if not isinstance(rows, list) or len(rows) > MAX_INPUTS:
            raise ValueError("field automaton supports at most 16 input bindings")
        count = 0
        for row in rows:
            fields(row, {"beats", "signal", "cells"}, "field automaton input")
            if ("beats" in row) == ("signal" in row):
                raise ValueError("field input needs exactly one of beats or signal")
            if not isinstance(row.get("cells"), list) or not row["cells"]:
                raise ValueError("field input needs nonempty cells")
            cells = authored_cells({**config, "field_ca_initial": row["cells"]})
            count += len(cells)
            if count > MAX_CELLS:
                raise ValueError("field input stamps exceed 4096 authored cells")
            if "beats" in row:
                beats = row["beats"]
                if not isinstance(beats, list) or not 1 <= len(beats) <= 512:
                    raise ValueError("field input needs 1–512 explicit beats")
                beats = tuple(sorted(set(map(_beat, beats))))
                inputs.append((beats, None, cells))
            elif not isinstance(row["signal"], dict):
                raise ValueError("field input signal must be an object")
            else:
                inputs.append(((), row["signal"], cells))
    if not tracks and lattice is None:
        raise ValueError("field choreography needs tracks or an automaton clock")
    return clock, tracks, lattice, inputs


class FieldChoreography:
    """Immutable beat schedules selected by context, with deterministic CA replay."""

    def __init__(self, config):
        self.clock, self.tracks, self.lattice, self.inputs = parse_choreography(config)
        self.cycles = {}
        self.bound_signals = False

    def bind(self, project=None, budget=None, *, schedule=True):
        cycles, files = {}, []
        if budget is None:
            budget = {"samples": 0, "cells": 0}
        for ordinal, (beats, signal, cells) in enumerate(self.inputs):
            if signal is not None:
                if project is None:
                    continue
                driver = SignalSchedule(signal, project)
                files.extend(driver.motion.files)
                start = project.start_sample / project.sample_rate
                end = project.end_sample / project.sample_rate
                repeats = project.repeats if self.clock == "continuous" else 1
                budget["samples"] += ceil((end - start) * driver.hz) * repeats
                if budget["samples"] > MAX_SIGNAL_SAMPLES:
                    raise ValueError("field input signals exceed 360,000 samples; narrow the excerpt or lower sample_hz")
                if not schedule:
                    continue
                span = project.clock.beat_at(end) - project.clock.beat_at(start)
                beats = (hit for repeat in range(repeats)
                         for hit in driver.crossings(project.clock, start, end, repeat * span))
            for hit in beats:
                position = self.lattice.position(hit, snap=True)
                if position is None:
                    continue
                cycle, tick = position
                budget["cells"] += len(cells)
                if budget["cells"] > MAX_SCHEDULED_CELLS:
                    raise ValueError("field inputs exceed 131,072 scheduled cell writes")
                cycles.setdefault(cycle, []).append((tick, hit, ordinal, cells))
        if schedule:
            # Chronological last write wins at shared ticks; ties use authored order.
            self.cycles = {cycle: tuple((tick, cells) for tick, _, _, cells in sorted(rows))
                           for cycle, rows in cycles.items()}
            self.bound_signals = project is not None
        return files

    def beat(self, context):
        if self.clock == "continuous":
            return context.beat
        beat = getattr(context, "source_beat", None)
        if beat is None:
            raise ValueError("source field choreography requires a source beat in the graph context")
        return beat

    def values(self, context):
        beat = self.beat(context)
        values = {name: track.sample(beat) for name, track in self.tracks.items()}
        events = ()
        if self.lattice is not None:
            cycle, tick = self.lattice.position(beat)
            if not self.bound_signals and any(signal is not None for _, signal, _ in self.inputs):
                raise ValueError("field input signals require a bound project")
            values["field_ca_generation"] = tick
            if beat >= self.lattice.origin - EPSILON:
                events = tuple((step, cells) for step, cells in self.cycles.get(cycle, ()) if step <= tick)
        return values, events

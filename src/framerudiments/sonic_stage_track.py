"""Deterministic cue-to-style transitions for scene-based visualisers."""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from pathlib import Path

from .beat_timeline import snap_beat
from .io import fields, number
from .particle_timing import seconds_for_beat
from .note_view_support import text
from .timeline import parse_cue, parse_lrc

MAX_KEYS = 256
EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class SceneKey:
    source_seconds: float
    name: str
    from_state: tuple
    to_state: tuple
    transition: float
    beat_at: Callable[[float], float] | None = None
    source_beat: float | None = None

    def phase(self, when):
        if not self.transition:
            return 1.0
        elapsed = self.beat_at(when) - self.source_beat if self.beat_at else when - self.source_seconds
        return min(1.0, max(0.0, elapsed / self.transition))

    def value(self, when):
        f = self.phase(when)
        eased = f * f * (3 - 2 * f)
        return tuple(a + (b - a) * eased for a, b in zip(self.from_state, self.to_state))

    def integral(self, index, when):
        """Area since this key, including its exact smoothstep transition."""
        elapsed = when - self.source_seconds
        a, b = self.from_state[index], self.to_state[index]
        if not self.transition:
            return elapsed * b
        f = self.phase(when)
        eased_area = self.transition * (f**3 - 0.5 * f**4)
        return (
            a * min(elapsed, self.transition) + (b - a) * eased_area + b * max(0, elapsed - self.transition)
        )


class StageTrack:
    """Discrete source-time scene labels with interruptible numeric transitions."""

    def __init__(self, project, config, parameters, *, musical=False):
        fields(config, {"default", "cues"}, "sonic stage track")
        self.names = tuple(parameters)

        def updated(base, overrides):
            fields(overrides, set(parameters), "scene state")
            return tuple(
                number(
                    overrides.get(name, current),
                    f"Scene {name}",
                    minimum=parameters[name][1],
                    maximum=parameters[name][2],
                )
                for name, current in zip(self.names, base)
            )

        self.default = updated([v[0] for v in parameters.values()], config.get("default", {}))
        mapping = config.get("cues", {})
        if not isinstance(mapping, dict) or len(mapping) > MAX_KEYS:
            raise ValueError("Scene cue map needs an object with at most 256 rules")
        rules = {}
        for name, cfg in mapping.items():
            label = text(name, "Scene cue label", 80)
            if label != name:
                raise ValueError("Scene cue rule names cannot have leading/trailing whitespace")
            extra = {"transition_beats", "quantize_beats", "phase_beats"} if musical else set()
            fields(cfg, {"state", "transition_seconds"} | extra, "scene cue rule")
            beat_ramp = "transition_beats" in cfg
            if beat_ramp and "transition_seconds" in cfg:
                raise ValueError("Specify scene transition in beats or seconds, not both")
            if "phase_beats" in cfg and "quantize_beats" not in cfg:
                raise ValueError("Scene phase_beats needs quantize_beats")
            grid = cfg.get("quantize_beats")
            phase = 0
            if "quantize_beats" in cfg:
                grid = number(grid, "Scene cue grid", minimum=0)
                if grid == 0:
                    raise ValueError("Scene cue grid must be positive")
                phase = number(cfg.get("phase_beats", 0), "Scene cue phase", minimum=0)
                if phase >= grid:
                    raise ValueError("Scene cue phase must be smaller than its grid")
            duration_name = "transition_beats" if beat_ramp else "transition_seconds"
            rules[name] = (
                updated(self.default, cfg.get("state", {})),
                number(cfg.get(duration_name, 0), "Scene transition", minimum=0,
                       maximum=None if beat_ramp else 8),
                beat_ramp, grid, phase,
            )
        if rules and "cues" not in project.data:
            raise ValueError("Scene cue rules require a pinned project cue file")
        ref = project.ref(project.data["cues"]) if rules else None
        selected = {}
        if ref:
            path = ref["path"]
            parser = parse_cue if Path(path).suffix.lower() == ".cue" else parse_lrc
            timing = parser(path) if parser is parse_cue else parser(path, lyrics=False)
            end = project.end_sample / project.sample_rate
            beat_at = project.clock.beat_at
            end_beat = beat_at(end) if musical else None
            for event in timing:
                authored, name = event.source_seconds, event.text
                if authored >= end or name not in rules:
                    continue
                _, _, beat_ramp, grid, phase = rules[name]
                when, beat = authored, None
                if grid is not None:
                    beat = snap_beat(beat_at(authored), grid, phase, ceil)
                    if beat >= end_beat - EPSILON:
                        continue  # Never activate a quantized cue in the next source repeat.
                    when = seconds_for_beat(project.clock, beat, authored, end)
                elif beat_ramp:
                    beat = beat_at(when)
                selected[authored] = (when, name, beat, grid is not None)
        if len(selected) > MAX_KEYS:
            raise ValueError("Scene track exceeds 256 matched cue changes")
        keys, evidence = [], []
        ordered = sorted((when, authored, name, beat, snapped)
                         for authored, (when, name, beat, snapped) in selected.items())
        for when, authored, name, beat, snapped in ordered:
            target, transition, beat_ramp, _grid, _phase = rules[name]
            if keys and abs(keys[-1].source_seconds - when) <= EPSILON and (snapped or evidence[-1].get("snapped")):
                raise ValueError("Quantized scene cues collide; use different grid phases or cue times")
            prior = keys[-1].value(when) if keys else self.default
            keys.append(SceneKey(when, name, prior, target, transition,
                                 project.clock.beat_at if beat_ramp else None, beat))
            row = dict(source_seconds=when, name=name, target=dict(zip(self.names, target)))
            row["transition_beats" if beat_ramp else "transition_seconds"] = transition
            if beat is not None:
                row.update(source_beat=beat, authored_source_seconds=authored, snapped=snapped)
            evidence.append(row)
        self.keys = tuple(keys)
        self.times = tuple(key.source_seconds for key in keys)
        self.areas = None
        if not any(k.beat_at is not None for k in keys):
            areas = [tuple(0.0 for _ in self.names)] if self.keys else []
            for prev, key in zip(self.keys, self.keys[1:]):
                areas.append(
                    tuple(value + prev.integral(i, key.source_seconds) for i, value in enumerate(areas[-1]))
                )
            self.areas = tuple(areas)
        self.evidence = dict(
            cue_file=ref,
            default=dict(zip(self.names, self.default)),
            cues=evidence,
            policy=("source cues with optional forward beat-grid quantisation and beat-duration transitions; "
                    "start each transition from its actual preceding value; repeat on the source clock" if musical
                    else "exact source cues; smooth numeric interpolation from the value at each change; same phase on repeats"),
        )

    def integral(self, name, start, end):
        """Integrate a scene parameter without accumulating per-frame state."""
        if self.areas is None:
            raise ValueError("Seconds-domain integration is not available for beat-duration stage tracks")
        index = self.names.index(name)

        def primitive(when):
            i = bisect_right(self.times, when) - 1
            if i < 0:
                origin = self.times[0] if self.times else 0.0
                return (when - origin) * self.default[index]
            return self.areas[i][index] + self.keys[i].integral(index, when)

        return primitive(end) - primitive(start)

    def at(self, now):
        i = bisect_right(self.times, now + EPSILON) - 1
        if i < 0:
            return dict(
                name="Default",
                cue_seconds=None,
                transition_fraction=1.0,
                state=dict(zip(self.names, self.default)),
            )
        key = self.keys[i]
        return dict(
            name=key.name,
            cue_seconds=key.source_seconds,
            transition_fraction=key.phase(now),
            state=dict(zip(self.names, key.value(now))),
        )

"""Deterministic cue-to-style transitions for scene-based visualisers."""

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from .io import fields, number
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

    def phase(self, when):
        return min(1.0, max(0.0, (when - self.source_seconds) / self.transition)) if self.transition else 1.0

    def value(self, when):
        f = self.phase(when)
        eased = f * f * (3 - 2 * f)
        return tuple(a + (b - a) * eased for a, b in zip(self.from_state, self.to_state))


class StageTrack:
    """Discrete source-time scene labels with interruptible numeric transitions."""

    def __init__(self, project, config, parameters):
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
            fields(cfg, {"state", "transition_seconds"}, "scene cue rule")
            rules[name] = (
                updated(self.default, cfg.get("state", {})),
                number(cfg.get("transition_seconds", 0), "Scene transition", minimum=0, maximum=8),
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
            for event in timing:
                if event.source_seconds < end and event.text in rules:
                    selected[event.source_seconds] = event.text
        if len(selected) > MAX_KEYS:
            raise ValueError("Scene track exceeds 256 matched cue changes")
        keys = []
        for when, name in sorted(selected.items()):
            target, transition = rules[name]
            prior = keys[-1].value(when) if keys else self.default
            keys.append(SceneKey(when, name, prior, target, transition))
        self.keys = tuple(keys)
        self.times = tuple(key.source_seconds for key in keys)
        self.evidence = dict(
            cue_file=ref,
            default=dict(zip(self.names, self.default)),
            cues=[
                dict(
                    source_seconds=key.source_seconds,
                    name=key.name,
                    transition_seconds=key.transition,
                    target=dict(zip(self.names, key.to_state)),
                )
                for key in keys
            ],
            policy="exact source cues; smooth numeric interpolation from the value at each change; same phase on repeats",
        )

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

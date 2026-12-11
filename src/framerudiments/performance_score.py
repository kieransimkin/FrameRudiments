"""An authored StageTrack under native motion and a finite MIDI/OSC take."""
from copy import deepcopy
from math import floor

from .effect_graph_modulation import MAX_GRAPH_CONTROLS
from .io import fields
from .sonic_stage_track import MAX_KEYS, StageTrack


def _rows(state, label):
    if not isinstance(state, dict):
        raise ValueError(f"{label} must map node names to property objects")
    for node, properties in state.items():
        if not isinstance(node, str) or not isinstance(properties, dict) or not properties:
            raise ValueError(f"{label} entries need a node and at least one property")
        for name, value in properties.items():
            if not isinstance(name, str):
                raise ValueError(f"{label} property names must be strings")
            yield (node, name), value


def _states(config):
    fields(config, {"default", "cues"}, "performance score")
    cues = config.get("cues", {})
    if not isinstance(cues, dict):
        raise ValueError("Performance score cue map must be an object")
    # Reject oversized maps before walking any graph properties, using the
    # same limit as the StageTrack resolver.
    if len(cues) > MAX_KEYS:
        raise ValueError(f"Performance score supports up to {MAX_KEYS} cue rules")
    default = dict(_rows(config.get("default", {}), "performance score default"))
    rules = {}
    for name, rule in cues.items():
        timing = {"transition_seconds", "transition_beats", "quantize_beats", "phase_beats"}
        fields(rule, {"state"} | timing, "performance score cue rule")
        rules[name] = (
            dict(_rows(rule.get("state", {}), "performance score state")),
            {key: rule[key] for key in sorted(timing & rule.keys())},
        )
    return default, rules


def score_targets(config):
    """Enumerate nested, unambiguous native target paths for shared admission."""
    default, rules = _states(config)
    return set(default).union(*(state for state, _ in rules.values()))


class _ScoredValues:
    """Expose a per-sample base for native add/multiply/mix controls."""

    def __init__(self, graph, values):
        self.graph, self.values = graph, values

    def __getattr__(self, name):
        return getattr(self.graph, name)

    def base_control_value(self, node, prop):
        key = node, prop
        return self.values[key] if key in self.values else self.graph.base_control_value(node, prop)


class ScoredEffectGraphControls:
    """Reuse cue timing and the ordinary native control evaluator."""
    def __init__(self, project, graph, native):
        config = project.data["performance_score"]
        default, rules = _states(config)
        targets = sorted(set(default).union(*(state for state, _ in rules.values())))
        if not targets:
            raise ValueError("Performance score needs at least one numeric graph target")
        native_targets = {(node, prop) for node, prop, _driver, _choices in native.bindings}
        if len(set(targets) | native_targets) > MAX_GRAPH_CONTROLS:
            raise ValueError(f"Combined performance score and native controls exceed {MAX_GRAPH_CONTROLS} targets")

        self.native = native
        self._addresses = {pair: str(i) for i, pair in enumerate(targets)}
        parameters, integers = {}, set()
        for node, prop in targets:
            graph.validate_control_target(node, prop)
            descriptor = graph.control_descriptors(node).get(prop, {})
            kind = descriptor.get("type")
            if kind not in ("number", "integer") or not descriptor.get("animatable"):
                raise ValueError(f"Performance score needs a numeric animatable target: {node}/{prop}")
            lower, upper = descriptor["range"]
            key = self._addresses[node, prop]
            parameters[key] = (graph.base_control_value(node, prop), lower, upper)
            if kind == "integer":
                integers.add(key)
        self._integers = frozenset(integers)

        def remap(state):
            values = {self._addresses[pair]: value for pair, value in state.items()}
            if any(key in integers and type(value) is not int for key, value in values.items()):
                raise ValueError("Performance score integer targets need integer authored values")
            return values

        self.track = StageTrack(
            project,
            {
                "default": remap(default),
                "cues": {
                    name: {"state": remap(state), **timing}
                    for name, (state, timing) in rules.items()
                },
            },
            parameters,
            musical=True,
        )
        # Admit each possible static state, including authored defaults and
        # an interrupted transition's starting value. Native render validates
        # the complete combined state (transition + native + recorded) again.
        graph.apply_control_values(self._native_values(dict(zip(self.track.names, self.track.default))))
        for key in self.track.keys:
            graph.apply_control_values(self._native_values(dict(zip(self.track.names, key.from_state))))
            graph.apply_control_values(self._native_values(dict(zip(self.track.names, key.to_state))))
        self.last_used = None

    def __getattr__(self, name):
        return getattr(self.native, name)

    def _native_values(self, state):
        return {
            pair: floor(state[key] + .5) if key in self._integers else state[key]
            for pair, key in self._addresses.items()
        }

    def _report_values(self, state):
        return [
            {"node": node, "property": prop, "value": value}
            for (node, prop), value in self._native_values(state).items()
        ]

    def values(self, context, graph):
        state = self.track.at(context.source_seconds)
        values = self._native_values(state["state"])
        values.update(self.native.values(context, _ScoredValues(graph, values)))
        self.last_used = {
            "frame": context.frame,
            "source_seconds": context.source_seconds,
            "cue": state["name"],
            "cue_seconds": state["cue_seconds"],
            "transition_fraction": state["transition_fraction"],
            "cue_base": self._report_values(state["state"]),
        }
        return values

    @property
    def performance_evidence(self):
        evidence = self.track.evidence
        return {
            **evidence,
            "default": self._report_values(evidence["default"]),
            "cues": [
                {**row, "target": self._report_values(row["target"])}
                for row in evidence["cues"]
            ],
            "precedence": ["authored graph", "source cue state", "native motion", "active finite take"],
            "last_used": deepcopy(self.last_used),
        }

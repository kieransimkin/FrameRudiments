"""Native DanceRudiment-driven effect-graph controls.

Reuses the existing motion clock, smoothing, curves and source provenance.
No new oscillator or mutable per-frame state is introduced.
"""
from fractions import Fraction

from .modulation import _Modulator, _combine
from .effect_graph_style_contract import remap_style_driver, style_driver_interval
from . import ai_seeds
from .parameter_modulation import driver_interval
from .raster_detail_controls import MAX_SEED, PROFILE, PREFIX, PROMPT_MIX, SEED_PROPERTIES


MAX_GRAPH_CONTROLS = 64
GRAPH_SEEDS = SEED_PROPERTIES | ai_seeds.CONTROLS


class EffectGraphControls:
    def __init__(self, project, graph, configs, context_at):
        if not isinstance(configs, list) or len(configs) > MAX_GRAPH_CONTROLS:
            raise ValueError("effect_graph_controls must be a list of at most 64 bindings")
        if configs and graph is None:
            raise ValueError("effect_graph_controls requires effect_graph")
        # Validate the whole binding table before constructing *any* native
        # Motion. Invalid targets and colliding replacement bindings must fail
        # before loading external recording files or accessing project state.
        validated = []
        seen = set()
        allowed_fields = {
            "id", "node", "property", "motion", "axis", "range", "curve", "steps",
            "power", "invert", "combine", "weight", "lag_frames",
            "smoothing_frames", "deadzone", "sample_stride", "choices",
        }
        for row in configs:
            if not isinstance(row, dict) or set(row) - allowed_fields:
                raise ValueError("invalid effect graph control fields")
            node, prop = row.get("node"), row.get("property")
            if not isinstance(node, str) or not isinstance(prop, str):
                raise ValueError("graph control needs node and property")
            if (node, prop) in seen and row.get("combine", "set") == "set":
                raise ValueError("duplicate replacement graph control target")
            seen.add((node, prop))
            graph.validate_control_target(node, prop)
            choices = row.get("choices")
            if choices is not None:
                graph.validate_control_choices(node, prop, choices)
                if row.get("combine", "set") != "set" or row.get("weight", 1) != 1:
                    raise ValueError("categorical graph controls require set combination and weight 1")
                if "range" in row:
                    raise ValueError("categorical graph control range is derived from choices")
            elif graph.is_categorical_control(node, prop):
                raise ValueError("categorical graph controls require choices")
            interval = None
            if choices is None and graph.nodes[node].kind == 'layer_style':
                interval = style_driver_interval(row.get('range', [-1, 1]))
            elif choices is None and prop in GRAPH_SEEDS:
                seed_range = row.get('range', [-1, 1])
                driver_interval(seed_range, limit=MAX_SEED)
                interval = tuple(seed_range)
            elif choices is None:
                interval = driver_interval(row.get('range', [-1, 1]))
            validated.append((row, node, prop, choices, interval))

        self.bindings = []
        self.files = []
        self.range_evidence = []
        self._style_ranges = {}
        budget = {"samples": 0, "cells": 0}
        for program in getattr(graph, "field_choreography", {}).values():
            self.files.extend(program.bind(project, budget, schedule=context_at is not None))
        if self.files and context_at is not None:
            # Keep event recordings in the project's canonical input checks.
            project.inputs.extend(self.files)
        for index, (row, node, prop, choices, interval) in enumerate(validated):
            proxy = {k: v for k, v in row.items() if k not in {"node", "property", "choices"}}
            proxy["target"] = "style.value"
            if choices is not None:
                proxy["range"] = [0, len(choices) - 1]
            if interval is not None:
                proxy['range'] = [0, 1]
                self._style_ranges[index] = interval
                self.range_evidence.append({'node': node, 'property': prop,
                                            'authored_range': list(interval), 'native_range': [0, 1]})
            driver = _Modulator(proxy, project, context_at)
            self.bindings.append((node, prop, driver, choices))
            self.files.extend(driver.motion.files)

    def values(self, ctx, graph, *, base_values=None):
        # Planned RasterMoves cameras resolve their geometry inside the graph.
        # Sending those same values back as overrides bypasses tile planning.
        owned_cameras = getattr(graph, "raster_camera_timelines", {}).keys() | getattr(
            graph, "raster_depth_trees", {}).keys()
        result = {(node, prop): value
                  for node, program in getattr(graph, "field_choreography", {}).items()
                  if node not in owned_cameras
                  for prop, value in program.property_values(ctx).items()}
        result.update({(node, prop): value
                       for node, timeline in getattr(graph, "space_timelines", {}).items()
                       for prop, value in timeline.values(ctx).items()})
        if hasattr(graph, "detail_timeline_values"):
            result.update(graph.detail_timeline_values(ctx))
        from .optics import sample
        for key, node in getattr(graph, 'nodes', {}).items():
            if node.kind == 'optical' and 'optic_keys' in node.config:
                result.update({(key, prop): value for prop, value in sample(node.config, ctx.output_seconds).items()})
        if base_values:
            result.update(base_values)
        indexed = list(enumerate(self.bindings))
        # Profile selectors establish the base for any additive/multiply
        # control regardless of the authored ordering of binding rows.
        # Prompt mix establishes the implicit A/B strengths before a
        # strength-specific binding combines with either one.
        priority = {PROFILE: 0, PROMPT_MIX: 1}
        indexed.sort(key=lambda item: priority.get(item[1][1], 2))
        for index, (node, prop, driver, choices) in indexed:
            sample = driver.output(ctx)
            if sample is None:
                continue
            value, _ = sample
            interval = self._style_ranges.get(index)
            if prop in GRAPH_SEEDS and interval is not None:
                lo, hi = map(Fraction, interval)
                value = lo + Fraction(value) * (hi-lo)
            else:
                value = remap_style_driver(value, interval)
            key = (node, prop)
            if choices is not None:
                # Stateless nearest-choice selection. Native motion controls
                # still provide the source clock, curves, smoothing and lag.
                index = max(0, min(len(choices) - 1, round(value)))
                result[key] = choices[index]
            else:
                if key in result:
                    start = result[key]
                elif prop.startswith(PREFIX):
                    start = graph.base_control_value(
                        node, prop, detail_profile=result.get((node, PROFILE)),
                        detail_prompt_mix=result.get((node, PROMPT_MIX)),
                    )
                else:
                    start = graph.base_control_value(node, prop)
                if prop in GRAPH_SEEDS:
                    # A float combine would erase small motions against a
                    # large 63-bit integer seed. Resolve only after all drivers.
                    result[key] = _combine(Fraction(start),Fraction(value),driver.combine,Fraction(driver.weight))
                else:
                    result[key] = _combine(start, value, driver.combine, driver.weight)
        # The graph validates the final numeric range at evaluation time.
        return {k: (ai_seeds.sample_position(v) if k[1] in ai_seeds.CONTROLS else round(v))
                if isinstance(v, Fraction) else v for k, v in result.items()}

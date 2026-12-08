"""Typed group and individual controls backed by the native motion sampler."""

from copy import deepcopy
from itertools import combinations
from random import Random

from .io import fields, integer, number
from .parameter_modulation import ParameterModulations
from .sprite_behaviours import FIELDS, FORMATIONS, MODES, preset


def scalar(lo, hi, default, kind="number"):
    return dict(type=kind, range=[lo, hi], default=default, clamp=True)


def choices(default, *allowed):
    return dict(type="boolean" if type(default) is bool else "enum", default=default, choices=list(allowed))


APPEARANCE = {
    "width": scalar(1, 512, 24),
    "opacity": scalar(0, 1, 1),
    "scale_x": scalar(.1, 4, 1),
    "scale_y": scalar(.1, 4, 1),
    "anchor_x": scalar(0, 1, .5),
    "anchor_y": scalar(0, 1, .5),
    "heading_offset": scalar(-360, 360, 0),
    "rotation": scalar(-3600, 3600, 0),
    "spin": scalar(-1080, 1080, 0),
    "orient_to_motion": choices(True, False, True),
    "visible": choices(True, False, True),
    "red": scalar(0, 4, 1),
    "green": scalar(0, 4, 1),
    "blue": scalar(0, 4, 1),
    "asset_index": scalar(0, 0, 0, "integer"),
    "animation_frame_offset": scalar(-65536, 65536, 0, "integer"),
}
KINEMATICS = {
    "position_x": scalar(0, 1, .5),
    "position_y": scalar(0, 1, .5),
    "position_weight": scalar(0, 1, 0),
    "velocity_x": scalar(-12, 12, 0),
    "velocity_y": scalar(-12, 12, 0),
    "velocity_weight": scalar(0, 1, 0),
    "boundary": choices("bounce", "bounce", "wrap", "slide", "clamp"),
}
PREY = {
    **APPEARANCE, **KINEMATICS,
    "enabled": choices(True, False, True),
    "mode": choices("flock", *MODES),
    "neighbour_mode": choices("metric", "metric", "topological", "hybrid"),
    "neighbours": scalar(1, 32, 7, "integer"),
    "social_scope": choices("all", "all", "same", "other"),
    "cohort": scalar(0, 255, 0, "integer"),
    "field_of_view": scalar(0, 360, 360),
    "zone_weight": scalar(0, 1, 0),
    "zone_align_radius": scalar(.02, 2, .18),
    "vicsek_strength": scalar(0, 20, 0),
    "vicsek_noise": scalar(0, 6, 0),
    "morse_strength": scalar(0, 12, 0),
    "morse_distance": scalar(.002, 2, .13),
    "target_x": scalar(0, 1, .5),
    "target_y": scalar(0, 1, .5),
    "target_radius": scalar(.01, 2, .25),
    "target_seek": scalar(0, 12, 0),
    "target_flee": scalar(0, 12, 0),
    "target_orbit": scalar(0, 12, 0),
    "turn_direction": scalar(-1, 1, 1),
    "arrival_radius": scalar(.005, 2, .18),
    "leader_slot": scalar(0, 159, 0, "integer"),
    "leader_strength": scalar(0, 12, 0),
    "leader_distance": scalar(0, 2, .12),
    "chain_strength": scalar(0, 12, 0),
    "formation": choices("none", *FORMATIONS),
    "formation_strength": scalar(0, 12, 0),
    "formation_spacing": scalar(.005, 1, .075),
    "route_mode": choices("timed", "timed", "ribbon"),
    "route_strength": scalar(0, 12, 0),
    "route_phase": scalar(-64, 64, 0),
    "route_speed": scalar(-4, 4, .125),
    "route_loop": choices(True, False, True),
    "route_leader_only": choices(False, False, True),
    "route_lookahead": scalar(-4, 4, .12),
    "field_mode": choices("uniform", *FIELDS),
    "field_strength": scalar(0, 12, 0),
    "field_scale": scalar(.01, 80, 6),
    "field_phase": scalar(-100, 100, 0),
    "field_rate": scalar(-8, 8, 0),
    "collision_strength": scalar(0, 12, 0),
    "collision_radius": scalar(.005, 2, .1),
    "collision_horizon": scalar(.01, 4, .5),
    "obstacle_strength": scalar(0, 12, 0),
    "obstacle_clearance": scalar(0, 2, .07),
    "obstacle_horizon": scalar(0, 4, .42),
    "rule_mix": choices("weighted", "weighted", "priority"),
    "acceleration_limit": scalar(0, 48, 0),
    "phase_rate": scalar(0, 16, .6),
    "phase_sync": scalar(0, 24, 0),
    "beat_lock": scalar(0, 24, 0),
    "phase_beats": scalar(.25, 32, 1),
    "phase_attraction": scalar(0, 12, 0),
    "phase_speed": scalar(0, 1, 0),
    "phase_scale": scalar(0, .9, 0),
    "count": scalar(1, 160, 36, "integer"),
    "speed": scalar(.01, 3, .28),
    "speed_variation": scalar(0, 1, .2),
    "min_speed_ratio": scalar(0, 1, .35),
    "max_speed_ratio": scalar(1, 4, 1.7),
    "speed_response": scalar(0, 1, .06),
    "cohesion": scalar(0, 8, 1),
    "alignment": scalar(0, 8, 1),
    "separation": scalar(0, 8, 1),
    "perception_radius": scalar(.02, 2, .29),
    "separation_radius": scalar(.005, 2, .07),
    "wander": scalar(0, 8, .27),
    "wander_rate": scalar(0, 20, 1.7),
    "wander_variation": scalar(0, 3, .25),
    "flow_x": scalar(-4, 4, 0),
    "flow_y": scalar(-4, 4, 0),
    "edge_margin": scalar(0, .5, .12),
    "edge_force": scalar(0, 12, 2),
    "birth_x": scalar(0, 1, .5),
    "birth_y": scalar(0, 1, .5),
    "birth_spread": scalar(0, .5, .42),
    "birth_heading": scalar(-360, 360, 0),
    "heading_spread": scalar(0, 360, 180),
    "predator_speed": scalar(.01, 3, .48),  # legacy predator speed target
    "avoidance": scalar(0, 12, 2.7),
    "response": choices("flee", "flee", "attract", "ignore"),
    "reaction_radius": scalar(0, 4, 1),
    "reaction_power": scalar(.1, 8, 2),
    "reaction_lookahead": scalar(0, 2, 0),
    "reaction_speed": scalar(0, 3, 0),
    "reaction_cohesion": scalar(-1, 4, 0),
}
SCHEDULER = {
    "spawn_enabled": choices(True, False, True),
    "spawn_mode": choices("beat", "beat", "signal", "beat-gated", "beat-or-signal", "cue"),
    "every_beats": scalar(.25, 4096, 4),
    "phase_beat": scalar(-10000000, 10000000, 0),
    "max_active": scalar(1, 8, 2, "integer"),
    "spawn_count": scalar(1, 8, 1, "integer"),
    "overflow": choices("replace-oldest", "replace-oldest", "skip-new"),
    "trigger_level": scalar(0, 1, 0),
    "trigger_threshold": scalar(0, 1, .65),
    "trigger_hysteresis": scalar(0, 1, .1),
    "cooldown_beats": scalar(0, 64, 0),
}
PREDATOR = {
    **APPEARANCE, **KINEMATICS, **SCHEDULER,
    "lifetime_beats": scalar(.25, 64, 3),
    "avoid_radius": scalar(.01, 2, .32),
    "threat": scalar(0, 4, 1),
    "speed": scalar(.01, 3, .48),
    "pulse": scalar(0, 2, .65),
    "pulse_every_beats": scalar(.25, 16, 1),
    "pulse_phase": scalar(-64, 64, 0),
    "pulse_decay": scalar(.1, 16, 3),
    "pulse_clock": choices("beat", "beat", "birth"),
    "movement": choices("chase", "chase", "patrol", "orbit"),
    "chase_target": choices("nearest", "nearest", "centroid"),
    "turn_strength": scalar(0, 20, 4),
    "lookahead": scalar(0, 2, 0),
    "flow_x": scalar(-4, 4, 0),
    "flow_y": scalar(-4, 4, 0),
    "orbit_x": scalar(0, 1, .5),
    "orbit_y": scalar(0, 1, .5),
    "orbit_radius": scalar(.01, 2, .34),
    "orbit_direction": choices("clockwise", "clockwise", "anticlockwise"),
    "spawn_edge": choices("random", "random", "left", "right", "top", "bottom", "point"),
    "spawn_x": scalar(0, 1, .5),
    "spawn_y": scalar(0, 1, .5),
    "spawn_spread": scalar(0, .5, .4),
    "spawn_heading": scalar(-360, 360, 0),
    "heading_spread": scalar(0, 180, 0),
}


def defaults(descriptors):
    return {key: desc["default"] for key, desc in descriptors.items()}


def with_assets(descriptors, count):
    return {**descriptors, "asset_index": scalar(0, max(0, count-1), 0, "integer")}


def overrides(values, descriptors, label):
    fields(values, set(descriptors), label)
    result = {}
    for key, value in values.items():
        row = descriptors[key]
        if row["type"] in ("boolean", "enum"):
            if type(value) is not type(row["default"]) or value not in row["choices"]:
                raise ValueError(f"{label} {key}: expected one of {row['choices']}")
        else:
            validate = integer if row["type"] == "integer" else number
            value = validate(value, f"{label} {key}", minimum=row["range"][0], maximum=row["range"][1])
        result[key] = value
    return result


def _in_window(motion, sample, current):
    if motion.kind == "composite":
        return all(_in_window(child, sample, current) for child, _ in motion.channels)
    if motion.kind in ("match", "recording", "analysis") and (
            abs((sample.output_seconds-sample.source_seconds)
                -(current.output_seconds-current.source_seconds)) > 1e-5):
        # FIR taps from a previous excerpt repeat must not smear across the cut.
        return False
    if motion.kind == "match" and not motion.config.get("allow_outside_match", False):
        return motion.window[0] <= sample.source_seconds <= current.source_seconds < motion.window[1]
    if motion.kind in ("recording", "analysis") and sample.source_seconds > current.source_seconds:
        return False
    return True


class Controls:
    def __init__(self, project, rows, context, descriptors, prefix):
        self.prefix = prefix
        values = {prefix + key: row for key, row in descriptors.items()}
        self.native = ParameterModulations(project, rows, context, values, label="sprite-group",
                                           limit=96, sample_allowed=_in_window, match_sequence=True)
        self.evidence = self.native.evidence
        for ref in self.native.files:
            project.ref({k: ref[k] for k in ("path", "sha256")})

    def sample(self, context, base):
        if not self.native.bindings:
            return base, {}
        data, report = self.native.apply(context, {self.prefix+k: v for k, v in base.items()})
        return ({k[len(self.prefix):]: v for k, v in data.items()},
                {k: dict(target=k, value=v["value"], source_value=v["native_value"],
                         consumed_value=v["value"]) for k, v in report.items()})


def individual_bindings(project, rows, context, descriptors, prefix, maximum):
    if not isinstance(rows, list) or len(rows) > maximum:
        raise ValueError(f"sprite-group individuals need a list of up to {maximum} overrides")
    result = {}
    total_bindings = 0
    for row in rows:
        fields(row, {"index", "controls", "modulations"}, "sprite-group individual")
        index = integer(row["index"], "individual index", maximum=maximum-1)
        if index in result:
            raise ValueError("sprite-group individual indices must be unique")
        changes = overrides(row.get("controls", {}), descriptors, "individual")
        drivers = row.get("modulations", [])
        if not isinstance(drivers, list):
            raise ValueError("individual modulations must be a list")
        total_bindings += len(drivers)
        if total_bindings > 192:
            raise ValueError("sprite-group individual modulation bank exceeds 192 bindings")
        result[index] = (changes, Controls(project, drivers, context, descriptors, prefix))
    return result


def behaviour_catalogue(generate=0, seed=0):
    """Read-only descriptor export and deterministic hybrid recipe generation."""
    count = integer(generate, "generated behaviour count", maximum=256)
    seed = integer(seed, "behaviour recipe seed")
    base = defaults(PREY)
    presets = {mode: {k: v for k, v in preset(mode).items() if k != "mode"} for mode in MODES}
    rng = Random(seed)
    variants = []
    for slot, (a, b) in enumerate(rng.sample(list(combinations(MODES, 2)), count)):
        mix = rng.uniform(.30, .70)
        primary, secondary = (a, b) if mix < .5 else (b, a)
        walk = {**base, **presets[a]}
        dance = {**base, **presets[b]}
        delta = {}
        for key in sorted(presets[a].keys() | presets[b].keys()):
            left, right = walk[key], dance[key]
            kind = PREY[key]["type"]
            if kind in ("boolean", "enum"):
                left_defined, right_defined = key in presets[a], key in presets[b]
                value = (left if left_defined else right) if left_defined != right_defined else (
                    left if primary == a else right)
            else:
                value = left*(1-mix)+right*mix
                if kind == "integer":
                    value = round(value)
            delta[key] = value
        # Both radius pairs are already valid; interpolation preserves order.
        variants.append(dict(id=f"{primary}-{secondary}-{slot+1:03}", mode=primary,
                             controls=delta, parents=[a, b], blend=mix))
    return dict(schema="framerudiments.sprite-behaviours.v1", seed=seed,
                group_controls=deepcopy(PREY), predator_controls=deepcopy(PREDATOR),
                presets=presets, generated=variants)

"""Editable graph recipes. Colour values are hundredths of the graph controls."""

from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
import json


@lru_cache(maxsize=1)
def _catalogue():
    return json.loads(files("framerudiments").joinpath("optical_recipes.json").read_text(encoding="utf-8"))


def recipe_names():
    """List stable identifiers without loading the renderer or audio."""
    return tuple(_catalogue())


def recipe(name, *, start_beat=None, duration_beats=1):
    """Return an independent editable graph, optionally timed against the project source clock."""
    graph = deepcopy(_catalogue()[name])
    if start_beat is not None:
        from .effect_graph_transition_timing import validate_transition_timing

        node = graph["nodes"][-1]
        if node["type"] != "transition":
            raise ValueError("Beat window requires a transition recipe")
        timing = dict(
            clock="source",
            repeat="once",
            start_beat=start_beat,
            duration_beats=duration_beats,
            preset="smoothstep",
        )
        validate_transition_timing(timing)
        node.pop("progress", None)
        node["timing"] = timing
    elif duration_beats != 1:
        raise ValueError("Specify a start beat for a timed transition")
    return graph


# Contrast, saturation, exposure in stops, warmth, gamma.
LOOKS = {
    "faded_print": (-18, -15, 4, 26, 8),
    "warm_negative": (9, -12, -6, 44, 13),
    "island_blue": (14, 23, 6, -28, 3),
    "soft_sky": (-12, -24, 14, -9, 24),
    "bright_apricot": (11, 4, 20, 23, 14),
    "poolside": (18, 32, 9, -17, 8),
    "red_rock": (25, 20, -7, 41, -6),
    "cold_ash": (14, -76, -5, -11, 2),
    "deep_water": (27, 13, -16, -33, 4),
    "sky_glass": (9, 24, 17, -31, 13),
    "brass_print": (21, -32, 2, 19, 1),
    "marquee": (34, 38, 21, -7, -4),
    "archival": (16, -18, -2, 7, -7),
    "day_balance": (7, 6, 3, 0, 2),
    "early_sun": (-8, -21, 7, 43, 17),
    "matte_stock": (-13, 7, -4, 14, 10),
    "peach": (2, 14, 12, 33, 8),
    "spring_air": (-3, 7, 17, -13, 19),
    "toasted": (32, 27, -8, 24, -3),
    "summer_fair": (12, 38, 11, 12, 5),
    "cool_window": (6, -18, 9, -25, 18),
    "toy_lens": (46, 31, -13, 11, -16),
    "hot_amber": (13, 20, 5, 67, 6),
    "harbour": (19, -9, -4, -41, 11),
    "city_silver": (38, -84, -14, -9, 6),
    "porcelain": (-17, -6, 19, 17, 26),
    "lilac_fog": (-24, -17, 8, -16, 19),
    "plum_shade": (27, 8, -15, -21, -7),
    "morning_lift": (-8, -11, 21, 25, 23),
    "soft_rose": (-14, 7, 10, 17, 15),
    "sage_leaf": (-12, -42, 4, -3, 6),
    "warm_toy": (36, 19, -11, 29, -11),
    "autumn_light": (19, 14, -2, 37, 3),
    "low_key": (31, -21, -32, -18, -14),
    "sparkling": (15, 11, 24, -14, 9),
    "hillside": (-18, -13, 11, 14, 18),
    "linen": (-7, -28, 13, 6, 16),
    "mist": (-23, -51, -5, -8, 11),
    "yellow_field": (16, 35, 14, 39, 10),
    "first_light": (11, 16, 27, 49, 21),
    "copper_sky": (29, 33, -13, 61, -8),
    "noon": (19, 20, 29, 23, 2),
    "night_ink": (42, -36, -31, -16, -12),
    "burnt_edge": (35, 22, -24, 53, -8),
    "old_postcard": (-11, -4, 13, 25, 11),
    "violet_evening": (3, -21, -6, -31, 8),
    "cold_morning": (-11, 7, 21, -31, 15),
    "milky_white": (-39, -44, 19, 2, 28),
    "silver_bark": (13, -100, 8, 3, 11),
    "cross_process": (49, 43, -7, -8, -12),
}


def colour_node(name, source="background", node_id="look"):
    """Build a fresh optical node for use in an effect graph."""
    fields = ("contrast", "saturation", "exposure", "warmth", "gamma")
    return {
        "id": node_id,
        "type": "optical",
        "inputs": [source],
        "optic": "grade",
        "optic_amount": 1,
        **{"optic_" + field: value / 100 for field, value in zip(fields, LOOKS[name], strict=True)},
    }


TITLES = ("flow", "warm_glow", "cool_glow", "bounce_left", "bounce_right", "pop", "tilt")


def title_graph(name, source="plate"):
    """One-second gestures on an existing RGBA text or cutout plate."""
    if name not in TITLES:
        raise ValueError("Unknown title motion")
    nodes = [{"id": source, "type": "source"}]
    if name.endswith("_glow"):
        nodes.append(
            dict(
                id="halo",
                type="optical",
                inputs=[source],
                optic="ember_outline" if name == "warm_glow" else "ice_outline",
                optic_keys={"optic_amount": [[0, 0], [0.3, 1], [0.8, 0.72], [1, 0]]},
            )
        )
    keys = {"opacity": [[0, 0], [0.15, 1], [0.84, 1], [1, 0]]}
    if name == "flow":
        keys["optic_y"] = [[0, 0.24], [0.28, 0], [0.7, 0], [1, -0.24]]
    if name.startswith("bounce"):
        sign = -1 if name == "bounce_left" else 1
        keys["optic_x"] = [[0, sign * 0.47], [0.22, -sign * 0.08], [0.37, sign * 0.03], [0.55, 0], [1, 0]]
    if name == "tilt":
        keys["optic_angle"] = [[0, -28], [0.25, 6], [0.5, 0], [0.83, 0], [1, 18]]
    if name == "pop":
        for axis in ("optic_scale_x", "optic_scale_y"):
            keys[axis] = [[0, 0.15], [0.24, 1.12], [0.38, 0.96], [0.48, 1], [0.82, 1], [1, 0.6]]
    nodes.append(
        dict(
            id="gesture",
            type="optical",
            inputs=[nodes[-1]["id"]],
            optic="transform",
            optic_keys=keys,
            optic_easing={k: ["smooth"] * (len(v) - 1) for k, v in keys.items()},
        )
    )
    return dict(nodes=nodes, output="gesture")

"""Continuous material controls, shared by admission and actual renderers.

Structural settings and clocks deliberately stay fixed. These are artistic
appearance controls, not a second weather, combustion or motion engine.
"""
from .io import fields, number


RAIN_CONTROL_RANGES = {
    "density": (0, 1), "shutter_seconds": (.001, 1 / 30),
    "fall_speed": (1, 60), "wind": (-20, 20),
}
WEATHER_CONTROL_RANGES = {"density": (0, 1), "blur": (0, 20), "contrast": (0, 4)}
FIRE_CONTROL_RANGES = {"glow": (0, 2), "flame_height": (.05, 1.5)}
LAYER_CONTROL_RANGES = {"drive": (0, 1), "progress": (0, 1), "opacity": (0, 1)}


def material_control_ranges(kind, method=None, *, palette=False):
    if kind == "water":
        from .hydro_weather import WATER_CONTROL_RANGES
        return dict(WATER_CONTROL_RANGES)
    if kind == "ice":
        return {"scale": (.25, 8), "turbulence": (0, 2), "glow": (0, 2)}
    if kind == "rain":
        return dict(RAIN_CONTROL_RANGES)
    if kind in {"fog", "snow"}:
        return {**WEATHER_CONTROL_RANGES, **({"particle_size": (.25, 4)} if kind == "snow" else {})}
    if kind == "fire":
        if method is not None and (not isinstance(method, str) or method not in {
                "footage", "sprites", "mantaflow", "stylized", "volume", "fluid_2d", "alcohol"}):
            raise ValueError("Unknown fire modulation method")
        result = dict(FIRE_CONTROL_RANGES)
        if method in {"stylized", "alcohol"}:
            result.update(scale=(.25, 8), turbulence=(0, 2))
        if method in {None, "footage", "sprites", "mantaflow"}:
            result["warmth"] = (0, 1)
        if palette and method != "alcohol":
            result["palette_vertical"] = (0, 1)
        return result
    raise ValueError("Material modulation requires water, rain, fog, snow, fire or ice")


def validate_material_controls(controls, ranges, label):
    fields(controls, set(ranges), label + " controls")
    return {key: number(value, label + " control " + key, minimum=ranges[key][0],
                        maximum=ranges[key][1]) for key, value in controls.items()}

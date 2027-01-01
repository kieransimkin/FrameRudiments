"""Explicit, evidence-bounded Filmora affine/keyframe candidate mapping.

The coordinate and clock hypotheses are named, not inferred from a clip.
Unsupported effects and unknown interpolation remain blockers.
"""
from fractions import Fraction

from .filmora_curve import number_token, parameter_curve
from ..video_clip import VideoGeometryAnimation, VideoPlacement

PROFILE = "canvas-clip-hermite"
CHANNELS = {"Scale_x": "scale_x", "Scale_y": "scale_y",
            "Position_x": "offset_x", "Position_y": "offset_y", "Rotation": "rotation"}
STATIC_ANCHORS = {"_Anchor_x", "_Anchor_y"}


def _coordinates(name, canvas):
    if name.startswith("Scale_"):
        return Fraction(1, 100), Fraction(0)
    if name.startswith("Position_"):
        factor = canvas[0 if name == "Position_x" else 1]
        return Fraction(factor), Fraction(-factor, 2)
    # Candidate: Filmora positive angles clockwise, native angles CCW.
    return Fraction(-1), Fraction(0)


def affine_candidate(effect, canvas):
    """Translate only explicit, observed transform properties to native geometry."""
    if (not isinstance(canvas, (tuple, list)) or len(canvas) != 2
            or any(type(v) is not int or not 16 <= v <= 7680 for v in canvas)):
        raise ValueError("Invalid Filmora transform canvas")
    params = effect.get("paramList")
    if not isinstance(params, list) or not 2 <= len(params) <= 9:
        raise ValueError("Unknown Filmora affine parameter count")
    static = {}
    for item in params:
        if not isinstance(item, dict) or set(item) != {"name", "fxParam"}:
            raise ValueError("Unknown Filmora affine parameter")
        name, data = item["name"], item["fxParam"]
        if (not isinstance(name, str) or name in static or name not in CHANNELS.keys() | STATIC_ANCHORS | {"dwValue", "EnableTransform"}
                or not isinstance(data, dict) or set(data) != {"paramType", "unValue"}
                or type(data["paramType"]) is not int):
            raise ValueError("Unknown or duplicate Filmora affine parameter")
        if name in CHANNELS or name in STATIC_ANCHORS:
            if data["paramType"] != 3:
                raise ValueError("Unknown Filmora affine scalar type")
            factor, shift = (Fraction(1), Fraction(0)) if name in STATIC_ANCHORS else _coordinates(name, canvas)
            static[name] = number_token(data["unValue"], name) * factor + shift
        else:
            expected = {"dwValue": 1186339, "EnableTransform": 1}[name]
            if data["paramType"] != 5 or type(data["unValue"]) is not int or data["unValue"] != expected:
                raise ValueError("Unknown Filmora affine flags")
            static[name] = expected
    if not {"dwValue", "EnableTransform"} <= static.keys():
        raise ValueError("Missing Filmora affine flags")
    geometry = {"scale": [float(static.get("Scale_x", 1)), float(static.get("Scale_y", 1))],
                "offset": [float(static.get("Position_x", 0)), float(static.get("Position_y", 0))],
                "rotation": float(static.get("Rotation", 0))}
    if STATIC_ANCHORS & static.keys():
        geometry["anchor"] = [float(static.get("_Anchor_x", Fraction(1, 2))),
                              float(static.get("_Anchor_y", Fraction(1, 2)))]
    raw_curves = effect.get("paramMapList", [])
    if not isinstance(raw_curves, list) or len(raw_curves) > len(CHANNELS):
        raise ValueError("Invalid Filmora affine curves")
    channels, hashes = {}, {}
    for row in raw_curves:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str) or name not in CHANNELS or name not in static or name in hashes:
            raise ValueError("Unknown, duplicate or unbound Filmora affine curve")
        factor, shift = _coordinates(name, canvas)
        channels[CHANNELS[name]], hashes[name] = parameter_curve(row, name, factor=factor, shift=shift)
    if channels:
        geometry["animation"] = {"clock": "clip", "channels": channels}
        VideoGeometryAnimation.from_spec(geometry["animation"])
    VideoPlacement.from_spec(geometry, canvas, canvas)
    return {"profile": PROFILE, "geometry": geometry, "curve_sha256": hashes,
            "status": "explicit-affine-candidate-editor-parity-unverified"}

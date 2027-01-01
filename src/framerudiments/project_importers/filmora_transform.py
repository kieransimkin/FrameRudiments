"""Explicit, evidence-bounded Filmora affine/keyframe candidate mapping.

The coordinate and clock hypotheses are named, not inferred from a clip.
Unsupported effects and unknown interpolation remain blockers.
"""
from decimal import Decimal
from hashlib import sha256
import json
import re
from fractions import Fraction

from ..io import parse_json
from ..keyframes import exact_rational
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


def _number(raw, label):
    if type(raw) is not int and not isinstance(raw, Decimal) and type(raw) is not float:
        raise ValueError(f"Invalid numeric Filmora {label}")
    return exact_rational(str(raw), label)


def _curve(row, name, canvas):
    if (not isinstance(row, dict) or set(row) != {"key", "name", "keyFrame"}
            or type(row["key"]) is not int or row["key"] != 3
            or not isinstance(row["keyFrame"], dict) or set(row["keyFrame"]) != {"parameter"}):
        raise ValueError("Unknown Filmora transform curve mapping")
    raw = row["keyFrame"]["parameter"]
    if not isinstance(raw, str) or not 1 <= len(raw) <= 65536:
        raise ValueError("Invalid Filmora transform curve parameter")
    parse_json(raw)  # Strict duplicate/nonfinite validation.
    data = json.loads(raw, parse_float=Decimal)
    if (not isinstance(data, dict) or set(data) != {"Version", "ParameterType", "keyframeSets", "MD5"}
            or type(data["Version"]) is not int or data["Version"] != 3
            or type(data["ParameterType"]) is not int or data["ParameterType"] != 0
            or not isinstance(data["MD5"], str) or not re.fullmatch(r"[0-9A-Fa-f]{32}", data["MD5"])):
        raise ValueError("Unknown Filmora transform curve schema")
    keys = data["keyframeSets"]
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Filmora transform curve key count exceeds native bounds")
    factor, shift = _coordinates(name, canvas)
    result = []
    for i, key in enumerate(keys):
        required = {"_time", "_value", "Interpolation"}
        if i:
            required.add("_leftDerivative")
        if i + 1 < len(keys):
            required.add("_rightDerivative")
        if (not isinstance(key, dict) or set(key) != required
                or type(key["Interpolation"]) is not int or key["Interpolation"] != 1):
            raise ValueError("Unknown Filmora transform interpolation or endpoint tangents")
        item = {"time": str(_number(key["_time"], "key time")),
                "value": str(_number(key["_value"], "key value") * factor + shift)}
        if i + 1 < len(keys):
            item.update(ease="hermite", out_tangent=str(_number(key["_rightDerivative"], "out tangent") * factor))
        if i:
            item["in_tangent"] = str(_number(key["_leftDerivative"], "in tangent") * factor)
        result.append(item)
    return {"keys": result}, sha256(raw.encode("utf-8")).hexdigest()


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
            static[name] = _number(data["unValue"], name) * factor + shift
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
        channels[CHANNELS[name]], hashes[name] = _curve(row, name, canvas)
    if channels:
        geometry["animation"] = {"clock": "clip", "channels": channels}
        VideoGeometryAnimation.from_spec(geometry["animation"])
    VideoPlacement.from_spec(geometry, canvas, canvas)
    return {"profile": PROFILE, "geometry": geometry, "curve_sha256": hashes,
            "status": "explicit-affine-candidate-editor-parity-unverified"}

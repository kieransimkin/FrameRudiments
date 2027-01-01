"""Exact observed Filmora interpolation-1 parameter curve decoding."""
from decimal import Decimal
from hashlib import sha256
import json
import re

from ..io import parse_json
from ..keyframes import exact_rational


def number_token(raw, label):
    if type(raw) is not int and not isinstance(raw, Decimal) and type(raw) is not float:
        raise ValueError(f"Invalid numeric Filmora {label}")
    return exact_rational(str(raw), label)


def parameter_curve(row, name, *, factor, shift):
    if (not isinstance(row, dict) or set(row) != {"key", "name", "keyFrame"}
            or row["name"] != name or type(row["key"]) is not int or row["key"] != 3
            or not isinstance(row["keyFrame"], dict) or set(row["keyFrame"]) != {"parameter"}):
        raise ValueError("Unknown Filmora parameter curve mapping")
    raw = row["keyFrame"]["parameter"]
    if not isinstance(raw, str) or not 1 <= len(raw) <= 65536:
        raise ValueError("Invalid Filmora parameter curve parameter")
    parse_json(raw)  # Strict duplicate/nonfinite validation.
    data = json.loads(raw, parse_float=Decimal)
    if (not isinstance(data, dict) or set(data) != {"Version", "ParameterType", "keyframeSets", "MD5"}
            or type(data["Version"]) is not int or data["Version"] != 3
            or type(data["ParameterType"]) is not int or data["ParameterType"] != 0
            or not isinstance(data["MD5"], str) or not re.fullmatch(r"[0-9A-Fa-f]{32}", data["MD5"])):
        raise ValueError("Unknown Filmora parameter curve schema")
    keys = data["keyframeSets"]
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Filmora parameter curve key count exceeds native bounds")
    result = []
    for i, key in enumerate(keys):
        required = {"_time", "_value", "Interpolation"}
        if i:
            required.add("_leftDerivative")
        if i + 1 < len(keys):
            required.add("_rightDerivative")
        if (not isinstance(key, dict) or set(key) != required
                or type(key["Interpolation"]) is not int or key["Interpolation"] != 1):
            raise ValueError("Unknown Filmora parameter interpolation or endpoint tangents")
        item = {"time": str(number_token(key["_time"], "key time")),
                "value": str(number_token(key["_value"], "key value") * factor + shift)}
        if i + 1 < len(keys):
            item.update(ease="hermite", out_tangent=str(number_token(key["_rightDerivative"], "out tangent") * factor))
        if i:
            item["in_tangent"] = str(number_token(key["_leftDerivative"], "in tangent") * factor)
        result.append(item)
    return {"keys": result}, sha256(raw.encode("utf-8")).hexdigest()

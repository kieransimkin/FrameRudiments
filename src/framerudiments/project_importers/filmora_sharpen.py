"""Explicit Filmora signed sharpen and observed inactive colour-chain mapping."""
import re

from ..io import number
from .filmora_basic import GUID, _digest, _guid, _userdata

PROFILE = "signed-binomial-sharpen"
SHARPEN_ID = "616D7BAC-39DB-415A-9EEA-798678A43617"
WHEEL_ID = "5C720A04-AC9C-4DF3-811D-EDB3C1B0D14A"
MATCH_ID = "779373A8-DBFA-41CD-BD17-741C46015D49"
DISPLAYS = {SHARPEN_ID: "Sharpen", WHEEL_ID: "ColorWheel", MATCH_ID: "matchcolorV2"}


def sharpen_candidate(effect, *, wheel_profile=None):
    """Only accept known metadata and schemas; authored wheels require their own profile."""
    if not isinstance(effect, dict):
        raise ValueError("Unknown colour-chain payload")
    eid = effect.get("id")
    allowed = {"id", "display", "type", "placeholder", "placeholderStatus",
               "thisUId", "userData", "enable", "paramList"}
    if (eid not in DISPLAYS or set(effect) - allowed or effect.get("display") != DISPLAYS[eid]
            or type(effect.get("type")) is not int or effect["type"] != 3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"] != 0 or not isinstance(effect.get("thisUId"), str)
            or not re.fullmatch(GUID, effect["thisUId"]) or type(effect.get("enable", True)) is not bool):
        raise ValueError("Unknown sharpen/colour-chain metadata")
    data = _userdata(effect.get("userData"))
    if (not {3, 7} <= set(data) <= {3, 7, 130, 36878} or not _guid(data[3], True)
            or data[7] != b"\x01" or data.get(130, b"{}") != b"{}"
            or data.get(36878, b"0\0") != b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown sharpen/colour-chain userdata")
    params = effect.get("paramList", [])
    if not isinstance(params, list) or len(params) > 9:
        raise ValueError("Unknown sharpen/colour-chain parameter list")
    values = {}
    for p in params:
        if (not isinstance(p, dict) or set(p) != {"name", "fxParam"} or not isinstance(p["name"], str)
                or p["name"] in values or not isinstance(p["fxParam"], dict)
                or set(p["fxParam"]) != {"paramType", "unValue"}):
            raise ValueError("Unknown sharpen/colour-chain parameter")
        name, param = p["name"], p["fxParam"]
        if name == "version" and eid == WHEEL_ID:
            if type(param["paramType"]) is not int or param["paramType"] != 5 or type(param["unValue"]) is not int or param["unValue"] != 1:
                raise ValueError("Unknown colour wheel version")
            values[name] = 1
        else:
            if type(param["paramType"]) is not int or param["paramType"] != 3:
                raise ValueError("Unknown sharpen/colour-chain numeric type")
            values[name] = number(param["unValue"], name, minimum=-10000, maximum=10000)
    enabled = effect.get("enable", True)
    if eid == SHARPEN_ID:
        if set(values) not in (set(), {"amount"}) or not -100 <= values.get("amount", 0) <= 100:
            raise ValueError("Unknown signed sharpen amount")
        strength = values.get("amount", 0) / 100 if enabled else 0
        native = {"strength": strength}
    elif eid == WHEEL_ID:
        from ..color_wheels import validate_color_wheels
        from .filmora_wheels import PROFILE as WHEEL_PROFILE
        if set(values) == {"version"}:
            native = {} if wheel_profile == WHEEL_PROFILE else None
        elif wheel_profile == WHEEL_PROFILE and set(values) == {"version", "gain_lightness", "gain_red",
                                                               "gain_green", "gain_blue", "gain_hue", "gain_saturation"}:
            mapped = {k: values["gain_"+k] for k in ("red", "green", "blue", "hue", "saturation")}
            mapped["exposure"] = values["gain_lightness"]
            native = validate_color_wheels({"gain": mapped})
            if not enabled:
                native = {}
        else:
            raise ValueError("Active or unknown colour wheel parameters need mapping")
    else:
        if enabled or set(values) != {f"f{i}" for i in range(9)}:
            raise ValueError("Active or unknown colour match parameters need mapping")
        native = None
    return {"profile": PROFILE, "payload_sha256": _digest(effect), "enabled": enabled,
            "status": "explicit-candidate-editor-parity-unverified", "native": native}

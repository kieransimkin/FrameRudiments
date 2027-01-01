"""Observed global Filmora AdjustColor candidate, not a qualified shader mapping."""
import math
import re
from fractions import Fraction

from .filmora_basic import GUID, _digest, _guid, _userdata
from ..color_correction import ColorCorrectionAnimation, HUE_BANDS, validate_color_correction
from .filmora_curve import parameter_curve

ADJUST_ID = "662E16ED-4524-4D13-AAE9-11DBA0C63E17"
PROFILE = "global-sdr-controls"
SELECTIVE_PROFILE = "selective-hsl-sdr-controls"
ANIMATED_PROFILE = "animated-hsl-sdr-controls"
PROFILES = (PROFILE, SELECTIVE_PROFILE, ANIMATED_PROFILE)
FLAGS = {"bEnableNewHSL": 2, "bEnableNewColor": 1, "bEnableNewLight": 1,
         "bEnableColor": 1, "bEnableWB": 1, "bEnableLight": 1, "bEnableLUT": 1,
         "bEnableHSL": 1, "bEnableVignette": 1, "bEnableAutoColor": 1}
REQUIRED_FLAGS = {"bEnableNewHSL", "bEnableNewColor", "bEnableNewLight", "bEnableColor",
                  "bEnableWB", "bEnableHSL", "bEnableAutoColor"}
SLIDERS = {"u_contrast":"contrast", "u_saturation":"saturation", "u_exposure":"exposure",
           "u_temperature":"warmth", "u_tint":"tint", "u_vibrance":"vibrance",
           "u_brightness":"brightness", "u_highLight":"highlights", "u_shadow":"shadows",
           "u_whiteLevel":"white_level", "u_blackLevel":"black_level"}


SELECTIVE_SLIDERS = {f"{band.capitalize()}_{suffix}": f"{band}_{control}"
                     for band in HUE_BANDS
                     for suffix,control in (("hueVal","hue"),("satVal","saturation"),("brightnessVal","lightness"))}


def color_candidate(effect, *, profile=PROFILE):
    if profile not in PROFILES:
        raise ValueError("Unknown Filmora color candidate profile")
    slider_map = SLIDERS if profile == PROFILE else {**SLIDERS, **SELECTIVE_SLIDERS}
    allowed = {"display", "id", "type", "thisUId", "placeholder", "placeholderStatus",
               "paramList", "paramMapList", "userData"}
    if (not isinstance(effect, dict) or set(effect) - allowed or effect.get("id") != ADJUST_ID
            or effect.get("display") != "AdjustColor" or type(effect.get("type")) is not int or effect["type"] != 3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"] != 0 or not isinstance(effect.get("thisUId"), str)
            or not re.fullmatch(GUID, effect["thisUId"])
            or (profile != ANIMATED_PROFILE and effect.get("paramMapList", []) != [])):
        raise ValueError("Unknown or animated Filmora color metadata")
    data = _userdata(effect.get("userData"))
    if (not {3,7} <= set(data) <= {3,7,130,36878} or not _guid(data[3], True)
            or data[7] != b"\x01" or data.get(130,b"{}") != b"{}"
            or data.get(36878,b"0\0") != b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown Filmora color userdata")
    rows = effect.get("paramList")
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(FLAGS)+len(slider_map):
        raise ValueError("Unknown or selective Filmora color parameters")
    flags, sliders = {}, {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"name","fxParam"}:
            raise ValueError("Invalid Filmora color parameter")
        name, data = row["name"], row["fxParam"]
        if (not isinstance(name,str) or name in flags or name in sliders
                or not isinstance(data,dict) or set(data) != {"paramType","unValue"}
                or type(data["paramType"]) is not int):
            raise ValueError("Invalid or duplicate Filmora color parameter")
        value = data["unValue"]
        if name in FLAGS:
            if data["paramType"] != 5 or type(value) is not int or value != FLAGS[name]:
                raise ValueError("Unknown Filmora color feature flag")
            flags[name] = value
        elif name in slider_map:
            if (data["paramType"] != 3 or type(value) not in (int,float)
                    or not math.isfinite(value) or not -100 <= value <= 100):
                raise ValueError("Filmora color slider outside observed range")
            sliders[name] = value
        else:
            raise ValueError("Unmapped selective or unknown Filmora color parameter")
    if not REQUIRED_FLAGS <= flags.keys():
        raise ValueError("Missing observed Filmora color flags")
    native = validate_color_correction({slider_map[name]:value/100 for name,value in sliders.items()})
    result = {"profile":profile, "payload_sha256":_digest(effect), "raw_flags":flags,
              "raw_sliders":sliders, "native":native, "status":"explicit-sdr-color-candidate-editor-parity-unverified"}
    rows = effect.get("paramMapList", [])
    if not isinstance(rows, list) or len(rows) > len(slider_map):
        raise ValueError("Invalid Filmora color curves")
    if rows:
        channels, hashes = {}, {}
        for row in rows:
            name = row.get("name") if isinstance(row, dict) else None
            if not isinstance(name, str) or name not in sliders or name not in slider_map or name in hashes:
                raise ValueError("Unknown, duplicate or unbound Filmora color curve")
            channels[slider_map[name]], hashes[name] = parameter_curve(
                row, name, factor=Fraction(1,100), shift=Fraction(0))
        animation = {"clock":"clip", "channels":channels}
        ColorCorrectionAnimation.from_spec(animation)
        result.update(animation=animation, curve_sha256=hashes)
    return result

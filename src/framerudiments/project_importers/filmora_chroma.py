"""Narrow explicit Filmora RGB24 key candidate; editor parity unverified."""
import re

from .filmora_basic import GUID, _digest, _guid, _userdata
from ..video_clip import validate_source_key

CHROMA_ID = "A7B7429B-0DDA-46C0-8574-6FD16233F896"
PROFILE = "rgb24-rms-edge"
PEDESTAL_PROFILE = "rgb24-rms-edge-pedestal"
PROFILES = (PROFILE, PEDESTAL_PROFILE)
# The optional profile explicitly supplies these hypotheses for omitted slider
# values. A fully specified disabled source payload exposed these values.
DEFAULTS = {"tolerance": 32, "pedestal": 0, "feather": 0, "thickness": 0, "spill_suppression": 9}
LIMITS = {"color": (0, 0xffffff), "tolerance": (0, 100), "pedestal": (0, 100),
          "feather": (0, 100), "thickness": (-64, 64), "spill_suppression": (0, 100)}


def chroma_candidate(effect, *, profile=PROFILE):
    if profile not in PROFILES:
        raise ValueError("Unknown Filmora chroma candidate profile")
    allowed = {"display", "id", "type", "thisUId", "enable", "placeholder", "placeholderStatus",
               "paramList", "paramMapList", "userData"}
    if (not isinstance(effect, dict) or set(effect) - allowed or effect.get("id") != CHROMA_ID
            or effect.get("display") != "ChromeKeyV2" or type(effect.get("type")) is not int or effect["type"] != 3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"] != 0 or not isinstance(effect.get("thisUId"), str)
            or not re.fullmatch(GUID, effect["thisUId"]) or type(effect.get("enable", True)) is not bool
            or effect.get("paramMapList", []) != []):
        raise ValueError("Unknown or animated Filmora chroma metadata")
    data = _userdata(effect.get("userData"))
    if (not {3, 7} <= set(data) <= {3, 7, 130, 36878} or not _guid(data[3], True)
            or data[7] != b"\x01" or data.get(130, b"{}") != b"{}"
            or data.get(36878, b"0\0") != b"0\0" or (36878 in data and 130 not in data)):
        raise ValueError("Unknown Filmora chroma userdata")
    raw = effect.get("paramList", [])
    if not isinstance(raw, list) or len(raw) > len(LIMITS):
        raise ValueError("Invalid Filmora chroma parameter list")
    params = {}
    for row in raw:
        if (not isinstance(row, dict) or set(row) != {"name", "fxParam"}
                or not isinstance(row["name"], str) or row["name"] not in LIMITS or row["name"] in params):
            raise ValueError("Unknown or duplicate Filmora chroma parameter")
        name, value = row["name"], row["fxParam"]
        if (not isinstance(value, dict) or set(value) != {"paramType", "unValue"}
                or type(value["paramType"]) is not int or value["paramType"] != 5
                or type(value["unValue"]) is not int or not LIMITS[name][0] <= value["unValue"] <= LIMITS[name][1]):
            raise ValueError("Unmapped Filmora chroma parameter type or range")
        params[name] = value["unValue"]
    evidence = {"profile": profile, "payload_sha256": _digest(effect), "raw_parameters": params,
                "enabled_flag": effect.get("enable"), "status": "editor-parity-unverified"}
    if effect.get("enable") is False:
        return {**evidence, "native": None, "status": "explicit-disabled-chroma-candidate"}
    if "color" not in params:
        raise ValueError("Active Filmora chroma effect has no packed color")
    values = {**DEFAULTS, **params}
    if values["pedestal"] and profile == PROFILE:
        raise ValueError("Nonzero Filmora chroma pedestal needs a distinct native mapping candidate")
    native = native_key_from_values(values, profile=profile)
    return {**evidence, "native": native,
            "hypothesized_defaults": {k: v for k, v in DEFAULTS.items() if k not in params},
            "status": "explicit-rgb24-native-key-candidate"}


def native_key_from_values(values, *, profile=PEDESTAL_PROFILE):
    """Shared RGB24 native comparison, never vendor shader equivalence."""
    if profile not in PROFILES or (values["pedestal"] and profile==PROFILE):
        raise ValueError("Unsupported native chroma comparison profile")
    native = {"key_color": f"#{values['color']:06x}", "key_space": "rgb",
              "tolerance": values["tolerance"] / 100, "softness": 0,
              "edge_expand": values["thickness"], "edge_feather": values["feather"],
              "despill": values["spill_suppression"] / 100}
    if profile == PEDESTAL_PROFILE and values["pedestal"]:
        # Formula and softness are explicit native hypotheses, not an
        # assertion of Wondershare's unpublished offset algorithm.
        native["matte_pedestal"] = values["pedestal"] / 100
        native["softness"] = .1
    validate_source_key(native, (16, 16))
    return native


AUTO_ENHANCE_ID = "45D9AD95-4F03-4B2F-A8C7-8F7817B73FA4"


def neutral_auto_enhance(effect):
    allowed = {"display", "id", "type", "thisUId", "placeholder", "placeholderStatus",
               "paramList", "paramMapList", "userData"}
    if (not isinstance(effect, dict) or set(effect) - allowed or effect.get("id") != AUTO_ENHANCE_ID
            or effect.get("display") != "AutoEnhance" or type(effect.get("type")) is not int or effect["type"] != 3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"] != 0 or not isinstance(effect.get("thisUId"), str)
            or not re.fullmatch(GUID, effect["thisUId"]) or effect.get("paramMapList", []) != []
            or _digest(effect.get("paramList")) != _digest([{"name": "amount", "fxParam": {"paramType": 3, "unValue": 0.0}}])):
        raise ValueError("Active, animated or unknown AutoEnhance effect")
    data = _userdata(effect.get("userData"))
    if set(data) != {3, 7} or not _guid(data[3], True) or data[7] != b"\x01":
        raise ValueError("Unmapped AutoEnhance userdata")
    return {"payload_sha256": _digest(effect), "status": "explicit-zero-auto-enhance-candidate", "native": None}

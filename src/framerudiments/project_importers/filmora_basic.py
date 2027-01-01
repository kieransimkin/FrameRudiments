"""Observed Filmora Basic defaults and non-rendering candidate metadata.

Exact payload shapes only: identifiers alone, unknown bytes and enabled AI
features do not make a native no-op. Source path strings are never followed.
The result is a candidate profile, not a Filmora pixel-parity qualification.
"""
import base64
from hashlib import sha256
import json
import re

from ..io import parse_json

GUID = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
CROP_ID = "video/effect/crop-pan-zoom"
TRANSFORM_ID = "video/effect/transform"
OBSERVED_VISUAL_METADATA_FIELDS = {
    "backgroundFillBluredness", "placeholder", "placeholderStatus", "image_denoise",
    "stabilization", "stabilizeAnalysisData", "face_cluster", "video_cloud_algorithm", "userData",
    "intelligenceSegmentSerializeToJson", "maskFileName",
}


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _userdata(raw):
    if not isinstance(raw, list) or len(raw) > 64:
        raise ValueError("Invalid Basic/clip userdata list")
    out = {}
    for item in raw:
        if (not isinstance(item, dict) or set(item) != {"key", "size", "data"}
                or type(item["key"]) is not int or item["key"] in out
                or type(item["size"]) is not int or not 0 <= item["size"] <= 65536
                or not isinstance(item["data"], str) or len(item["data"]) > 90000):
            raise ValueError("Unknown or duplicate userdata entry")
        try:
            value = base64.b64decode(item["data"], validate=True)
        except ValueError as exc:
            raise ValueError("Invalid userdata base64") from exc
        if len(value) != item["size"]:
            raise ValueError("Userdata declared size differs from bytes")
        out[item["key"]] = value
    return out


def _guid(value, padded):
    if padded:
        if len(value) != 64 or value[38:] != b"\0" * 26:
            return False
        value = value[:38]
    try:
        return bool(re.fullmatch(r"\{" + GUID + r"\}", value.decode("ascii")))
    except UnicodeDecodeError:
        return False


def _default_effect(effect, eid):
    allowed = {"display", "id", "type", "placeholder", "placeholderStatus", "thisUId", "userData",
               "paramList", "paramMapList"}
    if (not isinstance(effect, dict) or set(effect) - allowed or effect.get("id") != eid
            or effect.get("display") != eid.rsplit("/", 1)[-1]
            or type(effect.get("type")) is not int or effect["type"] != 3
            or effect.get("placeholder") is not False or type(effect.get("placeholderStatus")) is not int
            or effect["placeholderStatus"] != 0 or not isinstance(effect.get("thisUId"), str)
            or not re.fullmatch(GUID, effect["thisUId"]) or effect.get("paramMapList", []) != []):
        raise ValueError("Basic effect has unsupported/animated metadata")
    params = effect.get("paramList", [])
    if eid == CROP_ID:
        if params != []:
            raise ValueError("Crop/pan/zoom has authored parameters")
        permitted = {3, 7, 130}
    else:
        if not isinstance(params, list) or len(params) != 2:
            raise ValueError("Transform is not the observed explicit default")
        expected = {"dwValue": 1186339, "EnableTransform": 1}
        for param in params:
            if not isinstance(param, dict) or set(param) != {"name", "fxParam"}:
                raise ValueError("Unexpected transform parameter")
            name, data = param["name"], param["fxParam"]
            if (not isinstance(name, str) or name not in expected or not isinstance(data, dict)
                    or set(data) != {"paramType", "unValue"} or type(data["paramType"]) is not int
                    or data["paramType"] != 5 or type(data["unValue"]) is not int
                    or data["unValue"] != expected.pop(name)):
                raise ValueError("Transform is not the observed explicit default")
        permitted = {3, 7, 130, 15005, 36878}
    userdata = _userdata(effect.get("userData"))
    required = permitted - {130}
    if not required <= set(userdata) <= permitted or not _guid(userdata[3], True) or userdata[7] != b"\x01":
        raise ValueError("Basic effect has unrecognized userdata")
    if 130 in userdata and userdata[130] != b"{}":
        raise ValueError("Basic effect has nonempty userdata settings")
    if eid == TRANSFORM_ID and (userdata[15005] != b"1.0" or userdata[36878] != b"1\0"):
        raise ValueError("Transform has unknown userdata settings")


def crop_profile(effect):
    """Report the exact crop payload identity without guessing opaque settings."""
    try:
        _default_effect(effect, CROP_ID)
        status = "observed-neutral-crop-candidate"
    except ValueError as exc:
        status = str(exc)
    def names(field):
        raw = effect.get(field, [])
        return [row.get("name") for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []
    return {"status": status, "payload_sha256": _digest(effect),
            "parameter_names": names("paramList"), "curve_names": names("paramMapList")}


def default_basic_candidate(clip, *, transform_profile=None, canvas=None, chroma_profile=None, color_profile=None, tone_curve_profile=None, hue_curve_profile=None, sharpen_profile=None, wheel_profile=None, hdr_profile=None, effects_profile=None, effect_assets=None):
    chains = clip.get("effectChainList", [])
    if chains == []:
        return {"profile": "no-effect-chain", "payload_sha256": _digest(chains)}
    if not isinstance(chains, list) or len(chains) > 8:
        raise ValueError("Unexpected visual effect chain count")
    seen = set()
    transform = None
    chroma = None
    color = None
    rgb_curves = None
    hue_curves = None
    sharpen = None
    inactive_color = []
    wheels = None
    hdr = None
    clip_effects = []
    basic_effect_ids = [CROP_ID, TRANSFORM_ID]
    source_order = []
    inactive_follow = []
    for index, chain in enumerate(chains):
        if not isinstance(chain, dict) or set(chain) != {"name", "effectList"}:
            raise ValueError("Unknown effect-chain metadata")
        name = chain["name"]
        if not isinstance(name, str) or name in seen:
            raise ValueError("Duplicate or invalid effect chain")
        seen.add(name)
        if index == 0 and name == "Basic":
            effects = chain["effectList"]
            if not isinstance(effects, list) or len(effects) not in (2,3):
                raise ValueError("Unknown Basic effect ordering")
            _default_effect(effects[0], CROP_ID)
            if len(effects)==3 and transform_profile is None:
                raise ValueError("Unknown Basic effect ordering")
            if transform_profile is None:
                _default_effect(effects[1], TRANSFORM_ID)
            else:
                from .filmora_transform import PROFILE, affine_candidate
                if transform_profile != PROFILE:
                    raise ValueError("Unknown Filmora transform candidate profile")
                # Validate all non-affine payload and userdata with the existing
                # strict validator. The original complete affine payload is
                # separately validated by the named candidate.
                original = effects[1]
                if not isinstance(original, dict):
                    raise ValueError("Invalid Filmora transform effect")
                neutral = dict(original, paramList=[
                    {"name": "dwValue", "fxParam": {"paramType": 5, "unValue": 1186339}},
                    {"name": "EnableTransform", "fxParam": {"paramType": 5, "unValue": 1}}],
                    paramMapList=[])
                _default_effect(neutral, TRANSFORM_ID)
                if len(effects)==3:
                    from .filmora_reactive_effects import PROFILE as REACTIVE_PROFILE
                    from .filmora_shadow import split_shadow, disabled_inner, INNER_ID
                    from ..clip_optics import validate_clip_optics
                    if effects_profile!=REACTIVE_PROFILE:
                        raise ValueError("Filmora Basic shadow requires explicit reactive comparison profile")
                    original,shadow=split_shadow(original)
                    if shadow is None:
                        raise ValueError("Missing active Basic drop shadow")
                    clip_effects.extend([shadow,disabled_inner(effects[2])])
                    basic_effect_ids.append(INNER_ID)
                    validate_clip_optics([shadow["native"]],canvas)
                transform = affine_candidate(original, canvas)
        elif index > 0 and name == "BasicFollow" and chroma_profile is not None and chain["effectList"] != []:
            from .filmora_chroma import PROFILES, CHROMA_ID, AUTO_ENHANCE_ID, chroma_candidate, neutral_auto_enhance
            effects = chain["effectList"]
            if chroma_profile not in PROFILES or not isinstance(effects, list) or not 1 <= len(effects) <= 2:
                raise ValueError("Unknown Filmora chroma candidate or BasicFollow effect ordering")
            followed = set()
            for effect in effects:
                eid = effect.get("id") if isinstance(effect, dict) else None
                if eid in followed or eid not in (CHROMA_ID, AUTO_ENHANCE_ID):
                    raise ValueError("Unknown or duplicate BasicFollow effect")
                followed.add(eid)
                if eid == CHROMA_ID:
                    chroma = chroma_candidate(effect, profile=chroma_profile)
                    if chroma["native"] is not None:
                        source_order.append("chroma_key")
                else:
                    inactive_follow.append(neutral_auto_enhance(effect))
        elif index > 0 and name == "Color" and (color_profile is not None or tone_curve_profile is not None
                       or hue_curve_profile is not None or sharpen_profile is not None or wheel_profile is not None or hdr_profile is not None) and chain["effectList"] != []:
            from .filmora_color import ADJUST_ID, PROFILES, color_candidate
            from .filmora_rgbcurve import PROFILE as RGB_PROFILE, RGB_ID, rgb_curve_candidate
            from .filmora_huecurve import PROFILE as HUE_PROFILE, HUE_ID, hue_curve_candidate
            from .filmora_sharpen import PROFILE as SHARP_PROFILE, SHARPEN_ID, WHEEL_ID, MATCH_ID, sharpen_candidate
            from .filmora_wheels import PROFILE as WHEEL_PROFILE, wheel_candidate
            from .filmora_hdr import PROFILE as HDR_PROFILE, HDR_ID, hdr_candidate
            order = (ADJUST_ID, SHARPEN_ID, HUE_ID, RGB_ID, WHEEL_ID, MATCH_ID, HDR_ID)
            color_seen = set()
            effects = chain["effectList"]
            if not isinstance(effects,list) or not 1<=len(effects)<=len(order):
                raise ValueError("Unknown Filmora color profile or Color-chain ordering")
            for effect in effects:
                eid = effect.get("id") if isinstance(effect,dict) else None
                if eid not in order or eid in color_seen:
                    raise ValueError("Unmapped Color effect or unsupported Color-chain order")
                color_seen.add(eid)
                # Preserve original order; disabled/default tail candidates keep their identity.
                if (eid == ADJUST_ID and color_profile in PROFILES and color is None):
                    color = color_candidate(effect,profile=color_profile)
                elif eid == SHARPEN_ID and sharpen_profile == SHARP_PROFILE:
                    sharpen = sharpen_candidate(effect)
                elif eid == HDR_ID and hdr_profile == HDR_PROFILE:
                    hdr = hdr_candidate(effect)
                elif eid == WHEEL_ID and wheel_profile == WHEEL_PROFILE:
                    wheels = wheel_candidate(effect)
                elif eid in (WHEEL_ID, MATCH_ID) and sharpen_profile == SHARP_PROFILE:
                    inactive_color.append(sharpen_candidate(effect))
                elif eid == HUE_ID and hue_curve_profile == HUE_PROFILE and hue_curves is None:
                    hue_curves = hue_curve_candidate(effect)
                elif eid == RGB_ID and tone_curve_profile == RGB_PROFILE and rgb_curves is None:
                    rgb_curves = rgb_curve_candidate(effect)
                else:
                    raise ValueError("Unmapped Color effect or unsupported Color-chain order")
                records = {ADJUST_ID: ("color_correction", color), SHARPEN_ID: ("source_sharpen", sharpen),
                           HUE_ID: ("hue_curves", hue_curves), RGB_ID: ("tone_curves", rgb_curves),
                           WHEEL_ID: ("color_wheels", wheels), HDR_ID: ("zone_grade", hdr)}
                field, record = records.get(eid, (None, None))
                if record is not None and record.get("native") is not None:
                    source_order.append(field)
        elif index > 0 and name == "Effect" and effects_profile is not None and chain["effectList"] != []:
            from .filmora_effects import PROFILES as EFFECTS_PROFILES, effect_candidate
            from ..clip_optics import validate_clip_optics
            effects=chain["effectList"]
            if effects_profile not in EFFECTS_PROFILES or not isinstance(effects,list) or not 1<=len(effects)<=16:
                raise ValueError("Unknown visual effect candidate or chain length")
            if any(ch["name"] in ("Color","BasicFollow") and ch["effectList"] for ch in chains[index+1:]):
                raise ValueError("Unsupported post-placement effect ordering")
            clip_effects.extend(effect_candidate(effect,canvas,profile=effects_profile,assets=effect_assets) for effect in effects)
            if any(e.get("requires_source_matte") for e in clip_effects) and not (chroma and chroma.get("native")):
                raise ValueError("Subject outline needs a validated active source chroma matte")
            validate_clip_optics([e["native"] for e in clip_effects if e["native"] is not None],canvas)
        elif index > 0 and name in {"Effect", "Color", "BasicFollow", "Mask", "_wes_hold_effectchain_"}:
            if chain["effectList"] != []:
                raise ValueError("Nonempty other effect chain requires mapping")
        else:
            raise ValueError("Unknown effect chain or paint order")
    if "Basic" not in seen:
        raise ValueError("Missing Basic effect chain")
    return {"profile": "observed-explicit-basic-default-candidate", "payload_sha256": _digest(chains),
            "effect_ids": basic_effect_ids,
            **({"source_effect_order": source_order} if source_order else {}),
            **({"inactive_basicfollow": inactive_follow} if inactive_follow else {}),
            **({"profile": "observed-affine-transform-candidate", "transform": transform} if transform else {}),
            **({"chroma": chroma} if chroma is not None else {}),
            **({"color": color} if color is not None else {}),
            **({"tone_curves": rgb_curves} if rgb_curves is not None else {}),
            **({"hue_curves": hue_curves} if hue_curves is not None else {}),
            **({"sharpen": sharpen} if sharpen is not None else {}),
            **({"inactive_color": inactive_color} if inactive_color else {}),
            **({"color_wheels": wheels} if wheels is not None else {}),
            **({"zone_grade": hdr} if hdr is not None else {}),
            **({"clip_effects": clip_effects} if clip_effects else {})}


def _disabled_ai(value, expected):
    try:
        raw = parse_json(value.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Invalid disabled AI userdata") from exc
    if not isinstance(raw, dict) or set(raw) != {"effectList"} or not isinstance(raw["effectList"], list):
        raise ValueError("Unknown AI userdata root")
    ids = []
    for effect in raw["effectList"]:
        if (not isinstance(effect, dict) or set(effect) != {"id", "enable", "paramList", "userData"}
                or effect["enable"] is not False or effect["userData"] != []
                or not isinstance(effect["paramList"], list) or len(effect["paramList"]) != 1):
            raise ValueError("AI effect is enabled or uses unknown options")
        item = effect["paramList"][0]
        if not isinstance(item, dict) or set(item) != {"name", "fxParam"} or item["name"] != "OriginPath":
            raise ValueError("Unknown disabled AI parameter")
        param = item["fxParam"]
        if (not isinstance(param, dict) or set(param) != {"paramType", "unValue", "valid"}
                or param["paramType"] != 6 or param["valid"] is not True
                or not isinstance(param["unValue"], str) or len(param["unValue"]) > 4096):
            raise ValueError("Unknown disabled AI path metadata")
        ids.append(effect["id"])
    if ids != expected:
        raise ValueError("Unknown disabled AI effect identities")


def disabled_cutout_candidate(clip,data,source_archive,cutout_profile=None):
    fields={"intelligenceSegmentSerializeToJson","maskFileName"}
    if not (fields.intersection(clip) or 30316 in data):
        return None
    if not fields<=set(clip) or 30316 not in data or not isinstance(clip["intelligenceSegmentSerializeToJson"],str) or len(clip["intelligenceSegmentSerializeToJson"])>262144:
        raise ValueError("Unmapped segmentation metadata or missing original mask")
    state=parse_json(clip["intelligenceSegmentSerializeToJson"])
    if isinstance(state,dict) and state.get("enable") is True:
        from .filmora_cutout import active_cutout_candidate
        return active_cutout_candidate(clip,data,source_archive,cutout_profile)
    if not isinstance(state,dict) or state.get("enable") is not False:
        raise ValueError("Unknown cutout enable state")
    expected={"version":"2.0","enable":False,"feather":0.0,"boarder":0.0,"invert_mask":False,
              "color_r":85,"color_g":229,"color_b":197,"color_a":127,"working_mode":2,"preview_mode":1,
              "fr.den":1,"fr.num":60,"fr.duration":166667}
    other={"inpoint","outpoint","current_inpoint","current_outpoint","interactive_infos","section_infos"}
    if (set(state)!=set(expected)|other or any(_digest(state[k])!=_digest(v) for k,v in expected.items())
            or any(type(state[k]) is not int for k in ("inpoint","outpoint","current_inpoint","current_outpoint"))
            or not 0<=state["inpoint"]<state["outpoint"] or state["current_inpoint"]!=state["inpoint"]
            or state["current_outpoint"]!=state["outpoint"] or not all(isinstance(state[k],list) and len(state[k])<=4096 for k in ("interactive_infos","section_infos"))):
        raise ValueError("Unmapped disabled cutout controls")
    metadata=parse_json(data[30316].decode("utf-8"))
    if not isinstance(metadata,dict) or set(metadata)!={"smart_cutout"} or not isinstance(metadata["smart_cutout"],str):
        raise ValueError("Unmapped smart cutout preset metadata")
    preset=parse_json(metadata["smart_cutout"])
    expected_preset={"effect_payment_attri":"standard","effect_slug_name":"Flashing_Border","extra_data":{"is_feature_enabled":False},
        "panel_effect_module":"smart_cutout","primary_category":"subject_smart_cutout_preset","primary_category_id":809530,
        "res_id":"59903122","second_category":"","second_category_id":0,"third_category":"","third_category_id":0}
    if _digest(preset)!=_digest(expected_preset):
        raise ValueError("Unmapped or active smart cutout preset")
    if source_archive is None:
        raise ValueError("Disabled cutout needs original archive mask validation")
    from .filmora_ivos import decode_ivos
    _,mask=decode_ivos(source_archive,clip["maskFileName"])
    if mask["flag"]!=0:
        raise ValueError("Disabled cutout conflicts with stored mask flag")
    return {"policy":"explicit-disabled-cutout","mask":mask,"state_sha256":_digest(state),"preset_sha256":_digest(preset),
            "applied":False,"output_parity":"unverified"}


def visual_metadata_candidate(clip, timeline_id,source_archive=None,cutout_profile=None):
    # Values observed in the default-only real clips. Unknown keys or
    # non-default status remain explicit blockers even when names resemble metadata.
    expected = {"backgroundFillBluredness": 20, "placeholder": False, "placeholderStatus": 0,
                "stabilizeAnalysisData": None,
                "image_denoise": {"cache_mode": 0, "sigma": 20.0, "status": 0, "version": 1.0},
                "stabilization": {"cache_mode": 0, "smooth": 5.0, "status": 0, "version": 1.0},
                "face_cluster": {"cache_mode": 0, "status": 0, "version": 1.0},
                "video_cloud_algorithm": {"info": [{"type": "video"}], "version": 1}}
    for key, value in expected.items():
        if key in clip and _digest(clip[key]) != _digest(value):
            raise ValueError(f"Non-default visual metadata: {key}")
    data={}
    if "userData" in clip:
        data = _userdata(clip["userData"])
        if data:
            required={1,2,3,6,10,50,73,74,102,103}
            if not required<=set(data)<=required|{13003,13008,30303,30315,30316}:
                raise ValueError("Clip userdata has unmapped keys")
            if (bool({13003,13008}&set(data)) and not ({13003,13008}<=set(data) and data[13003]==data[13008]==b"\0")):
                raise ValueError("Unmapped nonzero visual auxiliary flags")
            from .filmora_shadow import validate_selector
            validate_selector(clip,data)
            if 30315 in data and data[30315] not in (b"0",b"2",b"3"):
                raise ValueError("Unmapped visual selector flag")
            if (data[102] != b"\0"*4 or data[2] != b"\0"*4
                    or data[1] not in tuple(i.to_bytes(4, "little") for i in (1, 3, 4))
                    or data[103] not in tuple(i.to_bytes(4, "little") for i in (2, 3))
                    or not _guid(data[3], True) or not _guid(data[10], False)
                    or type(timeline_id) is not int or not 0 <= timeline_id < 2**32
                    or data[6] != timeline_id.to_bytes(4, "little")):
                raise ValueError("Clip userdata flags or timeline identity differ from observed profile")
            if len(data[50]) > 1024 or b"\0" in data[50]:
                raise ValueError("Invalid clip display label")
            try:
                data[50].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("Invalid clip display label") from exc
            _disabled_ai(data[73], ["video/effect/ai_image_stylizer"])
            _disabled_ai(data[74], ["video/effect/ai_image_video_stylizer", "video/effect/ai_template_generate"])
    cutout=disabled_cutout_candidate(clip,data,source_archive,cutout_profile)
    selected = {k: clip[k] for k in OBSERVED_VISUAL_METADATA_FIELDS if k in clip}
    auxiliary={str(k):data[k].hex() for k in (13003,13008,30303,30315) if k in data}
    return {"profile": "observed-default-visual-metadata-candidate", "fields": sorted(selected),
            "payload_sha256": _digest(selected),**({"observed_auxiliary_flags":auxiliary} if auxiliary else {}),
            **({("active_cutout" if "native_matte" in cutout else "disabled_cutout"):cutout} if cutout else {})}


def observed_visual_profile(clip, timeline_id):
    result = {}
    for label, func in (("basic_effects", lambda: default_basic_candidate(clip)),
                        ("metadata", lambda: visual_metadata_candidate(clip, timeline_id))):
        try:
            result[label] = {"candidate": func(), "status": "candidate"}
        except ValueError as exc:
            result[label] = {"candidate": None, "status": str(exc)}
    return result

"""Observed static optical candidates and explicit disabled effect records."""
import re
from fractions import Fraction
from .filmora_curve import optical_parameter_curve

from ..io import parse_json, number
from ..clip_optics import validate_clip_optics
from .filmora_basic import GUID, _digest, _guid, _userdata

PROFILE="post-placement-static-optics"
ANIMATED_PROFILE="post-placement-source-hermite-optics"
PROFILES=(PROFILE,ANIMATED_PROFILE)
RADIAL_ID="4CB3AE71-309C-4DED-A45B-45F754BD1BB3"
DRAWING_ID="826F31AC-DA04-4931-AE2B-7CE75ACA8544"
DIRECTION_ID="3EA656B6-26DD-458D-86FC-411A58336FD4"
HUE_ID="12E5BC38-3508-44b0-AD1A-D0B37D19289F"
RGB_ID="1BF4E413-4DB5-437C-A34D-06165B864A46"
CHROMA_ID="50D37319-8F37-4593-BBAF-9FF0A6307C01"
GLOW_ID="25E4478A-C617-4c60-B95A-F378D2923E17"
HALATION_ID="7F4D5B7E-E11E-428E-BF51-2945B49C695E"
IDENTITIES={HUE_ID:("HueShift",38919,"Hue_Shift"),RGB_ID:("RGB Split",1872806,"RGB_Split"),
            CHROMA_ID:("Chromatic Aberration",38888,"Chromatic_Aberration"),
            GLOW_ID:("Glow",38912,"Glow"),
            RADIAL_ID:("RadialBlur",1300180,"4_RadialBlur"),
            DRAWING_ID:("Drawing Blur",15706170,"Drawing_Blur_225291"),
            DIRECTION_ID:("Direction_blur",766760,"Direction_blur"),
            HALATION_ID:("Halation",34845674,"Halation")}
RESOURCE_FIELDS={"id","infoType","is_custom","smart_resource","resourceRate","sale_mode","source",
                 "res_sub_type","res_type","smart_res_relative_path","related_slug","name","user_string"}


def effect_candidate(effect, canvas, *, profile=PROFILE):
    if profile not in PROFILES:
        raise ValueError("Unknown visual effect profile")
    required={"id","display","type","placeholder","placeholderStatus","thisUId","userData"}
    if (not isinstance(effect,dict) or not required<=set(effect)<=required|{"enable","paramList","paramMapList"}
            or not isinstance(effect["id"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",effect["id"])
            or not isinstance(effect["display"],str) or not 0<len(effect["display"])<=256
            or type(effect["type"]) is not int or effect["type"]!=3
            or effect["placeholder"] is not False or type(effect["placeholderStatus"]) is not int
            or effect["placeholderStatus"]!=0 or not isinstance(effect["thisUId"],str)
            or not re.fullmatch(GUID,effect["thisUId"]) or type(effect.get("enable",True)) is not bool):
        raise ValueError("Unknown visual effect metadata")
    data=_userdata(effect["userData"])
    radial=effect["id"]==RADIAL_ID and profile==ANIMATED_PROFILE and set(data)=={12}
    if not radial and (not {3,7,12,50}<=set(data)<={3,7,12,50,130,2002} or not _guid(data[3],True)
            or data[7]!=b"\x00" or data.get(130,b"{}")!=b"{}"):
        raise ValueError("Unknown visual effect userdata")
    info=parse_json(data[12].decode("utf-8").rstrip("\0"))
    if radial:
        if (not isinstance(info,dict) or set(info)!={"id","infoType","is_custom","name","res_sub_type","res_type","resourceRate","sale_mode"}
                or info["infoType"]!=7 or info["is_custom"]!=0 or info["res_type"]!=4):
            raise ValueError("Unknown radial blur resource metadata")
    elif (not isinstance(info,dict) or set(info)-RESOURCE_FIELDS
            or not {"id","infoType","is_custom","smart_resource","res_type","name","user_string"}<=set(info)
            or type(info["id"]) is not int or info["infoType"]!=7 or info["is_custom"]!=0
            or info["smart_resource"]!=0 or type(info["res_type"]) is not int
            or info["res_type"] not in ((3,) if effect.get("enable",True) else (3,4,14,34,164))
            or not isinstance(info["name"],str) or info["user_string"]!={}):
        raise ValueError("Unknown visual effect resource metadata")
    if not radial and not 0<len(data[50].decode("utf-8"))<=256:
        raise ValueError("Unknown visual effect display label")
    if 2002 in data and not isinstance(parse_json(data[2002].decode("utf-8").rstrip("\0")),list):
        raise ValueError("Unknown effect resource auxiliary payload")
    params=effect.get("paramList",[])
    maps=effect.get("paramMapList",[])
    if not isinstance(params,list) or len(params)>64 or not isinstance(maps,list) or len(maps)>64:
        raise ValueError("Unknown visual effect parameter list")
    values={}
    for row in params:
        if (not isinstance(row,dict) or set(row)!={"name","fxParam"} or not isinstance(row["name"],str)
                or row["name"] in values or not isinstance(row["fxParam"],dict)
                or set(row["fxParam"])!={"paramType","unValue"} or type(row["fxParam"]["paramType"]) is not int):
            raise ValueError("Unknown visual effect parameter")
        values[row["name"]]=row["fxParam"]
    for row in maps:
        if (not isinstance(row,dict) or set(row)!={"key","keyFrame","name"} or type(row["key"]) is not int
                or not isinstance(row["name"],str) or not isinstance(row["keyFrame"],dict)
                or set(row["keyFrame"])!={"parameter"} or not isinstance(row["keyFrame"]["parameter"],str)
                or not isinstance(parse_json(row["keyFrame"]["parameter"]),dict)):
            raise ValueError("Unknown visual effect animation metadata")
    candidate={"profile":profile,"payload_sha256":_digest(effect),"enabled":effect.get("enable",True),
               "effect_id":effect["id"],"status":"explicit-candidate-editor-parity-unverified"}
    if not candidate["enabled"]:
        return {**candidate,"native":None,"status":"explicit-disabled-effect-candidate"}
    if (maps and profile!=ANIMATED_PROFILE) or 2002 in data or effect["id"] not in IDENTITIES:
        raise ValueError("Active animated or proprietary visual effect requires mapping")
    display,rid,name=IDENTITIES[effect["id"]]
    if effect["display"]!=display or info["id"]!=rid or info["name"]!=name:
        raise ValueError("Visual effect resource identity mismatch")
    def value(k,kind,lo,hi):
        param=values[k]
        if param["paramType"]!=kind or (kind==5 and type(param["unValue"]) is not int):
            raise ValueError("Unknown active effect parameter type")
        return number(param["unValue"],k,minimum=lo,maximum=hi)
    eid=effect["id"]
    bindings={}
    if eid==HUE_ID and set(values) in ({"Hue"},{"Hue","alpha"}) and maps:
        native={"optic":"hue_shift","optic_hue_turns":value("Hue",5,-100,100)/100,
                "optic_mix":value("alpha",5,0,100)/100 if "alpha" in values else 1}
        bindings={"Hue":("optic_hue_turns",5,Fraction(1,100)),"alpha":("optic_mix",5,Fraction(1,100))}
    elif eid==RADIAL_ID and profile==ANIMATED_PROFILE and set(values)=={"BlurIntension"}:
        native={"optic":"zoom_blur","optic_amount":value("BlurIntension",5,0,100)/100}
        bindings={"BlurIntension":("optic_amount",5,Fraction(1,100))}
    elif eid==DRAWING_ID and profile==ANIMATED_PROFILE and set(values)=={"Rotary","Blur"}:
        native={"optic":"drawing_blur","optic_amount":value("Blur",5,0,100)/100,
                "optic_angle":value("Rotary",5,-100,100)*3.6}
        bindings={"Blur":("optic_amount",5,Fraction(1,100)),"Rotary":("optic_angle",5,Fraction(18,5))}
    elif eid==DIRECTION_ID and profile==ANIMATED_PROFILE and set(values)=={"blur_length","direction"}:
        native={"optic":"directional","optic_amount":value("blur_length",5,0,100)/100,
                "optic_angle":value("direction",3,-3600,3600)}
        bindings={"blur_length":("optic_amount",5,Fraction(1,100)),"direction":("optic_angle",3,Fraction(1))}
    elif eid==HUE_ID and set(values) in ({"Hue"},{"Hue","alpha"}):
        hue=value("Hue",5,-100,100)
        native={"optic":"hue","optic_amount":(hue%100)/100,
                "optic_mix":value("alpha",5,0,100)/100 if "alpha" in values else 1}
    elif eid==RGB_ID and set(values)=={"Red_Offset","Green_Offset","Blue_Offset"}:
        native={"optic":"channel_offset",**{f"optic_{color}_offset":value(color.capitalize()+"_Offset",3,-100,100)/100
                                           for color in ("red","green","blue")}}
        bindings={color.capitalize()+"_Offset":(f"optic_{color}_offset",3,Fraction(1,100))
                  for color in ("red","green","blue")}
    elif eid==HALATION_ID and profile==ANIMATED_PROFILE and set(values)=={"Radius","Color","Glow","Intensity"}:
        # Native comparison candidate: interpret opaque signed ARGB,
        # radius as output px, glow as mask gain and intensity as mix.
        # Vendor kernel, colour space and radius units remain unverified.
        packed=int(value("Color",5,-2**31,2**31-1)) & 0xffffffff
        if packed >> 24 != 255:
            raise ValueError("Halation color must be opaque signed ARGB for this candidate")
        native={"optic":"tinted_halation","optic_radius_px":value("Radius",5,0,100),
                "optic_glow":value("Glow",5,0,100)/100,"optic_amount":value("Intensity",5,0,100)/100,
                **{f"optic_tint_{name}":((packed>>shift)&255)/255
                   for name,shift in (("red",16),("green",8),("blue",0))}}
        bindings={"Radius":("optic_radius_px",5,Fraction(1)),
                  "Glow":("optic_glow",5,Fraction(1,100)),"Intensity":("optic_amount",5,Fraction(1,100))}
    elif eid==CHROMA_ID and set(values) in (set(),{"Fade"}):
        # Default strength is a hypothesis in this named candidate, not a
        # verified vendor setting. Use the observed explicit Fade baseline.
        native={"optic":"rgb_split","optic_spread":.3,
                "optic_mix":value("Fade",3,0,1) if "Fade" in values else .2}
        bindings={"Fade":("optic_mix",3,Fraction(1))}
    elif eid==GLOW_ID and not values:
        native={"optic":"highlight","optic_amount":.5}
    else:
        raise ValueError("Unknown active static effect parameters")
    hashes,channels={},{}
    for row in maps:
        name=row["name"]
        if name not in bindings or name not in values or name in hashes:
            raise ValueError("Unknown or duplicate optical animation binding")
        output,kind,factor=bindings[name]
        channels[output],hashes[name]=optical_parameter_curve(row,name,factor=factor,kind=kind)
    if channels:
        native["animation"]={"clock":"source","channels":channels}
    validate_clip_optics([native],canvas)
    return {**candidate,"native":native,**({"curve_sha256":hashes} if hashes else {})}

"""Observed static optical candidates and explicit disabled effect records."""
import re
from fractions import Fraction
from .filmora_curve import optical_parameter_curve, radial_endpoint_comparison
from .filmora_reactive_effects import PROFILE as REACTIVE_PROFILE, RESOURCES as REACTIVE_EFFECTS, reactive_candidate

from ..io import parse_json, number
from ..clip_optics import validate_clip_optics
from .filmora_basic import GUID, _digest, _guid, _userdata

PROFILE="post-placement-static-optics"
ANIMATED_PROFILE="post-placement-source-hermite-optics"
ASSET_PROFILE="post-placement-source-hermite-and-pinned-lut-comparison"
PROFILES=(PROFILE,ANIMATED_PROFILE,ASSET_PROFILE,REACTIVE_PROFILE)
ANIMATED_PROFILES=(ANIMATED_PROFILE,ASSET_PROFILE,REACTIVE_PROFILE)
ASSET_PROFILES=(ASSET_PROFILE,REACTIVE_PROFILE)
RADIAL_ID="4CB3AE71-309C-4DED-A45B-45F754BD1BB3"
DRAWING_ID="826F31AC-DA04-4931-AE2B-7CE75ACA8544"
DIRECTION_ID="3EA656B6-26DD-458D-86FC-411A58336FD4"
HUE_ID="12E5BC38-3508-44b0-AD1A-D0B37D19289F"
RGB_ID="1BF4E413-4DB5-437C-A34D-06165B864A46"
CHROMA_ID="50D37319-8F37-4593-BBAF-9FF0A6307C01"
GLOW_ID="25E4478A-C617-4c60-B95A-F378D2923E17"
HALATION_ID="7F4D5B7E-E11E-428E-BF51-2945B49C695E"
SHINE_ID="18627CF6-C351-428C-9086-AED900E8B8AC"
MOTION_BLUR_ID="6B22A29D-97F8-45FB-8CF2-BD15F4BB4582"
PERSPECTIVE_CLONE_ID="92DAB1C3-67B7-4676-9F17-DF545E4D629A"
RGB_EDGE_SHAKE_ID="21DA7D1F-0E01-4DC4-B35A-E817D8AEB1E3"
GLITCH16_ID="A4635720-9564-47AC-84D4-AC418664AA4D"
S_SHAPE_ID="47B27EBF-E500-46C3-9ABD-5C1D25482989"
PSYCHEDELIC_GLITCH_ID="429EF8B5-CFBB-486D-8130-1CEAE70ACFFC"
UNDERGROUND_PRISM_ID="BEDB35AF-E8AE-4741-89C5-7C1D845C19C1"
CHROMATIC_ZOOM_ID="3A78057A-3398-474F-A29D-827428A37C06"
MILD_SHAKE_ID="B84A6B57-861A-4931-815D-4B52E1C5CA23"
CHAOS_SHAKE_ID="B84A6B57-861A-4931-815D-4B52E1C5DC47"
RAINBOW_ID="B8418684-23EF-4e0d-94C4-6F5F3FA62666"
TV_WALL_ID="562330DC-1334-4b02-A5B9-B140FC68B0E2"
AUTO_ENHANCE_ID="45D9AD95-4F03-4B2F-A8C7-8F7817B73FA4"
PHASE_BLUR_ID="98DA6C30-55AD-4164-9FF5-53D535E719B8"
MINI_ZOOM_ID="62E232DB-69FE-4132-85BF-98641F844BC9"
PARALLAX_OUT_ID="26A8B776-861B-4783-9F30-CE2B388A5CB7"
HIGHLIGHT_GLOW_ID="57AA3F05-D0BF-4664-8EA8-DC50AF202C36"
PSYCHEDELIC_WAVES_ID="0F96F961-28F2-4433-A429-7B4621E3B77A"
ENERGY_OVERLAY_ID="d3d7a0b1-b8ed-ee11-9d96-d8bbc1e12cbf"
KUAI_SUO_ID="463536D2-5215-41EE-9883-0C014C6FAEF0"
DARK_SPELL_ID="26FD3F44-5DB0-42C1-BA84-5645CC8C6715"
FILM_GLOW_ID="CF3EC7FF-10F3-4E85-A5FF-4814FEAFAB6C"
GAGA_ID="6895A7C7-928E-48e2-8CA3-DC0485646A5B"
HUMAN_BORDER_ID="391B5862-8487-4DC1-834F-AAC9773E87B6"
FLASHING_OUTLINE_ID="FC2709BC-89C3-B916-F4E7-058F4304D3D4"
BURNING_OUTLINE_ID="A653EECF-24EF-988F-7029-345FD0E4A774"
SUBJECT_OUTLINES={
    HUMAN_BORDER_ID:("Human_Border",414156,"Human_Border",1,b"{DD4E0A12-6DC1-4fbd-A1CE-8CDC7A7A998E}",b"Human Border"),
    FLASHING_OUTLINE_ID:("Beam Edge Flow FireAfterimage",1457908,"14_Flashing_Outline_7",1,b"{23004035-1CDF-487e-B59D-2D0B44973841}",b"Flashing Outline 7"),
    BURNING_OUTLINE_ID:("Beam Saber Energize",1457952,"14_Burning_Outline_5",0,b"{5A8EAFA6-A7F6-4686-A0D6-9F24D685B4D6}",b"Burning Outline 5"),
}


def subject_outline_candidate(effect,info,data,values,maps,canvas):
    eid=effect["id"]
    display,rid,name,source,marker,label=SUBJECT_OUTLINES[eid]
    expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":4,"source":source,
              "res_sub_type":0,"res_type":14,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    if (_digest(info)!=_digest(expected) or set(data)!={3,7,12,50} or maps or effect["display"]!=display
            or data[3]!=marker.ljust(64,b"\0") or data[50]!=label):
        raise ValueError("Unknown active subject outline resource or animation")
    def value(key,kind,lo,hi):
        raw=values[key]
        if raw["paramType"]!=kind or (kind==5 and type(raw["unValue"]) is not int):
            raise ValueError("Unknown subject outline parameter type")
        return number(raw["unValue"],key,minimum=lo,maximum=hi)
    def color(key):
        packed=int(value(key,5,-2**31,2**31-1))&0xffffffff
        if packed>>24!=255:
            raise ValueError("Unknown nonopaque subject outline color")
        return f"#{packed&0xffffff:06x}"
    defaults={}
    if eid==HUMAN_BORDER_ID:
        if set(values)!={"Size","Blur","Edge_Thickness","Edge_Feather","Start","End"}:
            raise ValueError("Unmapped Human Border parameters")
        size=value("Size",3,0,10)
        blur=value("Blur",3,0,10)
        thickness=value("Edge_Thickness",3,0,64)
        feather=value("Edge_Feather",3,0,100)
        native={"optic":"alpha_contour","width":size+thickness/4,"spread":thickness/2,
                "blur":blur+feather/4,"strength":1,"palette":[color("Start"),color("End")],"core_color":None}
        defaults={"Opacity":100,"Gradient Direction":0}
        comparison="native-gradient-outline-and-glow-from-authored-key-not-vendor-kernel"
    elif eid==FLASHING_OUTLINE_ID:
        if values:
            raise ValueError("Unmapped Flashing Outline parameters")
        # Registered preview exposes alternating coloured glow with a light core.
        # Radius/defaults are declared in the local metadata. Cycle frequency
        # and glow geometry below are explicit native comparison choices.
        defaults={"uRadius":0,"duration":.07,"uEclosion":57,"segment":13.7,"accum_ratio":.778,
                  "randomColor":1,"uShowCoreLine":1}
        native={"optic":"alpha_contour","width":2,"spread":defaults["uEclosion"]/10,
                "blur":defaults["uEclosion"]*.15,"strength":defaults["accum_ratio"],
                "palette":["#6be8ff","#ff435b","#ffffff","#ffd45a"],"core_color":"#ffffff",
                "clock":"source","period_seconds":defaults["duration"]*defaults["segment"],"pulse_depth":.35}
        comparison="native-cycling-glow-not-vendor-accumulated-frame-afterimage"
    else:
        if set(values)!={"uRadius","duration","uEclosion","segment"}:
            raise ValueError("Unmapped Burning Outline parameters")
        radius=value("uRadius",3,0,20)
        duration=value("duration",3,.001,5)
        eclosion=value("uEclosion",5,15,100)
        segment=value("segment",3,1,100)
        defaults={"color":16762368,"glow_intensity":4.573,"glow_density":2.811,"uShowCoreLine":1}
        hue=f"#{defaults['color']:06x}"
        native={"optic":"alpha_contour","width":radius,"spread":radius+eclosion/10,
                "blur":defaults["glow_density"]+eclosion/10,"strength":defaults["glow_intensity"]/5,
                "palette":[hue,hue],"core_color":"#fff2c4","clock":"source",
                "period_seconds":min(60,max(.125,duration*segment)),"pulse_depth":.15}
        comparison="native-gold-pulsing-contour-not-vendor-distorted-fire-kernel"
    validate_clip_optics([native],canvas)
    return {"native":native,"requires_source_matte":True,"comparison":comparison,"comparison_defaults":defaults,
            "raw_controls":{k:v["unValue"] for k,v in values.items()}}

DARK_GRAPH_SHA="2d5d21ac84496b1d7e36ece4882cbc2045872898e9bf4394294f9868d4f0ec73"
GLOW_GRAPH_SHA="16a664c7b41e1bb4fd9c6ae75c86c70edbeaf971f7576c3acea21e83fd95b741"
KUAI_GRAPH_SHA="82354931d5da35adf91c329a538629a71c95bf58ebe044c015f193c3136e9201"
EXTREME_ID="B8345B57-861A-4931-815D-4B52E1C5CA23"
FAST_ZOOM_ID="A414A437-227A-462F-9C22-6389016B192B"
ROTATE_BLUR_ID="B493FF22-5211-4BEA-80E6-FC359AACE06F"
CLONE_ID="674A02AB-6103-4848-9857-E8FAC858B1F0"
ADJUST_HUE_ID="9ECA7347-DDD8-4591-A318-BD1DC7A65FC4"
PARALLAX_LEFT_ID="05395B0B-A566-4017-AE2B-CEEAE846E5F2"
PARALLAX_IN_ID="A225427F-4665-474A-91C3-8F121CA73962"
# Shared exact resource identities previously inlined in candidate validation.
# The installed catalogue reuses this same registry, not a parallel list.
INLINE_RESOURCES={
    ENERGY_OVERLAY_ID:(9715818,"Energy_VFX_Overlay_12_16-9"),
    EXTREME_ID:(111560,"Extreme"),
    FAST_ZOOM_ID:(1856918,"Fast_zoom"),
    DARK_SPELL_ID:(61417990,"Dark_Spell_03"),
    FILM_GLOW_ID:(63533854,"Film_Glow_Leak"),
    KUAI_SUO_ID:(58980414,"Kuai_Suo"),
}
COMPACT_PARALLAX={
    PARALLAX_LEFT_ID:("Parallax Smooth Zoom Left",1925326,"Parallax_Smooth_Zoom_Left_534842"),
    PARALLAX_IN_ID:("Parallax Smooth Zoom In",1938558,"Parallax_Smooth_Zoom_In_313974"),
}
IDENTITIES={HUE_ID:("HueShift",38919,"Hue_Shift"),RGB_ID:("RGB Split",1872806,"RGB_Split"),
            CHROMA_ID:("Chromatic Aberration",38888,"Chromatic_Aberration"),
            GLOW_ID:("Glow",38912,"Glow"),
            RADIAL_ID:("RadialBlur",1300180,"4_RadialBlur"),
            DRAWING_ID:("Drawing Blur",15706170,"Drawing_Blur_225291"),
            DIRECTION_ID:("Direction_blur",766760,"Direction_blur"),
            HALATION_ID:("Halation",34845674,"Halation"),
            SHINE_ID:("Shine Flare 01",59302070,"Shine_Flare_1"),
            MOTION_BLUR_ID:("Motion Blur",1849514,"Motion_Blur"),
            PERSPECTIVE_CLONE_ID:("Perspective Clone",59927590,"Perspective_Clone"),
            RGB_EDGE_SHAKE_ID:("RGB Edge Shake",14871154,"RGB_Edge_Shake"),
            GLITCH16_ID:("Glitch Effect 16",1459046,"Glitch_Effect_16"),
            S_SHAPE_ID:("S-shape Camera Motion",15570194,"S_shape_Camera_Motion_131932"),
            UNDERGROUND_PRISM_ID:("Underground Prism",1873338,"Underground_Prism_870106"),
            CHROMATIC_ZOOM_ID:("Chromatic_Zoom",1300092,"4_Chromatic_Zoom"),
            TV_WALL_ID:("TVWall",111665,"TVwall"),
            AUTO_ENHANCE_ID:("AutoEnhance",39004,"Auto_Enhance"),
            PHASE_BLUR_ID:("Blur",38876,"Blur"),
            MINI_ZOOM_ID:("Mini zoom",1861898,"Mini_zoom"),
            PARALLAX_OUT_ID:("Parallax Smooth Zoom Out",1938562,"Parallax_Smooth_Zoom_Out_223386"),
            HIGHLIGHT_GLOW_ID:("Highlight Glow",59261666,"Highlight_Glow"),
            PSYCHEDELIC_WAVES_ID:("Psychedelic Waves",15795370,"Psychedelic_Waves"),
            ROTATE_BLUR_ID:("RotateBlur",1300168,"4_RotateBlur"),
            CLONE_ID:("HumanClone5",1457916,"14_Clone_Dispertion"),
            GAGA_ID:("Gaga",42069,"Gaga")}
RESOURCE_FIELDS={"id","infoType","is_custom","smart_resource","resourceRate","sale_mode","source",
                 "res_sub_type","res_type","smart_res_relative_path","related_slug","name","user_string"}


MEMORIES_ID="9D8B19BE-FF56-49F5-B1B5-E50C2A47731B"
WHITE_BALANCE_ID="40ECE9C3-889F-41D3-9CF4-498270115708"
CONTRAST_ID="D8564A42-161A-454B-8BF2-746A4C0AFE5F"
ASSET_EFFECTS={
    ADJUST_HUE_ID:("Hue",34807622,"Hue",1,1,8301,4,b"{03CB6AC9-776C-4244-933F-0721523FC7A1}",b"Hue"),
    MEMORIES_ID:("Beautiful Memories",11697276,"Filter_Beautifu_Memories",0,1,0,-1,b"{C309FBB6-B235-4317-9381-17838B1F0B31}",b"Beautiful Memories"),
    WHITE_BALANCE_ID:("AI White Balance 02",34527786,"AI_Color_Enhance",1,5,0,-1,b"{EF9E1449-9514-478b-9241-1E27F9793FE7}",b"AI Color Enhance"),
    CONTRAST_ID:("Contrast",34828126,"Contrast",1,1,8301,4,b"{8F458893-FAB5-491a-8946-0733309EE387}",b"Contrast"),
}


def pinned_asset_effect(effect,info,data,values,maps,canvas,assets):
    from . import pin
    eid=effect["id"]
    display,rid,name,sale,source,sub,rate,marker,label=ASSET_EFFECTS[eid]
    expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":sale,"source":source,
              "res_sub_type":sub,"res_type":83,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":rate,"user_string":{}}
    if (effect["display"]!=display or _digest(info)!=_digest(expected) or data[3]!=marker.ljust(64,b"\0") or data[50]!=label or (maps and eid!=ADJUST_HUE_ID)):
        raise ValueError("Unmapped pinned-asset effect metadata or animation")
    if eid==ADJUST_HUE_ID:
        auxiliary=[{"name":"Allpurpose_Adjust","id":1858902,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]
        if (set(data)!={3,7,12,50,130,2002} or parse_json(data[2002].decode("utf-8").rstrip("\0"))!=auxiliary
                or set(values)!={"Hue"} or values["Hue"]["paramType"]!=3 or len(maps)>1):
            raise ValueError("Unknown Hue adjustment resource chain or parameter")
        native={"optic":"hue_shift","optic_hue_turns":number(values["Hue"]["unValue"],"Hue",minimum=-100,maximum=100)/100}
        evidence={"comparison":"native-hue-turns-not-vendor-adjustment-kernel"}
        if maps:
            curve,h=optical_parameter_curve(maps[0],"Hue",factor=Fraction(1,100),kind=3)
            native["animation"]={"clock":"source","channels":{"optic_hue_turns":curve}}
            evidence["curve_sha256"]={"Hue":h}
    elif eid==CONTRAST_ID:
        auxiliary=[{"name":"Allpurpose_Adjust","id":1858902,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]
        if set(data)!={3,7,12,50,2002} or parse_json(data[2002].decode("utf-8").rstrip("\0"))!=auxiliary or set(values)!={"Contrast"} or values["Contrast"]["paramType"]!=3:
            raise ValueError("Unmapped contrast resource chain or parameter")
        native={"optic":"color_correction","optic_amount":1,"optic_contrast":number(values["Contrast"]["unValue"],"Contrast",minimum=-100,maximum=100)/100}
        evidence={"comparison":"native-sdr-contrast-not-vendor-kernel"}
    else:
        if set(data)!={3,7,12,50}:
            raise ValueError("Unexpected LUT effect metadata")
        binding=f"effect-lut:{eid}"
        if not isinstance(assets,dict) or binding not in assets:
            raise ValueError(f"Explicit local LUT asset binding required: {binding}")
        try:
            ref=pin(assets[binding])
        except OSError as exc:
            raise ValueError("Explicit local LUT asset is unavailable") from exc
        if eid==MEMORIES_ID:
            if values:
                raise ValueError("Beautiful Memories comparison requires unmodified local LUT")
            encoding="cube-3d-red-fastest"
            mix=1
            evidence={"comparison":"local-cube-trilinear-unverified-vendor-color-space"}
        else:
            if set(values) not in ({"Enhance"},{"Strength","Enhance"}) or values["Enhance"]!={"paramType":5,"unValue":0}:
                raise ValueError("AI White Balance enhancement beyond zero remains unmapped")
            strength=values.get("Strength",{"paramType":5,"unValue":100})
            if strength["paramType"]!=5 or type(strength["unValue"]) is not int or not 0<=strength["unValue"]<=100:
                raise ValueError("Unknown AI White Balance strength")
            encoding="tiled-64-row-major-rgb"
            mix=strength["unValue"]/100
            evidence={"comparison":"local-tiled-lut-only-strength-comparison-not-ai-analysis","enhance":0,"strength":strength["unValue"]}
        native={"optic":"pinned_lut","asset":ref,"encoding":encoding,"optic_mix":mix}
        evidence["asset_sha256"]=ref["sha256"]
    validate_clip_optics([native],canvas)
    return {"native":native,**evidence}


def effect_candidate(effect, canvas, *, profile=PROFILE, assets=None):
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
    radial=effect["id"]==RADIAL_ID and profile in ANIMATED_PROFILES and set(data)=={12}
    parallax=effect["id"] in COMPACT_PARALLAX and profile in ANIMATED_PROFILES and set(data)=={12}
    compact=effect["id"] in (EXTREME_ID,FAST_ZOOM_ID) and profile in ANIMATED_PROFILES and set(data)=={12}
    overlay=effect["id"]==ENERGY_OVERLAY_ID and profile in ASSET_PROFILES and set(data)=={12}
    if not (radial or parallax or compact or overlay) and (not {3,7,12,50}<=set(data)<={3,7,12,50,130,2002} or not _guid(data[3],True)
            or data[7]!=b"\x00" or data.get(130,b"{}")!=b"{}"):
        raise ValueError("Unknown visual effect userdata")
    info=parse_json(data[12].decode("utf-8").rstrip("\0"))
    if radial:
        if (not isinstance(info,dict) or set(info)!={"id","infoType","is_custom","name","res_sub_type","res_type","resourceRate","sale_mode"}
                or info["infoType"]!=7 or info["is_custom"]!=0 or info["res_type"]!=4):
            raise ValueError("Unknown radial blur resource metadata")
    elif parallax:
        display,rid,name=COMPACT_PARALLAX[effect["id"]]
        expected={"id":rid,"infoType":7,"is_custom":0,"name":name,"res_sub_type":0,
                  "res_type":3,"resourceRate":-1,"sale_mode":1}
        if _digest(info)!=_digest(expected) or effect["display"]!=display:
            raise ValueError("Parallax compact resource identity mismatch")
    elif overlay:
        rid,name=INLINE_RESOURCES[ENERGY_OVERLAY_ID]
        expected={"id":rid,"infoType":7,"is_custom":0,"name":name,"related_slug":"",
                  "res_sub_type":0,"res_type":4,"resourceRate":-1,"sale_mode":1}
        if _digest(info)!=_digest(expected) or effect["display"]!="Energy VFX Overlay 12 16-9":
            raise ValueError("Unknown Energy VFX overlay resource")
    elif compact:
        extreme=effect["id"]==EXTREME_ID
        rid,name=INLINE_RESOURCES[effect["id"]]
        expected={"id":rid,"infoType":7,"is_custom":0,"name":name,
                  "res_sub_type":0,"res_type":3,"resourceRate":-1,"sale_mode":0 if extreme else 1}
        if _digest(info)!=_digest(expected) or effect["display"]!=("Extreme" if extreme else "Fast zoom"):
            raise ValueError("Unknown compact shake/zoom resource")
    elif (profile in ASSET_PROFILES and effect["id"] in ASSET_EFFECTS) or (profile==REACTIVE_PROFILE and effect["id"] in REACTIVE_EFFECTS):
        if not isinstance(info,dict):
            raise ValueError("Unknown pinned asset resource metadata")
    elif effect["id"] in (ROTATE_BLUR_ID,CLONE_ID,CHROMATIC_ZOOM_ID,*SUBJECT_OUTLINES) and profile in ANIMATED_PROFILES:
        if not isinstance(info,dict):
            raise ValueError("Unknown rotate blur or clone resource")
    elif (not isinstance(info,dict) or set(info)-RESOURCE_FIELDS-({"resourceState"} if effect["id"]==PHASE_BLUR_ID and profile in ANIMATED_PROFILES else set())
            or not {"id","infoType","is_custom","smart_resource","res_type","name","user_string"}<=set(info)
            or type(info["id"]) is not int or info["infoType"]!=7 or info["is_custom"]!=0
            or info["smart_resource"]!=0 or type(info["res_type"]) is not int
            or info["res_type"] not in ((3,) if effect.get("enable",True) else (3,4,14,34,164))
            or not isinstance(info["name"],str) or info["user_string"]!={}):
        raise ValueError("Unknown visual effect resource metadata")
    if not (radial or parallax or compact or overlay) and not 0<len(data[50].decode("utf-8"))<=256:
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
    if effect["id"] in SUBJECT_OUTLINES and profile in ANIMATED_PROFILES:
        return {**candidate,**subject_outline_candidate(effect,info,data,values,maps,canvas)}
    if effect["id"] in (DARK_SPELL_ID,FILM_GLOW_ID) and profile in ASSET_PROFILES:
        from . import pin
        eid=effect["id"]
        dark=eid==DARK_SPELL_ID
        rid,name=INLINE_RESOURCES[eid]
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,
                  "sale_mode":1,"source":1,"res_sub_type":302,"res_type":3,"related_slug":"",
                  "name":name,"resourceRate":-1,"user_string":{}}
        if dark:
            expected["smart_res_relative_path"]=""
        blend={"id":34544702,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
               "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":"Allpurpose_BlendMode","resourceRate":-1}
        auxiliary=[blend] if dark else [
            {**blend,"id":59474354,"sale_mode":1,"name":"AR_Lut_Color_Filter"},
            blend,{**blend,"id":61420282,"sale_mode":1,"source":5,"resourceState":0,"name":"Resolution_Adaptation","user_string":{}}]
        marker,label=(b"{586D5F9D-68B6-4e14-A643-0A7E5E092A6B}",b"Dark Spell 03") if dark else (
            b"{07066FAC-BCBC-43b0-B1A8-3F4AB38D83E0}",b"Film Glow Leak")
        default_glow=not dark and data[3]==b"{B778FF5D-4599-4bdf-8D39-1BC4B0743753}".ljust(64,b"\0")
        if default_glow:
            marker=b"{B778FF5D-4599-4bdf-8D39-1BC4B0743753}"
            expected["smart_res_relative_path"]=""
        valid_controls=(not values if dark or default_glow else
                        set(values)=={"Filter"} and values["Filter"]["paramType"]==5
                        and type(values["Filter"]["unValue"]) is int)
        if (effect["display"]!=expected["name"] or _digest(info)!=_digest(expected) or set(data)!={3,7,12,50,2002}
                or data[3]!=marker.ljust(64,b"\0") or data[50]!=label or maps
                or parse_json(data[2002].decode("utf-8").rstrip("\0"))!=auxiliary or not valid_controls):
            raise ValueError("Unknown installed video/LUT composite resource")
        keys=[f"effect-graph:{eid}",f"effect-overlay:{eid}:color",f"effect-overlay:{eid}:second" if dark else f"effect-lut:{eid}"]
        if not isinstance(assets,dict) or not set(keys)<=set(assets):
            raise ValueError("Installed effect requires pinned graph and its original local assets")
        graph,color,second=[pin(assets[k]) for k in keys]
        if graph["sha256"]!=(DARK_GRAPH_SHA if dark else GLOW_GRAPH_SHA):
            raise ValueError("Unknown installed video/LUT resource graph version")
        def overlay_stage(ref,layout,blend_mode):
            return {"optic":"pinned_video_overlay","asset":ref,"optic_mix":1,"clock":"clip_loop","layout":layout,"blend":blend_mode}
        stages=([overlay_stage(color,"rgb","screen"),overlay_stage(second,"rgb","multiply")] if dark else [
            overlay_stage(color,"stacked_vertical_color_alpha","screen"),
            {"optic":"pinned_lut","asset":second,"encoding":"tiled-64-row-major-rgb",
             # Installed default Film_Glow_Leak.conf specifies Filter=80.
             "optic_mix":.8 if default_glow else number(values["Filter"]["unValue"],"Filter",minimum=0,maximum=100)/100}])
        native={"optic":"sequence","stages":stages}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native,"source_graph_sha256":graph["sha256"],
                "comparison":"original-asset-ordered-screen-multiply-comparison" if dark else "original-stacked-alpha-screen-then-local-lut-comparison",
                "asset_sha256":{k:ref["sha256"] for k,ref in zip(keys,[graph,color,second])}}
    if effect["id"]==KUAI_SUO_ID and profile in ASSET_PROFILES:
        from . import pin
        from pathlib import Path
        rid,name=INLINE_RESOURCES[KUAI_SUO_ID]
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":4,"sale_mode":0,
                  "source":1,"res_sub_type":302,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":name,"user_string":{}}
        auxiliary=[{"id":34544702,"infoType":7,"is_custom":0,"sale_mode":0,"res_sub_type":0,
                    "res_type":3,"related_slug":"","name":"Allpurpose_BlendMode","resourceRate":-1},
                   {"name":"Allpurpose_Position","id":1866698,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":0,"resourceRate":-1}]
        if (effect["display"]!="Kuai Suo" or _digest(info)!=_digest(expected) or set(data)!={3,7,12,50,2002}
                or data[3]!=b"{9C9B67C9-4D3A-4276-BF14-ECE490DFB35D}".ljust(64,b"\0") or data[50]!=b"Zoom Effect"
                or parse_json(data[2002].decode("utf-8").rstrip("\0"))!=auxiliary or values or maps):
            raise ValueError("Unknown Kuai Suo resource metadata")
        key=f"effect-graph:{KUAI_SUO_ID}"
        if not isinstance(assets,dict) or key not in assets:
            raise ValueError("Kuai Suo requires the installed pinned declarative resource graph")
        ref=pin(assets[key])
        path=Path(ref["path"])
        if ref["sha256"]!=KUAI_GRAPH_SHA or path.stat().st_size>65536:
            raise ValueError("Unknown Kuai Suo graph version")
        graph=parse_json(path.read_text(encoding="utf-8-sig"))
        nodes=sorted((n for n in graph["nodes"] if n["type"]=="Bezier_Curve_Node"),key=lambda n:float(n["atime_start_pos"]))
        if len(nodes)!=4:
            raise ValueError("Unknown Kuai Suo curve chain")
        segments=[{"start":n["atime_start_pos"],"end":n["atime_end_pos"],"from":n["param_start_value"],"to":n["param_end_value"],
                   "control":[str(n[f"control_point{j}_{axis}"]) for j in (0,1) for axis in ("x","y")]} for n in nodes]
        native={"optic":"transform","optic_scale_x":1,"optic_scale_y":1,"optic_x":0,"optic_y":0,
                "animation":{"clock":"clip","channels":{"optic_scale_x":{"segments":segments},"optic_scale_y":{"segments":segments}}}}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native,"comparison":"native-clip-seconds-cubic-bezier-scale-from-installed-resource",
                "source_graph_sha256":ref["sha256"]}
    if overlay:
        from . import pin
        bindings=[f"effect-overlay:{ENERGY_OVERLAY_ID}:{kind}" for kind in ("color","alpha")]
        if values or maps or not isinstance(assets,dict) or not set(bindings)<=set(assets):
            raise ValueError("Energy VFX requires explicit local paired color/alpha video bindings")
        refs=[pin(assets[k]) for k in bindings]
        native={"optic":"pinned_video_overlay","asset":refs[0],"alpha_asset":refs[1],
                "optic_mix":1,"clock":"clip_fraction"}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native,"comparison":"pinned-multilayer-overlay-native-alpha-blend-unverified-timing",
                "asset_sha256":{key:ref["sha256"] for key,ref in zip(bindings,refs)}}
    if compact:
        def compact_value(name,lo,hi):
            v=values[name]
            if v["paramType"]!=3:
                raise ValueError("Unknown compact effect parameter type")
            return number(v["unValue"],name,minimum=lo,maximum=hi)
        if effect["id"]==EXTREME_ID:
            if set(values) not in ({"Frequency","Pos_X","Pos_Y"},{"Frequency","Pos_X","Pos_Y","Rot_Z"}):
                raise ValueError("Unknown Extreme shake controls")
            native={"optic":"phase_shake","phase_clock":"source","optic_frequency":compact_value("Frequency",0,250)/100,
                    "optic_x":compact_value("Pos_X",0,1),"optic_y":compact_value("Pos_Y",0,1),
                    "optic_angle":compact_value("Rot_Z",0,1)*360 if "Rot_Z" in values else 0}
            bindings={"Frequency":("optic_frequency",Fraction(1,100)),"Pos_X":("optic_x",Fraction(1)),
                      "Pos_Y":("optic_y",Fraction(1)),"Rot_Z":("optic_angle",Fraction(360))}
            hashes,channels={},{}
            for row in maps:
                name=row["name"]
                if name not in values or name not in bindings or name in hashes:
                    raise ValueError("Unknown Extreme shake curve")
                channel,factor=bindings[name]
                channels[channel],hashes[name]=optical_parameter_curve(row,name,factor=factor,kind=3)
            if channels:
                native["animation"]={"clock":"source","channels":channels}
            candidate.update(comparison="native-integrated-frequency-shake-not-vendor-frequency-units",curve_sha256=hashes)
        else:
            if maps or set(values) not in (set(),{"Speed"}):
                raise ValueError("Unknown Fast Zoom controls")
            speed=compact_value("Speed",1,100) if values else 100
            if speed not in (75,100):
                raise ValueError("Unmapped Fast Zoom speed")
            native={"optic":"pulse_zoom","optic_amount":1,"optic_frequency":speed/100,"phase_clock":"clip"}
            candidate.update(comparison="native-fast-cosine-zoom-not-vendor-speed-units")
            if not values:
                candidate["comparison_defaults"]={"Speed":100}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native}
    if parallax:
        if maps or set(values)!={"Speed"} or values["Speed"]["paramType"]!=3 or number(values["Speed"]["unValue"],"Speed",minimum=0,maximum=100)!=100:
            raise ValueError("Unknown compact parallax speed or authored animation")
        # The observed resource has no vendor control curve. Explicitly use
        # a smooth clip-relative native comparison, not a recreated shader.
        def ramp(a,b):
            return {"keys":[{"time":"0","value":a,"ease":"smoothstep"},{"time":"1","value":b}]}
        pan="3/50" if effect["id"]==PARALLAX_LEFT_ID else "0"
        native={"optic":"transform","optic_scale_x":1,"optic_scale_y":1,
                "optic_x":0,"optic_y":0,"optic_angle":0,
                "animation":{"clock":"clip_fraction","channels":{
                    "optic_scale_x":ramp("1","59/50"),"optic_scale_y":ramp("1","59/50"),
                    "optic_x":ramp("0",pan)}}}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native,"comparison":"clip-relative-2d-zoom-pan-not-vendor-parallax",
                "comparison_controls":{"Speed":100,"scale_end":"59/50","pan_x_end":pan}}
    if profile in ASSET_PROFILES and effect["id"] in ASSET_EFFECTS:
        return {**candidate,**pinned_asset_effect(effect,info,data,values,maps,canvas,assets)}
    if profile==REACTIVE_PROFILE and effect["id"] in REACTIVE_EFFECTS:
        return {**candidate,**reactive_candidate(effect,info,data,values,maps,canvas,assets)}
    if effect["id"]==PSYCHEDELIC_GLITCH_ID and profile in ASSET_PROFILES:
        expected={"id":15784394,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,
                  "sale_mode":1,"source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"",
                  "related_slug":"","name":"Psychedelic_Glitch","user_string":{}}
        if (effect["display"]!="Psychedelic Glitch" or _digest(info)!=_digest(expected) or set(data)!={3,7,12,50}
                or data[3]!=b"{125DE729-8500-459d-A4A3-26B801BA36B0}".ljust(64,b"\0")
                or data[50]!=b"Psychedelic Glitch" or values or maps):
            raise ValueError("Unknown Psychedelic Glitch authored resource")
        from .filmora_glitch_sequence import glitch_sequence_candidate
        return {**candidate,**glitch_sequence_candidate(assets,canvas)}
    if effect["id"] in (MILD_SHAKE_ID,CHAOS_SHAKE_ID,RAINBOW_ID) and profile in ANIMATED_PROFILES:
        eid=effect["id"]
        rainbow=eid==RAINBOW_ID
        mild=eid==MILD_SHAKE_ID
        if rainbow:
            variants={
                38945:("Rainbow_1",b"{C6FC8F1E-B344-45a4-8102-1A7C04967237}",b"Rainbow 1"),
                111581:("Rainbow_2",b"{347E6339-4154-41b8-BFB3-40564A6227C5}",b"Rainbow 2"),
            }
            if info["id"] not in variants or effect["display"]!="Rainbow1":
                raise ValueError("Unknown Rainbow resource identity")
            name,marker,label=variants[info["id"]]
            rid=info["id"]
        elif mild:
            rid,name,marker,label=111574,"Mild",b"{20421A03-4128-4384-991E-BECCFA076806}",b"Mild"
        else:
            rid,name,marker,label=111553,"Chaos_2",b"{1647BC71-9880-4410-AA9C-7E0B8267A517}",b"Chaos 02"
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
                  "source":1 if rainbow else 0,"res_sub_type":0,"res_type":3,
                  "smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected)
                or data[3]!=marker.ljust(64,b"\0") or data[50]!=label
                or (not rainbow and effect["display"]!=("Mild" if mild else "Chaos 2"))):
            raise ValueError("Unknown installed shake/Rainbow resource")
        if rainbow:
            if set(values)!={"alpha"} or values["alpha"]["paramType"]!=5 or type(values["alpha"]["unValue"]) is not int:
                raise ValueError("Unknown Rainbow alpha controls")
            native={"optic":"rainbow","optic_amount":number(values["alpha"]["unValue"],"alpha",minimum=0,maximum=100)/100}
            hashes={}
            if maps:
                if len(maps)!=1:
                    raise ValueError("Unknown Rainbow animation controls")
                curve,digest=optical_parameter_curve(maps[0],"alpha",factor=Fraction(1,100),kind=5)
                native["animation"]={"clock":"source","channels":{"optic_amount":curve}}
                hashes={"alpha":digest}
            validate_clip_optics([native],canvas)
            return {**candidate,"native":native,"curve_sha256":hashes,
                    "comparison":"native-rainbow-light-pattern-alpha-not-vendor-kernel"}
        if maps or values:
            raise ValueError("Unknown authored shake controls")
        # Descriptor defaults in installed Filmora 15.7.20; native frequency
        # interpretation and RGB/blur strengths are explicit comparison choices.
        defaults={"Frequency":1.0 if mild else 166.0,"Pos_X":.08 if mild else .15,
                  "Pos_Y":.04 if mild else .15,"Rot_Z":10.0 if mild else 12.0,"RGB_Separate":1}
        if mild:
            defaults["Motion_Blur"]=1
        stages=[{"optic":"phase_shake","phase_clock":"source",
                 "optic_frequency":1.0 if mild else 1.66,"optic_x":defaults["Pos_X"],
                 "optic_y":defaults["Pos_Y"],"optic_angle":defaults["Rot_Z"]},
                {"optic":"rgb_split","optic_spread":.2}]
        if mild:
            stages.append({"optic":"directional","optic_amount":.25,"optic_angle":0})
        native={"optic":"sequence","stages":stages}
        validate_clip_optics([native],canvas)
        return {**candidate,"native":native,"comparison_defaults":defaults,
                "comparison":"native-source-clock-shake-rgb-with-optional-smear-not-vendor-frequency-or-shutter"}
    if (maps and profile not in ANIMATED_PROFILES) or 2002 in data or effect["id"] not in IDENTITIES:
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
    elif eid==RADIAL_ID and profile in ANIMATED_PROFILES and set(values) in ({"BlurIntension"},{"BlurIntension","FocusRadius","Type"}):
        if not radial or _digest(info)!=_digest({"id":1300180,"infoType":7,"is_custom":0,"name":"4_RadialBlur",
                "res_sub_type":0,"res_type":4,"resourceRate":-1,"sale_mode":0}):
            raise ValueError("Unknown radial comparison resource")
        if "FocusRadius" in values:
            if value("FocusRadius",3,0,1)!=0 or value("Type",5,0,1)!=1:
                raise ValueError("Unknown radial focus or type")
            candidate["comparison"]="native-centred-zoom-blur-type-1-not-vendor-kernel"
        native={"optic":"zoom_blur","optic_amount":value("BlurIntension",5,0,100)/100}
        bindings={"BlurIntension":("optic_amount",5,Fraction(1,100))}
    elif eid==DRAWING_ID and profile in ANIMATED_PROFILES and set(values)=={"Rotary","Blur"}:
        native={"optic":"drawing_blur","optic_amount":value("Blur",5,0,100)/100,
                "optic_angle":value("Rotary",5,-100,100)*3.6}
        bindings={"Blur":("optic_amount",5,Fraction(1,100)),"Rotary":("optic_angle",5,Fraction(18,5))}
    elif eid==DIRECTION_ID and profile in ANIMATED_PROFILES and set(values)=={"blur_length","direction"}:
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
    elif eid==GAGA_ID and profile in ANIMATED_PROFILES and set(values)=={"alpha"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1,"source":1,
                  "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
                  "name":name,"resourceRate":-1,"user_string":{}}
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or maps
                or data[3]!=b"{5C61B246-1540-4005-BC60-2F64DD8A8A60}".ljust(64,b"\0") or data[50]!=b"Gaga"):
            raise ValueError("Unknown Gaga resource metadata or animation")
        native={"optic":"mirror_repeat_2x2","optic_mix":value("alpha",5,0,100)/100}
        candidate["comparison"]="native-two-column-vertical-reflection-observed-preview-not-vendor-kernel"
    elif eid==ROTATE_BLUR_ID and profile in ANIMATED_PROFILES and set(values)=={"BlurRadius","BlurIntension"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,"source":0,"res_sub_type":0,
                  "res_type":4,"related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
        if (set(data)!={3,7,12,50,130} or _digest(info)!=_digest(expected)
                or data[3]!=b"{5FF9D7B8-565C-4a84-8EF4-3F15B6051AB9}".ljust(64,b"\0") or data[50]!=b"Rotate Blur"):
            raise ValueError("Unknown RotateBlur resource")
        native={"optic":"radial_spin_blur","optic_amount":value("BlurIntension",3,0,100)/100,
                "optic_size":value("BlurRadius",3,0,1)}
        bindings={"BlurIntension":("optic_amount",3,Fraction(1,100)),"BlurRadius":("optic_size",3,Fraction(1))}
        candidate["comparison"]="native-centre-protected-spin-smear-not-vendor-radius-kernel"
    elif eid==CLONE_ID and profile in ANIMATED_PROFILES and set(values)=={"zoom","downsampleRatio","alpha"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":4,"source":0,"res_sub_type":0,
                  "res_type":14,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or maps
                or data[3]!=b"{A1510B7D-1BAC-4da0-AE1C-AAAF49B9AA61}".ljust(64,b"\0") or data[50]!=b"Clone Dispersion"
                or value("alpha",5,0,100)!=0):
            raise ValueError("Unknown clone resource or nonzero alpha")
        value("zoom",3,0,10)
        value("downsampleRatio",5,1,16)
        return {**candidate,"native":None,"comparison":"explicit-zero-alpha-clone-comparison"}
    elif eid in (PERSPECTIVE_CLONE_ID,RGB_EDGE_SHAKE_ID,GLITCH16_ID,S_SHAPE_ID) and profile in ANIMATED_PROFILES:
        clone=eid==PERSPECTIVE_CLONE_ID
        rgb=eid==RGB_EDGE_SHAKE_ID
        glitch=eid==GLITCH16_ID
        marker={PERSPECTIVE_CLONE_ID:b"{12A57E25-C6A5-4513-9451-DA3578EBC5F5}",
                RGB_EDGE_SHAKE_ID:b"{A385B598-259C-44dc-97D5-D31F96E01E61}",
                GLITCH16_ID:b"{379B986C-E455-4034-A92A-D96ABC425EDA}",
                S_SHAPE_ID:b"{EEC2DE28-2C0A-422d-A55D-492F04BA3E26}"}[eid]
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0 if glitch else 1,
                  "source":0 if clone or rgb else 5,"res_sub_type":0,"res_type":3,"related_slug":"",
                  "name":name,"resourceRate":-1 if clone else 6,"user_string":{}}
        if not rgb:
            expected["smart_res_relative_path"]=""
        if set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or data[3]!=marker.ljust(64,b"\0") or data[50]!=display.encode():
            raise ValueError("Unknown matched camera motion/glitch resource")
        if clone:
            if set(values)!={"Opacity","Distance","Amount","PerspectiveScale"}:
                raise ValueError("Unknown Perspective Clone controls")
            native={"optic":"perspective_clone","optic_mix":value("Opacity",5,0,100)/100,
                    "optic_clone_distance":value("Distance",3,0,1),"optic_clone_count":value("Amount",5,0,10),
                    "optic_clone_scale":value("PerspectiveScale",3,-100,100)/100}
            bindings={"PerspectiveScale":("optic_clone_scale",3,Fraction(1,100)),"Distance":("optic_clone_distance",3,Fraction(1)),
                      "Opacity":("optic_mix",5,Fraction(1,100))}
            candidate["comparison"]="native-bounded-perspective-clone-with-authored-scale-distance-and-count-not-vendor-shader"
        elif glitch:
            if set(values)!={"speed","strength"} or maps:
                raise ValueError("Unknown Glitch Effect 16 controls")
            native={"optic":"signal","phase_clock":"source","phase_rate":value("speed",3,.001,10),
                    "optic_amount":value("strength",3,.001,10)/10}
            candidate["comparison"]="native-signal-displacement-speed-and-normalized-strength-not-vendor-shader"
        else:
            if values or maps:
                raise ValueError("Unknown authored default camera-motion controls")
            if rgb:
                defaults={"Speed":50,"RGB":50,"Edge":50,"Opacity":100}
                stages=[{"optic":"phase_shake","phase_clock":"source","optic_frequency":.5,"optic_x":.025,"optic_y":.025,"optic_angle":0},
                        {"optic":"rgb_split","optic_spread":.5},{"optic":"outline","optic_amount":.5}]
            else:
                defaults={"Blur":100,"Speed":50}
                stages=[{"optic":"sway","phase_clock":"source","phase_rate":.5,"optic_amount":.75},
                        {"optic":"directional","optic_amount":1,"optic_angle":0}]
            native={"optic":"sequence","stages":stages}
            candidate.update(comparison_defaults=defaults,comparison="native-source-clock-camera-and-post-effects-not-vendor-shader")
    elif eid in (UNDERGROUND_PRISM_ID,CHROMATIC_ZOOM_ID) and profile in ANIMATED_PROFILES:
        prism=eid==UNDERGROUND_PRISM_ID
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1 if prism else 0,
                  "source":5 if prism else 1,"res_sub_type":0,"res_type":3 if prism else 4,
                  "smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":6 if prism else -1,"user_string":{}}
        marker,label=(b"{C8A3A8E1-E36C-42b2-90EB-4AD05ECC774D}",b"Underground Prism") if prism else (
            b"{2F5E6F85-ABF1-49c0-A023-4519A6DA2F02}",b"Chromatic Zoom")
        expected_fields={3,7,12,50,130} if prism else {3,7,12,50}
        if (set(data)!=expected_fields or _digest(info)!=_digest(expected)
                or data[3]!=marker.ljust(64,b"\0") or data[50]!=label):
            raise ValueError("Unknown Underground Prism/Chromatic Zoom resource metadata")
        # Reuse the prism/zoom graph operations. Vendor kernels and physical
        # parameter units are unverified; the authored clock and normalized
        # installed parameter bounds are preserved exactly.
        specs={"Strength":("optic_amount",3,0,100,100),"Range":("optic_spread",3,0,100,100),
               "Size":("optic_size",3,0,100,100),"Blur":("optic_softness",3,0,100,100)} if prism else {
               "alpha":("optic_mix",5,0,100,100),"offset":("optic_spread",3,1,15,15),
               "amplitude":("optic_amount",3,0,5,5)}
        if set(values)!=set(specs):
            raise ValueError("Unknown prism/zoom authored controls")
        native={"optic":"prism" if prism else "chromatic_zoom"}
        for k,(channel,kind,lo,hi,denominator) in specs.items():
            native[channel]=value(k,kind,lo,hi)/denominator
            bindings[k]=(channel,kind,Fraction(1,denominator))
        candidate["comparison"]="native-source-clock-prism-not-vendor-kernel" if prism else "native-source-clock-chromatic-zoom-not-vendor-kernel"
    elif eid in (TV_WALL_ID,AUTO_ENHANCE_ID) and profile in ANIMATED_PROFILES:
        wall=eid==TV_WALL_ID
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":0,
                  "source":0 if wall else 1,"res_sub_type":0,"res_type":3,"related_slug":"",
                  "name":name,"resourceRate":-1,"user_string":{}}
        if not wall:
            expected["smart_res_relative_path"]=""
        marker,label=(b"{269A67C7-69FF-4a54-9BE0-6F74D48C98DF}",b"TV Wall") if wall else (
            b"{74F7DC04-32D1-48e7-909A-821FCBA38ABC}",b"Auto Enhance")
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected)
                or data[3]!=marker.ljust(64,b"\0") or data[50]!=label or values or maps):
            raise ValueError("Unknown TV Wall/Auto Enhance resource defaults")
        # Installed descriptors: TV Wall splite=3, alpha=100; Auto Enhance amount=50.
        native=({"optic":"tile","optic_size":.25} if wall else
                {"optic":"auto_levels","optic_amount":.5})
        candidate["comparison"]=("native-3x3-repeat-not-vendor-kernel" if wall else
                                 "native-half-strength-auto-levels-not-vendor-enhancement")
    elif eid==MINI_ZOOM_ID and profile in ANIMATED_PROFILES and set(values)=={"Range","Speed"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,"sale_mode":1,
                  "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":name,"user_string":{}}
        marker=b"{E99969C9-DB3E-4d01-9A27-29B1C7CA1271}"
        if data[3]==b"{E516AB50-4A5A-49fd-B378-A3BE17043CA3}".ljust(64,b"\0"):
            marker=b"{E516AB50-4A5A-49fd-B378-A3BE17043CA3}"
            expected["resourceRate"]=-1
            if set(data)!={3,7,12,50} or maps:
                raise ValueError("Unknown Mini Zoom static resource")
        if (set(data) not in ({3,7,12,50},{3,7,12,50,130}) or _digest(info)!=_digest(expected)
                or data[3]!=marker.ljust(64,b"\0") or data[50]!=b"Mini Zoom"):
            raise ValueError("Unknown Mini Zoom resource metadata")
        native={"optic":"pulse_zoom","optic_amount":value("Range",3,0,100)/100,
                "optic_frequency":value("Speed",3,0,100)/100,"phase_clock":"source"}
        bindings={"Range":("optic_amount",3,Fraction(1,100))}
        candidate["comparison"]="native-quarter-scale-cosine-pulse-source-clock-not-vendor-speed-units"
    elif eid==PARALLAX_OUT_ID and profile in ANIMATED_PROFILES and set(values)=={"Strength","Speed"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":6,"sale_mode":1,
                  "source":5,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":name,"user_string":{}}
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or maps
                or data[3]!=b"{2C445B21-9669-47a8-9992-1A623A6CE560}".ljust(64,b"\0") or data[50]!=display.encode()):
            raise ValueError("Unknown Parallax Zoom Out resource metadata")
        strength=Fraction(str(value("Strength",3,0,100)))/100
        speed=Fraction(str(value("Speed",3,1,10)))
        ramp={"keys":[{"time":"0","value":str(1+strength),"ease":"smoothstep"},
                      {"time":str(1/speed),"value":"1"}]}
        native={"optic":"transform","optic_scale_x":float(1+strength),"optic_scale_y":float(1+strength),
                "optic_x":0,"optic_y":0,"optic_angle":0,"animation":{"clock":"clip_fraction",
                    "channels":{"optic_scale_x":ramp,"optic_scale_y":ramp}}}
        candidate["comparison"]="native-strength-scale-smooth-out-clip-fraction-speed-not-vendor-shader"
    elif eid==PSYCHEDELIC_WAVES_ID and profile in ANIMATED_PROFILES and set(values)=={"Range","RGB","Blur","Distort","Strength"}:
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":-1,"sale_mode":1,
                  "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":name,"user_string":{}}
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or maps
                or data[3]!=b"{94F6A29D-2CB1-4042-BCF6-B4A620205E07}".ljust(64,b"\0") or data[50]!=display.encode()
                or value("Range",5,0,100)!=0 or any(value(k,3,0,100)!=0 for k in ("Blur","Distort","Strength"))):
            raise ValueError("Unknown Psychedelic Waves active controls")
        native={"optic":"rgb_split","optic_spread":value("RGB",3,0,100)/100}
        candidate["comparison"]="native-rgb-split-only-zero-other-controls-not-vendor-kernel"
    elif eid in (MOTION_BLUR_ID,PHASE_BLUR_ID) and profile in ANIMATED_PROFILES:
        motion=eid==MOTION_BLUR_ID
        expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1 if motion else 0,
                  "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
                  "name":name,"resourceRate":-1,"user_string":{}}
        marker,label=(b"{F0E988BA-A0C7-452e-95E2-77DC9D51C3C0}",b"Motion Blur") if motion else (
            b"{0481D1DA-0DE1-459b-A24F-03DBE1A6F71D}",b"Radial Blur")
        if not motion:
            expected["resourceState"]=0
            if data[3]==b"{8EB857A4-BFFE-4bf9-B9C5-9E935194DAA3}".ljust(64,b"\0"):
                marker=b"{8EB857A4-BFFE-4bf9-B9C5-9E935194DAA3}"
            elif data[3]==b"{FBAC8881-C8E4-447d-854D-A09FE5121EE8}".ljust(64,b"\0"):
                marker=b"{FBAC8881-C8E4-447d-854D-A09FE5121EE8}"
                expected["source"]=1
                # The actual authored partial variant includes resourceState=0.
        if (set(data)!={3,7,12,50} or _digest(info)!=_digest(expected) or data[3]!=marker.ljust(64,b"\0")
                or data[50]!=label or maps):
            raise ValueError("Unknown motion/radial phase blur resource or animation")
        if motion:
            if set(values)!={"Blur","Speed"} or value("Speed",3,0,100)!=100:
                raise ValueError("Unknown motion blur speed or controls")
            native={"optic":"directional","optic_angle":0,"optic_amount":value("Blur",3,0,100)/100}
            candidate["comparison"]="native-horizontal-smear-speed-100-not-vendor-kernel"
        else:
            # The installed Blur descriptor supplies omitted PhaseIncrement=1,
            # ZoomRate=4 and alpha=100 for these exact default-bearing variants.
            if marker==b"{8EB857A4-BFFE-4bf9-B9C5-9E935194DAA3}" and not values:
                zoom,phase,alpha=4,1,100
            elif marker==b"{FBAC8881-C8E4-447d-854D-A09FE5121EE8}" and set(values)=={"ZoomRate","alpha"}:
                zoom,phase,alpha=value("ZoomRate",5,0,100),1,value("alpha",5,0,100)
            elif marker==b"{0481D1DA-0DE1-459b-A24F-03DBE1A6F71D}" and set(values)=={"ZoomRate","PhaseIncrement","alpha"}:
                zoom,phase,alpha=value("ZoomRate",5,0,100),value("PhaseIncrement",5,-3600,3600),value("alpha",5,0,100)
            else:
                raise ValueError("Unknown radial phase blur controls")
            native={"optic":"drawing_blur","optic_amount":zoom/100,
                    "optic_angle":phase,"optic_mix":alpha/100}
            candidate["comparison"]="native-zoom-spin-mix-not-vendor-phase-kernel"
    elif eid==SHINE_ID and profile in ANIMATED_PROFILES and set(values)=={"Angle","Stretch","Number","Intensity"}:
        expected={"id":59302070,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":1,"source":5,
                  "res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"",
                  "name":"Shine_Flare_1","resourceRate":-1,"user_string":{}}
        if (set(data)!={3,7,12,50,130} or _digest(info)!=_digest(expected)
                or data[3]!=b"{F023D6D0-10C2-43c4-B45A-DE21A92B7F9A}".ljust(64,b"\0") or data[50]!=b"Shine Flare 1"):
            raise ValueError("Unknown Shine Flare resource metadata")
        native={"optic":"shine_flare","optic_angle":value("Angle",3,-3600,3600),
                "optic_size":value("Stretch",3,0,100)/100,"optic_rays":value("Number",3,1,16),
                "optic_amount":value("Intensity",3,0,100)/100}
        bindings={"Angle":("optic_angle",3,Fraction(1)),"Stretch":("optic_size",3,Fraction(1,100)),
                  "Number":("optic_rays",3,Fraction(1)),"Intensity":("optic_amount",3,Fraction(1,100))}
        candidate["comparison"]="native-source-highlight-rays-not-vendor-kernel"
    elif eid in (HALATION_ID,HIGHLIGHT_GLOW_ID) and profile in ANIMATED_PROFILES and set(values)=={"Radius","Color","Glow","Intensity"}:
        if eid==HIGHLIGHT_GLOW_ID:
            expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"resourceRate":-1,"sale_mode":1,
                      "source":0,"res_sub_type":0,"res_type":3,"smart_res_relative_path":"","related_slug":"","name":name,"user_string":{}}
            if (set(data)!={3,7,12,50,130} or _digest(info)!=_digest(expected)
                    or data[3]!=b"{3719CEC2-3A8D-41d5-A572-A70BF288E2CD}".ljust(64,b"\0") or data[50]!=display.encode()):
                raise ValueError("Unknown Highlight Glow resource metadata")
            candidate["comparison"]="native-tinted-highlight-glow-not-vendor-kernel"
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
        if eid==RADIAL_ID and name=="BlurIntension" and profile==REACTIVE_PROFILE and any(
                key.get("Interpolation")==15 for key in parse_json(row["keyFrame"]["parameter"]).get("keyframeSets",[]) if isinstance(key,dict)):
            channels[output],hashes[name]=radial_endpoint_comparison(row)
            candidate["comparison"]="native-key-time-linear-radial-endpoint-token-15-unverified"
        else:
            channels[output],hashes[name]=optical_parameter_curve(row,name,factor=factor,kind=kind)
    if channels:
        native["animation"]={"clock":"source","channels":channels}
    validate_clip_optics([native],canvas)
    return {**candidate,"native":native,**({"curve_sha256":hashes} if hashes else {})}

"""Explicit native comparisons for observed Filmora programme-driven optics."""
from fractions import Fraction
from .filmora_basic import _digest
from .filmora_curve import optical_parameter_curve
from ..io import number, parse_json
from ..clip_optics import validate_clip_optics
from . import pin

PROFILE = "post-placement-reactive-optics-comparison"
MOTION_ID = "98CB97D0-574E-4FF7-903A-48838E9EE8A0"
SUN_ID = "9B478F78-6FE4-46b1-AF38-7C83100B7E5D"
COLOR_BLUR_ID = "CDD6ABAB-0A2B-44FF-A7F9-E962B6FD9CE1"
COLOR_SHIFT_ID = "253880C9-C926-46E5-A45E-256242F03E16"
ZOOM_ID = "515D06A2-41AC-4547-BB70-5293B475A83F"
GLITCH_ID = "18532725-D806-4262-9094-59759D4EBB8B"
# Exact resource metadata observed in the real projects. No shader code copied.
RESOURCES = {
    MOTION_ID: ("Audio Motion Blur",30959926,"Audio_Motion_Blur_Script",1,0,302,3,b"{78E9118D-759E-4865-85CE-D087D708D25A}",b"Audio Motion Blur"),
    SUN_ID: ("SunKissed",39011,"Sun_Kissed",0,1,0,3,b"{39C31A57-1317-4dee-8892-1CE593E98C0F}",b"Sun Kissed"),
    COLOR_BLUR_ID: ("ColorBlur",11923104,"3_Color_Blur_avatar",1,0,0,3,b"{19BB4154-D674-46a4-A27F-A105CC3709F2}",b"Color Blur"),
    COLOR_SHIFT_ID: ("Audio_Visualizer_ColorShift",1593502,"Audio_Visualizer_ColorShift",1,0,0,34,b"{47573D04-F1F0-4a2f-BA89-B3E0A9ED5412}",b"Audio-Driven ColorShift"),
    ZOOM_ID: ("Audio_Visualizer_Zoom",1630494,"Audio_Visualizer_Zoom",0,0,0,34,b"{901D25E7-CA3B-4a15-AC2A-F67DCC3036AC}",b"Audio-Driven Zoom"),
    GLITCH_ID: ("Glitch_Scan_Line",1300036,"4_Glitch_Scan_Line",0,1,0,4,b"{89DCD737-2296-42d6-9F3F-7B54FFB68752}",b"Weak Signal 1"),
}


PROGRAMME_PORT="filmora-visual-programme"


def programme_graph(rate):
    """Audible copy plus a visual-only 5 kHz lowpass (or full-band at lower rates)."""
    from ..audio_effect_graph import SCHEMA
    detector={"id":PROGRAMME_PORT,"type":"copy","inputs":["input"]}
    if rate>10000:
        detector.update(type="lowpass",frequency_hz=5000)
    return {"schema":SCHEMA,"nodes":[{"id":"audible","type":"copy","inputs":["input"]},detector],
            "output":"audible","visual_outputs":[PROGRAMME_PORT]}


def has_programme_port(value):
    if isinstance(value,dict):
        if value.get("kind")=="audio-graph" and value.get("scope")=="master" and value.get("node")==PROGRAMME_PORT:
            return True
        return any(has_programme_port(item) for item in value.values())
    return isinstance(value,list) and any(has_programme_port(item) for item in value)


def _audio_drive(assets, channels):
    keys={"effect-audio-source","effect-audio-analysis"}
    if assets is None or isinstance(assets,dict) and not keys.intersection(assets):
        return {"clock":"programme","motion":{"kind":"audio-graph","scope":"master","node":PROGRAMME_PORT},
                "axis":"rms","channels":channels}
    if not isinstance(assets,dict) or not keys<=set(assets):
        raise ValueError("Audio-driven effect requires both explicit local soundtrack and StemLab recording bindings")
    source=pin(assets["effect-audio-source"])
    analysis=pin(assets["effect-audio-analysis"])
    return {"clock":"programme","source":source,"motion":{"kind":"analysis","file":analysis,
            "source_sha256":source["sha256"],"frequency_hz":[0,5000],"reducer":"rms","outside":"error"},
            "channels":channels}


def reactive_candidate(effect,info,data,values,maps,canvas,assets):
    eid=effect["id"]
    display,rid,name,sale,source,sub,kind,marker,label=RESOURCES[eid]
    expected={"id":rid,"infoType":7,"is_custom":0,"smart_resource":0,"sale_mode":sale,"source":source,
              "res_sub_type":sub,"res_type":kind,"smart_res_relative_path":"","related_slug":"","name":name,"resourceRate":-1,"user_string":{}}
    keys={3,7,12,50,2002} if eid==MOTION_ID else {3,7,12,50}
    if (_digest(info)!=_digest(expected) or set(data)!=keys or data[3]!=marker.ljust(64,b"\0")
            or data[50]!=label or effect["display"]!=display):
        raise ValueError("Reactive optical resource identity mismatch")
    if eid!=GLITCH_ID and maps:
        raise ValueError("Unmapped reactive optical animation")
    def value(k,kind,lo,hi):
        p=values[k]
        if p["paramType"]!=kind or (kind==5 and type(p["unValue"]) is not int):
            raise ValueError("Unknown reactive effect parameter type")
        return number(p["unValue"],k,minimum=lo,maximum=hi)
    if eid==MOTION_ID:
        aux=[{"name":n,"id":id,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":1,"resourceRate":-1}
             for n,id in (("Direction_blur",766760),("Motion_Blur",1849514))]
        if parse_json(data[2002].decode("utf-8").rstrip("\0"))!=aux or set(values)!={"Sensitivity"}:
            raise ValueError("Unmapped audio motion blur resource chain")
        sensitivity=value("Sensitivity",3,0,2)
        native={"optic":"directional","optic_angle":0,"optic_amount":0,
                "audio_drive":_audio_drive(assets,{"optic_amount":[0,min(1,sensitivity)]})}
        comparison="native-directional-blur-from-programme-rms-not-vendor-script"
    elif eid in (COLOR_SHIFT_ID,ZOOM_ID):
        if set(values)!={"sensitivity"}:
            raise ValueError("Unknown audio visualizer controls")
        sensitivity=value("sensitivity",3,0,1)
        if eid==COLOR_SHIFT_ID:
            native={"optic":"hue_shift","optic_hue_turns":0,
                    "audio_drive":_audio_drive(assets,{"optic_hue_turns":[0,sensitivity]})}
            comparison="native-hue-shift-from-programme-rms-not-vendor-glitch"
        else:
            native={"optic":"transform","optic_scale_x":1,"optic_scale_y":1,
                    "audio_drive":_audio_drive(assets,{"optic_scale_x":[1,1+.5*sensitivity],"optic_scale_y":[1,1+.5*sensitivity]})}
            comparison="native-centred-zoom-from-programme-rms-not-vendor-shader"
    elif eid==SUN_ID:
        if set(values) not in (set(),{"alpha"}):
            raise ValueError("Unmapped SunKissed parameters")
        mix=value("alpha",5,0,100)/100 if "alpha" in values else 1
        native={"optic":"color_correction","optic_amount":1,"optic_mix":mix,
                "optic_warmth":.25,"optic_exposure":.1,"optic_highlights":.15}
        comparison="explicit-warm-sdr-grade-comparison-not-vendor-kernel"
    elif eid==COLOR_BLUR_ID:
        if set(values)!={"uEclosion","RBlurIntension","GBlurIntension","BBlurIntension","uEnhance"} or value("uEnhance",3,0,1)!=0:
            raise ValueError("Unmapped ColorBlur enhancement or parameters")
        radius=value("uEclosion",5,7,200)
        radii={f"optic_{c}_blur":radius*value(f"{c[0].upper()}BlurIntension",3,0,2) for c in ("red","green","blue")}
        if max(radii.values())>128:
            raise ValueError("Native channel blur radius exceeds bound")
        native={"optic":"channel_blur","optic_amount":1,**radii}
        comparison="explicit-alpha-weighted-channel-radius-comparison-not-vendor-shader"
    elif eid==GLITCH_ID:
        if set(values)!={"amount","strength","alpha"} or value("alpha",5,0,100)!=0 or len(maps)!=1:
            raise ValueError("Active glitch scan line requires native mapping")
        value("amount",3,0,1)
        value("strength",3,0,1)
        curve,digest=optical_parameter_curve(maps[0],"alpha",factor=Fraction(1,100),kind=5)
        if len(curve["keys"])!=1 or curve["keys"][0]["value"]!="0":
            raise ValueError("Glitch scan line has nonzero or nonconstant mix")
        return {"native":None,"comparison":"explicit-zero-mix-single-key-effect","curve_sha256":{"alpha":digest}}
    else:
        raise ValueError("Unknown reactive effect")
    validate_clip_optics([native],canvas)
    return {"native":native,"comparison":comparison}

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
AUDIO_BLUR_ID="9009E84E-EDB6-49B0-81D4-2349960A4D3D"
PULSE_ID="AED217D0-344B-47E7-B799-E508437165E4"
BEAM_ID="36CEF0E1-A453-4736-B955-706642BDEE87"
TURBULENCE_ID="0C47E50E-0460-4B23-8E10-71315085921E"
GLITCH5_ID="EEF9264E-930A-4C35-868C-4DFEF093DE28"
GLITCH6_ID="2E315066-EA28-467D-BEAA-57273B26D073"
# Exact resource metadata observed in the real projects. No shader code copied.
RESOURCES = {
    MOTION_ID: ("Audio Motion Blur",30959926,"Audio_Motion_Blur_Script",1,0,302,3,b"{78E9118D-759E-4865-85CE-D087D708D25A}",b"Audio Motion Blur"),
    SUN_ID: ("SunKissed",39011,"Sun_Kissed",0,1,0,3,b"{39C31A57-1317-4dee-8892-1CE593E98C0F}",b"Sun Kissed"),
    COLOR_BLUR_ID: ("ColorBlur",11923104,"3_Color_Blur_avatar",1,0,0,3,b"{19BB4154-D674-46a4-A27F-A105CC3709F2}",b"Color Blur"),
    COLOR_SHIFT_ID: ("Audio_Visualizer_ColorShift",1593502,"Audio_Visualizer_ColorShift",1,0,0,34,b"{47573D04-F1F0-4a2f-BA89-B3E0A9ED5412}",b"Audio-Driven ColorShift"),
    ZOOM_ID: ("Audio_Visualizer_Zoom",1630494,"Audio_Visualizer_Zoom",0,0,0,34,b"{901D25E7-CA3B-4a15-AC2A-F67DCC3036AC}",b"Audio-Driven Zoom"),
    AUDIO_BLUR_ID:("Audio_Visualizer_Blur",1607866,"Audio_Visualizer_Blur",0,0,0,34,b"{585F97FD-F190-4b3d-BE8E-48DB720BCA98}",b"Audio-Driven Blur"),
    PULSE_ID:("Audio-Driven Pulse Blur",1925870,"Audio_Driven_Pulse_Blur",1,0,0,34,b"{E3BA8E20-1FE2-40a9-B427-C011CF8C318F}",b"Audio Pulse Blur"),
    BEAM_ID:("Audio Light Beam",31004018,"Audio_Light_Beam_Script",1,5,302,3,b"{1CA28089-36BD-4f3a-976B-7D6590DB01AD}",b"Audio Light Beam"),
    TURBULENCE_ID:("Audio_Visualizer_Turbulence",1696334,"Audio_Visualizer_Turbulence",1,5,0,34,b"{583FFBFA-C73F-4652-A894-6CB0C789010B}",b"Audio Visualizer Turbulence"),
    GLITCH5_ID:("Audio_Visualizer_Glitch5",1593514,"Audio_Visualizer_Glitch2",1,5,0,34,b"{0B81515C-FFF4-4598-85B6-141266C2E6D9}",b"Audio-Driven Glitch 02"),
    GLITCH6_ID:("Audio_Visualizer_Glitch6",1544934,"Audio_Visualizer_Glitch3",0,5,0,34,b"{BCC6145E-0189-43e9-A4A2-3B174FF77701}",b"Audio-Driven Glitch 03"),
    GLITCH_ID: ("Glitch_Scan_Line",1300036,"4_Glitch_Scan_Line",0,1,0,4,b"{89DCD737-2296-42d6-9F3F-7B54FFB68752}",b"Weak Signal 1"),
}


# Exact observed Dmitri resource triples: marker, resourceRate, path-key
# presence, and allowed optional empty settings. Other versions still fail.
VARIANTS={
    COLOR_SHIFT_ID: [(RESOURCES[COLOR_SHIFT_ID][7],-1,True,False),
        (b"{4B027152-906F-48cf-B0A1-46F7DAF1ECDA}",-1,True,False),
        (b"{C6199450-5C33-4969-9D99-FCF2566E9930}",-1,True,False),
        (b"{4647390E-F8FB-43d6-BE05-4759B6B0C0DE}",-1,True,False)],
    MOTION_ID: [(RESOURCES[MOTION_ID][7],-1,True,False),
        (b"{801FFE5D-4823-4551-9150-6A3D0346BD82}",-1,True,False),
        (b"{07779E40-1C28-43b3-9EA0-72E66A1D4060}",6,True,False)],
    BEAM_ID:[(RESOURCES[BEAM_ID][7],6,True,True)],
    AUDIO_BLUR_ID:[(RESOURCES[AUDIO_BLUR_ID][7],-1,False,False),
        (b"{403C6BE1-38B0-466c-9BA4-8A6B38EAD5E4}",-1,True,True)],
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
    keys={3,7,12,50,2002} if eid in (MOTION_ID,BEAM_ID) else {3,7,12,50}
    matching=False
    for mark,rate,path_key,empty_settings in VARIANTS.get(eid,[(marker,-1,True,False)]):
        resource={**expected,"resourceRate":rate}
        if not path_key:
            resource.pop("smart_res_relative_path")
        if eid==COLOR_SHIFT_ID and mark==b"{C6199450-5C33-4969-9D99-FCF2566E9930}":
            resource.pop("source")
        if (_digest(info)==_digest(resource) and data[3]==mark.ljust(64,b"\0")
                and (set(data)==keys or empty_settings and set(data)==keys|{130} and data[130]==b"{}")):
            matching=True
            break
    if not matching or data[50]!=label or effect["display"]!=display:
        raise ValueError("Reactive optical resource identity mismatch")
    if eid not in (GLITCH_ID,BEAM_ID) and maps:
        raise ValueError("Unmapped reactive optical animation")
    def value(k,kind,lo,hi):
        p=values[k]
        if p["paramType"]!=kind or (kind==5 and type(p["unValue"]) is not int):
            raise ValueError("Unknown reactive effect parameter type")
        return number(p["unValue"],k,minimum=lo,maximum=hi)
    defaults={}
    curve_hashes={}
    if eid==TURBULENCE_ID:
        if values or maps:
            raise ValueError("Unknown Audio Visualizer Turbulence controls")
        # Observed installed declarative defaults; waveform and compressor
        # response are native comparison choices rather than vendor shader.
        defaults={"audio_min":0,"audio_max":.32,"frequency_min":0,"frequency_max":5000,
                  "compress_ratio":.33,"audio_type":0,"sensitivity":.85,"intensity":.5}
        drive={**_audio_drive(assets,{"optic_amount":[0,.85*.5]}),"input_range":[0,.32],"input_power":.33}
        native={"optic":"waves","optic_amount":0,"phase_clock":"source","audio_drive":drive}
        comparison="native-source-phase-wave-compressed-programme-rms-not-vendor-shader"
    elif eid==BEAM_ID:
        auxiliary=[{"name":"Shock_Beam","id":15887414,"res_type":3,"res_sub_type":0,
                    "is_custom":0,"infoType":7,"sale_mode":1,"resourceRate":-1}]
        if parse_json(data[2002].decode("utf-8").rstrip("\0"))!=auxiliary or set(values)!={"Sensitivity"} or len(maps)>1:
            raise ValueError("Unmapped audio light beam resource chain or parameters")
        sensitivity=value("Sensitivity",3,0,2)
        native={"optic":"light_beam","optic_amount":0,"optic_sensitivity":sensitivity,
                "phase_clock":"source","audio_drive":_audio_drive(assets,{"optic_amount":[0,1]})}
        if maps:
            spec,digest=optical_parameter_curve(maps[0],"Sensitivity",factor=Fraction(1),kind=3)
            native["animation"]={"clock":"source","channels":{"optic_sensitivity":spec}}
            curve_hashes["Sensitivity"]=digest
        comparison="native-source-phase-light-beam-from-programme-rms-not-vendor-script"
    elif eid==MOTION_ID:
        aux=[{"name":n,"id":id,"res_type":3,"res_sub_type":0,"is_custom":0,"infoType":7,"sale_mode":1,"resourceRate":-1}
             for n,id in (("Direction_blur",766760),("Motion_Blur",1849514))]
        if parse_json(data[2002].decode("utf-8").rstrip("\0"))!=aux or set(values) not in (set(),{"Sensitivity"}):
            raise ValueError("Unmapped audio motion blur resource chain")
        sensitivity=value("Sensitivity",3,0,2) if values else .5
        if not values:
            defaults["Sensitivity"]=sensitivity
        native={"optic":"directional","optic_angle":0,"optic_amount":0,
                "audio_drive":_audio_drive(assets,{"optic_amount":[0,min(1,sensitivity)]})}
        comparison="native-directional-blur-from-programme-rms-not-vendor-script"
    elif eid in (COLOR_SHIFT_ID,ZOOM_ID):
        if set(values)!={"sensitivity"} and not (eid==COLOR_SHIFT_ID and not values):
            raise ValueError("Unknown audio visualizer controls")
        sensitivity=value("sensitivity",3,0,1) if values else .5
        if not values:
            defaults["sensitivity"]=sensitivity
        if eid==COLOR_SHIFT_ID:
            native={"optic":"hue_shift","optic_hue_turns":0,
                    "audio_drive":_audio_drive(assets,{"optic_hue_turns":[0,sensitivity]})}
            comparison="native-hue-shift-from-programme-rms-not-vendor-glitch"
        else:
            native={"optic":"transform","optic_scale_x":1,"optic_scale_y":1,
                    "audio_drive":_audio_drive(assets,{"optic_scale_x":[1,1+.5*sensitivity],"optic_scale_y":[1,1+.5*sensitivity]})}
            comparison="native-centred-zoom-from-programme-rms-not-vendor-shader"
    elif eid in (AUDIO_BLUR_ID,PULSE_ID):
        if eid==AUDIO_BLUR_ID:
            if set(values) not in ({"threshold_min"},{"threshold_min","threshold_max"}):
                raise ValueError("Unknown Audio-Driven Blur parameters")
            lo=value("threshold_min",3,0,1)
            hi=value("threshold_max",3,0,1) if "threshold_max" in values else 1.
            if "threshold_max" not in values:
                defaults["threshold_max"]=hi
            if hi<=lo:
                raise ValueError("Audio-Driven Blur thresholds must increase")
            drive={**_audio_drive(assets,{"optic_amount":[0,1]}),"input_range":[lo,hi]}
        else:
            if values:
                raise ValueError("Unknown Audio Pulse Blur parameters")
            drive=_audio_drive(assets,{"optic_amount":[0,1]})
        native={"optic":"pulse_blur","optic_amount":0,"optic_sensitivity":1,"audio_drive":drive}
        comparison="native-alpha-correct-blur-from-programme-rms-not-vendor-script"
    elif eid in (GLITCH5_ID,GLITCH6_ID):
        if set(values)!={"sensitivity"}:
            raise ValueError("Unknown audio glitch controls")
        sensitivity=value("sensitivity",3,0,1)
        native={"optic":"rgb_split","optic_spread":0,"optic_mix":0,
                "audio_drive":_audio_drive(assets,{"optic_spread":[0,sensitivity],"optic_mix":[0,1]})}
        comparison="native-rms-rgb-split-comparison-not-vendor-glitch"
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
    return {"native":native,"comparison":comparison,**({"comparison_defaults":defaults} if defaults else {}),
            **({"curve_sha256":curve_hashes} if curve_hashes else {})}

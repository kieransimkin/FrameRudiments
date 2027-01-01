"""Installed colour preset control metadata, using the existing SDR mapping."""
from hashlib import sha256
import math
from pathlib import Path

from ..color_correction import validate_color_correction
from ..io import parse_json
from .filmora_catalog_assets import _relative_file, _within, MAX_DESCRIPTOR
from .filmora_color import SLIDERS, SELECTIVE_SLIDERS

FILES = {
    "60_color_Black&White": "Black&White.conf",
    "60_color_Blockbuster": "Blockbuster.conf",
    "60_color_Boost_Color": "Boost Color.conf",
    "60_color_Brighten": "Brighten.conf",
    "60_color_Cool": "Cool.conf",
    "60_color_Cool_Max": "Cool Max.conf",
    "60_color_Darken": "Darken.conf",
    "60_color_Elegant": "Elegant.conf",
    "60_color_Epic": "Epic.conf",
    "60_color_Fantasy": "Fantasy.conf",
    "60_color_Far_East": "Far East.conf",
    "60_color_Film_Stock": "Film Stock.conf",
    "60_color_Jungle": "Jungle.conf",
    "60_color_Lomo": "Lomo.conf",
    "60_color_Old_Film": "Old Film.conf",
    "60_color_Polaroid": "Polaroid.conf",
    "60_color_TV": "TV.conf",
    "60_color_Vignette_10": "Vignette 10.conf",
    "60_color_Vignette_2": "Vignette 2.conf",
    "60_color_Vignette_3": "Vignette 3.conf",
    "60_color_Vignette_4": "Vignette 4.conf",
    "60_color_Vignette_5": "Vignette 5.conf",
    "60_color_Vignette_6": "Vignette 6.conf",
    "60_color_Vignette_7": "Vignette 7.conf",
    "60_color_Vignette_8": "Vignette 8.conf",
    "60_color_Vignette_9": "Vignette 9.conf",
    "60_color_Vignette_Classic": "Vignette Classic.conf",
    "60_color_Warm": "Warm.conf",
    "60_color_Warm_Max": "Warm Max.conf",
}
HUE_BOUNDARIES = {
    "Red": (338,25), "Orange": (8,45), "Yellow": (35,100), "Green": (67.5,171),
    "Magenta": (281,330), "Purple": (258,280), "Blue": (195,250), "Aqua": (168,218),
}
# Only the observed neutral/active configuration is supported. Unrecognized
# controls must not silently disappear from the resulting native graph.
FIXED = {
    **{key:1 for key in ("bEnableWB","bEnableLUT","bEnableColor","bEnableLight","bEnableHSL",
                          "bEnableVignette","bEnableAutoColor","bEnableNewHSL")},
    "lut3dPath":"","highlights":50,"roundness":0,"threshold":0,"value":0,
    "autoColorInterMinVal":0,"autoColorInterMaxVal":0,"autoColorInterThreshold":-1,
    **{f"{band}_degree{side}Val":v for band,bounds in HUE_BOUNDARIES.items()
       for side,v in zip(("Min","Max"),bounds)},
}
VIGNETTE = {"amount":(-100,100),"feather":(0,100),"size":(0,100),"exposure":(-100,100)}
MAPPED = {**SLIDERS,**SELECTIVE_SLIDERS}


def inspect_colour_preset(folder,name):
    try:
        path=_relative_file(_within(Path(folder),"Data"),FILES[name],{".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if set(doc)!={"ColorAdjust","paramValues"} or doc["paramValues"]!={}:
            return None
        values={}
        nested=parse_json(doc["ColorAdjust"])
        if set(nested)!={"paramList"}:
            return None
        for item in nested["paramList"]:
            key, param = item["name"],item["fxParam"]
            if (set(item)!={"name","fxParam"} or set(param)!={"paramType","unValue","valid"}
                    or key in values or param["valid"] is not True):
                return None
            v=param["unValue"]
            if key in FIXED:
                expected_type=6 if key=="lut3dPath" else 5 if key.startswith("bEnable") or key in (
                    "autoColorInterMinVal","autoColorInterMaxVal") else 3
                if param["paramType"]!=expected_type or v!=FIXED[key] or type(v) is bool:
                    return None
            elif key in MAPPED or key in VIGNETTE:
                lo,hi=VIGNETTE.get(key,(-100,100))
                if param["paramType"]!=3 or type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
                    return None
            else:
                return None
            values[key]=v
        if set(values)!=set(FIXED)|set(VIGNETTE)|set(MAPPED):
            return None
        native=validate_color_correction({target:values[key]/100 for key,target in MAPPED.items()})
        return {"kind":"colour-preset-graph","descriptor_sha256":sha256(raw).hexdigest(),
                "native_sdr":native,"vignette":{k:values[k] for k in VIGNETTE},
                "hue_range_scope":"fixed-native-hue-band-comparison",
                "comparison_scope":"native-adjustment-comparison-editor-parity-unverified"}
    except (KeyError,OSError,ValueError,TypeError,AttributeError):
        return None


def colour_preset_graph(row,*,install_root):
    recipe=row["colour_preset_recipe"]
    if inspect_colour_preset(_within(install_root,row["location"]),row["name"])!=recipe:
        raise ValueError("Installed colour preset descriptor changed since catalogue audit")
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    def optic(mode,**controls):
        nonlocal prior
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":"optical","inputs":[prior],"optic":mode,
                      **{"optic_"+k:v for k,v in controls.items()}})
        prior=uid
    if any(recipe["native_sdr"].values()):
        optic("color_correction",amount=1,**recipe["native_sdr"])
    d=recipe["vignette"]
    if d["exposure"]:
        optic("color_correction",amount=1,exposure=d["exposure"]/100)
    if d["amount"]:
        optic("white_vignette" if d["amount"]>0 else "vignette",
              amount=abs(d["amount"])/100,softness=d["feather"]/100,size=d["size"]/100)
    return {"nodes":nodes,"output":prior}

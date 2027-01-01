"""Installed colour plugin components, using shared native SDR and LUT graphs."""
from pathlib import Path
from hashlib import sha256

from ..effect_graph import EffectGraph
from ..color_correction import validate_color_correction
from ..io import parse_json,number
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR
from .filmora_color import SLIDERS,SELECTIVE_SLIDERS
from .filmora_catalog_colour_presets import VIGNETTE

GLOBAL={**SLIDERS,**SELECTIVE_SLIDERS}
V2={"saturation":"saturation","vibrance":"vibrance","exposure":"exposure","brightness":"brightness",
    "contrast":"contrast","highlight":"highlights","shadow":"shadows","white":"white_level","black":"black_level"}
WB={k:SLIDERS[k] for k in ("u_temperature","u_tint")}
COLOUR={k:SLIDERS[k] for k in ("u_temperature","u_tint","u_vibrance","u_saturation")}
LIGHT={k:v for k,v in SLIDERS.items() if k not in COLOUR}
# Family, component, local descriptor, exact GUID, native controls.
COMPONENTS={
    ("AdjustColor","Combined"):("AdjustColor.conf","662E16ED-4524-4D13-AAE9-11DBA0C63E17","combined",GLOBAL),
    ("AdjustColor","Colour"):("Color.json","434A8B6B-0804-4760-BE79-04CBCBB2E335","sdr",COLOUR),
    ("AdjustColor","HSL"):("HSL.json","0C976476-D935-44F3-9712-D98BFED1458D","sdr",SELECTIVE_SLIDERS),
    ("AdjustColor","Light"):("Light.json","13692E2A-52B4-4A1E-808B-CBB92E92DF0D","sdr",LIGHT),
    ("AdjustColor","Vignette"):("Vignette.json","AFFC9844-F334-4FE4-992F-1C222C3E8A37","vignette",{}),
    ("AdjustColorV2","3D LUT"):("3DLUTV2/Data/3dlutv2.conf","71CE89D0-42F8-44CC-8272-B4157BC13227","lut",{}),
    ("AdjustColorV2","Adjust colour"):("Adjustcolor/Data/adjustcolorv2.conf","8B45A8D6-EC32-4E6D-932F-F8F2F952D829","sdr",V2),
    ("AdjustColorV2","Clarity"):("Clarity/Data/Clarity.conf","EC8DB8E2-FFD2-4B2D-AB97-45DF76A9DAFF","clarity",{}),
    ("AdjustColorV2","Temperature"):("Color_Tempreture/Data/Color_Tempreture.conf","9AB7B9AA-86D7-4860-9C5A-2836F61D63B3","sdr",WB),
    ("AdjustColorV2","HSL"):("HSLV2/Data/HSLV2.conf","3DD045C6-B84A-44DC-866B-763CAB7DD401","sdr",SELECTIVE_SLIDERS),
    ("AdjustColorV2","Vignette"):("VignetteV2/Data/VignetteV2.conf","1E9B8778-A456-4EA0-A84C-6CB35AB8B1BC","vignette",{}),
}


def inspect_colour_component(folder,family,component):
    try:
        rel,guid,mode,mapped=COMPONENTS[family,component]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".json",".conf"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"]!=guid:
            return None
        fields=mapped.keys()| (VIGNETTE.keys() if mode in ("combined","vignette") else
                              {"intensity","saturation"} if mode=="clarity" else {"alpha"} if mode=="lut" else set())
        params={}
        ignored=[]
        for p in doc["PARAMS"]:
            name=p["NAME"]
            if name in params or name in ignored:
                return None
            if name not in fields:
                ignored.append(name)
                continue
            lo,hi,d=p["MIN"],p["MAX"],p["DEFAULT"]
            number(d,name,minimum=lo,maximum=hi)
            params[name]={"default":d,"min":lo,"max":hi}
        if set(params)!=fields:
            return None
        return {"family":family,"component":component,"guid":guid,"descriptor_sha256":sha256(raw).hexdigest(),
                "mode":mode,"controls":params,"unmapped_controls":sorted(ignored)}
    except (KeyError,TypeError,ValueError,OSError,AttributeError):
        return None


def component_rows(item,app_root):
    for family,component in COMPONENTS:
        if item.name!=family:
            continue
        rec=inspect_colour_component(item,family,component)
        if rec is None:
            continue
        yield {"key":f"builtin:effect-plugin-component:{family}:{component}",
               "kind":"effect-plugin-component","name":f"{family}: {component}","availability":"installed-builtin",
               "location":item.relative_to(app_root).as_posix(),"descriptors":[],
               "colour_component_recipe":rec}


def colour_component_graph(row,install_root,controls):
    rec=row["colour_component_recipe"]
    if inspect_colour_component(_within(install_root,row["location"]),rec["family"],rec["component"])!=rec:
        raise ValueError("Installed colour component changed")
    _,_,mode,mapped=COMPONENTS[rec["family"],rec["component"]]
    controls={} if controls is None else controls
    permitted=rec["controls"].keys()|({"lut_asset","lut_encoding"} if mode=="lut" else set())
    if not isinstance(controls,dict) or set(controls)-permitted:
        raise ValueError("Unknown or unverified native colour component control")
    d={k:v["default"] for k,v in rec["controls"].items()}
    for k,v in controls.items():
        if k in d:
            f=rec["controls"][k]
            number(v,k,minimum=f["min"],maximum=f["max"])
            d[k]=v
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    def optic(style,**params):
        nonlocal prior
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":"optical","inputs":[prior],"optic":style,
                      **{"optic_"+k:v for k,v in params.items()}})
        prior=uid
    if mapped:
        native=validate_color_correction({target:d[k]/100 for k,target in mapped.items()})
        if any(native.values()):
            optic("color_correction",amount=1,**native)
    if mode in ("combined","vignette"):
        for k,(lo,hi) in VIGNETTE.items():
            number(d[k],k,minimum=lo,maximum=hi)
        if d["exposure"]:
            optic("color_correction",amount=1,exposure=d["exposure"]/100)
        if d["amount"]:
            optic("white_vignette" if d["amount"]>0 else "vignette",amount=abs(d["amount"])/100,
                  softness=d["feather"]/100,size=d["size"]/100)
    if mode=="clarity":
        if d["intensity"]:
            optic("clarity",amount=d["intensity"]/100)
        if d["saturation"]!=100:
            optic("color_correction",amount=1,saturation=d["saturation"]/100-1)
    if mode=="lut":
        from ..cube_lut import validate_lut_node
        if not {"lut_asset","lut_encoding"}<=set(controls):
            raise ValueError("Explicit pinned local LUT and encoding required")
        prior="lut"
        nodes.append(validate_lut_node({"id":prior,"type":"pinned_lut","inputs":["a"],
                     "lut_asset":controls["lut_asset"],"lut_encoding":controls["lut_encoding"],"mix":d["alpha"]/100}))
    if prior=="a":
        nodes.append({"id":"neutral","type":"copy","inputs":["a"]})
        prior="neutral"
    graph={"nodes":nodes,"output":prior}
    EffectGraph(graph)
    return graph

"""Reusable post-placement contour recipe based exclusively on original clip alpha."""
from fractions import Fraction
from math import cos, tau
from PIL import ImageColor
from .io import number


def validate_contour(stage):
    required={"optic","width","spread","blur","strength","palette","core_color"}
    optional={"period_seconds","period_beats","pulse_depth","clock"}
    if (not isinstance(stage,dict) or set(stage)-required-optional or not required<=set(stage)
            or stage["optic"]!="alpha_contour"):
        raise ValueError("Invalid alpha contour controls")
    for name,limit in (("width",64),("spread",64),("blur",128),("strength",1)):
        number(stage[name],name,minimum=0,maximum=limit)
    palette=stage["palette"]
    if not isinstance(palette,list) or not 2<=len(palette)<=8:
        raise ValueError("Alpha contour palette requires 2..8 opaque colors")
    for c in palette+([stage["core_color"]] if stage["core_color"] is not None else []):
        if not isinstance(c,str) or len(ImageColor.getrgb(c))!=3:
            raise ValueError("Alpha contour requires opaque colors")
    if {"period_seconds","period_beats"}&set(stage):
        if "period_beats" in stage:
            if "period_seconds" in stage or stage.get("clock")!="beat":
                raise ValueError("Beat contour period requires the beat clock only")
            number(stage["period_beats"],"period_beats",minimum=.001,maximum=256)
        else:
            if stage.get("clock") not in ("clip","source","timeline"):
                raise ValueError("Animated contour requires an explicit phase clock")
            number(stage["period_seconds"],"period_seconds",minimum=.001,maximum=60)
        number(stage.get("pulse_depth",0),"pulse_depth",minimum=0,maximum=1)
    elif {"clock","pulse_depth"}&set(stage):
        raise ValueError("Contour phase controls require a period")


def sample_contour(stage,time):
    sampled={k:v for k,v in stage.items() if k not in ("clock","period_seconds","period_beats","pulse_depth")}
    period=stage.get("period_beats",stage.get("period_seconds"))
    if period is None:
        return sampled
    phase=float((time/Fraction(str(period)))%1)
    pulse=1-stage.get("pulse_depth",0)*(1-cos(tau*phase))/2
    palette=stage["palette"]
    at=phase*len(palette)
    index=int(at)%len(palette)
    weight=at-int(at)
    a,b=ImageColor.getrgb(palette[index]),ImageColor.getrgb(palette[(index+1)%len(palette)])
    colour="#%02x%02x%02x"%tuple(round(x+(y-x)*weight) for x,y in zip(a,b))
    sampled.update(palette=[colour,colour],strength=stage["strength"]*pulse)
    return sampled


def append_contour(nodes,stage,prefix,previous):
    """Add graph branches from the unmodified placed/keyed source, not prior FX edges."""
    def add(suffix,inputs,**config):
        name=f"{prefix}-{suffix}"
        nodes.append({"id":name,"inputs":inputs,**config})
        return name

    def paint(name,palette):
        return add(name+"-paint",[name],type="layer_style",style_type="gradient_overlay",
                   gradient_angle=90,gradient_stops=[{"id":f"c{i}","position":i/(len(palette)-1),"color":color}
                       for i,color in enumerate(palette)])

    layers=[]
    if stage["spread"] or stage["blur"]:
        halo=add("halo",["source"],type="layer_style",style_type="outer_glow",style_output="effect",
                 style_color="#ffffff",style_spread=stage["spread"],style_blur=stage["blur"],style_strength=stage["strength"])
        layers.append(paint(halo,stage["palette"]))
    if stage["width"]:
        core=add("core",["source"],type="layer_style",style_type="outline",style_output="effect",
                 style_color=stage["core_color"] or "#ffffff",style_width=stage["width"],style_strength=stage["strength"])
        layers.append(core if stage["core_color"] else paint(core,stage["palette"]))
    if not layers:
        return add("output",[previous],type="copy")
    return add("output",[*layers,previous],type="composite",mode="over")

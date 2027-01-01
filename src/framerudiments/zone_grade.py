"""Luminance-selective exposure and colour grading on SDR image sources."""
from colorsys import hsv_to_rgb
from PIL import Image

from .io import fields, number
from .transforms import MAX_TRANSFORM_PIXELS
from .color_wheels import adjust_hsl

CONTROLS = {"exposure": (-6,6), "saturation": (0,4), "angle": (0,360), "strength": (0,1)}
DEFAULTS = {"exposure":0,"saturation":1,"angle":0,"strength":0}
RANGES = {"low":(-16,16),"high":(-16,16),"threshold":(-16,16),"falloff":(0,1)}
LUMA = (.2126,.7152,.0722)


def _controls(value):
    return {k: number(value.get(k,DEFAULTS[k]),k,minimum=lo,maximum=hi)
            for k,(lo,hi) in CONTROLS.items()}


def validate_zone_grade(config):
    fields(config, {"global", "zones"}, "zone grade")
    glob=config.get("global",{})
    fields(glob,set(CONTROLS),"global wheel")
    zones=config.get("zones",[])
    if not isinstance(zones,list) or len(zones)>16:
        raise ValueError("Zone grade requires at most 16 ordered zones")
    out=[]
    for z in zones:
        fields(z,set(CONTROLS)|set(RANGES)|{"direction"},"zone")
        if not set(RANGES)|{"direction"} <= set(z):
            raise ValueError("Zone requires low, high, threshold, falloff and direction")
        limits={k:number(z[k],k,minimum=lo,maximum=hi) for k,(lo,hi) in RANGES.items()}
        if not limits["low"]<limits["threshold"]<limits["high"] or z["direction"] not in ("below","above"):
            raise ValueError("Invalid zone bounds or direction")
        out.append({**limits,"direction":z["direction"],**_controls(z)})
    return {"global":_controls(glob),"zones":out}


def zone_weight(ev, zone):
    """Smooth one-sided threshold, with fractional falloff toward each bound."""
    import numpy as np
    threshold=zone["threshold"]
    fraction=zone["falloff"]
    if not fraction:
        weights=(ev>=threshold).astype(np.float32)
    else:
        left=threshold-fraction*(threshold-zone["low"])
        right=threshold+fraction*(zone["high"]-threshold)
        t=np.clip((ev-left)/(right-left),0,1)
        weights=t*t*(3-2*t)
    return weights if zone["direction"]=="above" else 1-weights


def zone_grade(image, config, *, mix=1):
    """Use linearized sRGB luminance in stops relative to 18% grey.

    Zone weights are computed before grading. Exposure and hue-directed
    channel-stop vectors add, saturation factors multiply. Convert back to
    encoded SDR and apply saturation in HSL. This is not PQ/HLG or a vendor
    HDR transfer implementation. Transparent RGB and alpha are preserved.
    """
    import numpy as np
    config=validate_zone_grade(config)
    mix=number(mix,"zone grade mix",minimum=0,maximum=1)
    if image.mode!="RGBA" or image.width*image.height>MAX_TRANSFORM_PIXELS:
        raise ValueError("Zone grade requires bounded RGBA")
    def active(z):
        return z["exposure"]!=0 or z["saturation"]!=1 or z["strength"]!=0
    zones=[z for z in config["zones"] if active(z)]
    glob=config["global"]
    if not mix or not (zones or active(glob)):
        return image.copy()
    luma_vector=np.array(LUMA,dtype=np.float32)
    def tint(z):
        rgb=np.array(hsv_to_rgb(z["angle"]/360,1,1),dtype=np.float32)
        return (rgb-rgb@luma_vector)*z["strength"]
    global_stops=glob["exposure"]+tint(glob)
    zone_stops=[z["exposure"]+tint(z) for z in zones]
    result=Image.new("RGBA",image.size)
    rows=max(1,min(128,262144//image.width))
    try:
        for y in range(0,image.height,rows):
            with image.crop((0,y,image.width,min(y+rows,image.height))) as tile:
                raw=np.array(tile,dtype=np.uint8)
            original=raw[...,:3].astype(np.float32)/255
            linear=np.where(original<=.04045,original/12.92,((original+.055)/1.055)**2.4)
            luma=linear@luma_vector
            ev=np.log2(np.maximum(luma,.18*2**-16)/.18)
            stops=np.broadcast_to(global_stops,linear.shape).copy()
            saturation=np.full(luma.shape,glob["saturation"],dtype=np.float32)
            for z, delta in zip(zones,zone_stops):
                weight=zone_weight(ev,z)
                stops+=weight[...,None]*delta
                saturation*=1+weight*(z["saturation"]-1)
            graded=np.clip(linear*np.exp2(stops),0,1)
            rgb=np.where(graded<=.0031308,12.92*graded,1.055*graded**(1/2.4)-.055)
            rgb=adjust_hsl(np.clip(rgb,0,1),np.zeros_like(luma),saturation)
            changed=(stops!=0).any(axis=-1)|(saturation!=1)
            rgb=np.where(changed[...,None],rgb,original)
            output=np.rint((original*(1-mix)+rgb*mix)*255).clip(0,255).astype(np.uint8)
            raw[...,:3]=np.where(raw[...,3:4]>0,output,raw[...,:3])
            with Image.fromarray(raw) as block:
                result.paste(block,(0,y))
        return result
    except BaseException:
        result.close()
        raise

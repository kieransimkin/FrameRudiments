"""Source-pixel fragments with deterministic, history-free release and drift.

Shares the existing image placement/straight-alpha compositor with native
shatter & tear; unlike the free emitter, each source texel belongs to exactly
one authored cutout. Progress is normalized, not a separate motion clock.
"""
import math
import random

from PIL import Image
from .transforms import place_rgba

FRAGMENT_DEFAULTS={
    "fragment_size":8., "fragment_budget":1024, "fragment_seed":41,
    "fragment_wind_x":.25, "fragment_wind_y":.1,
    "fragment_scatter":.2, "fragment_stagger":.65, "fragment_shrink":.5,
}
FRAGMENT_RANGES={
    "fragment_size":(1,128), "fragment_wind_x":(-2,2), "fragment_wind_y":(-2,2),
    "fragment_scatter":(0,2), "fragment_stagger":(0,.95), "fragment_shrink":(0,1),
}
FRAGMENT_FIELDS=frozenset(FRAGMENT_DEFAULTS)


def validate_fragments(config):
    for key,(lo,hi) in {"progress":(0,1),**FRAGMENT_RANGES,
                       "fragment_budget":(1,4096),"fragment_seed":(0,2**32-1)}.items():
        val=config.get(key,FRAGMENT_DEFAULTS.get(key,0))
        if type(val) not in (int,float) or not math.isfinite(val) or not lo<=val<=hi:
            raise ValueError(f"{key} must be finite within [{lo}, {hi}]")
        if key in ("fragment_budget","fragment_seed") and type(val) is not int:
            raise ValueError(f"{key} must be an integer")


def fragment_cell_size(bounds, requested, budget):
    """Choose smallest integer cell no smaller than requested fitting count cap."""
    w,h=bounds[2]-bounds[0],bounds[3]-bounds[1]
    cell=max(1,math.ceil(requested),math.ceil(math.sqrt(w*h/budget)))
    while math.ceil(w/cell)*math.ceil(h/cell)>budget:
        cell+=1
    return cell


def render_fragment_drift(image,config,progress,bounds):
    if progress==0:
        return image.copy()
    result=Image.new("RGBA",image.size)
    if progress==1 or bounds is None:
        return result
    cell=fragment_cell_size(bounds,config.get("fragment_size",8),config.get("fragment_budget",1024))
    seed=config.get("fragment_seed",41)
    stagger=config.get("fragment_stagger",.65)
    wind_x=config.get("fragment_wind_x",.25)
    wind_y=config.get("fragment_wind_y",.1)
    spread=config.get("fragment_scatter",.2)
    shrink=config.get("fragment_shrink",.5)
    ordinal=0
    # Assemble the untouched remainder at exact source coordinates first,
    # then composite only released fragments. No source texel is duplicated.
    moving=[]
    for y in range(bounds[1],bounds[3],cell):
        for x in range(bounds[0],bounds[2],cell):
            right,bottom=min(x+cell,bounds[2]),min(y+cell,bounds[3])
            tile=image.crop((x,y,right,bottom))
            ordinal+=1
            if not tile.getchannel("A").getbbox():
                continue
            rng=random.Random((seed<<13)^ordinal)
            release=rng.random()*stagger
            age=max(0.,(progress-release)/(1-release))
            if age==0:
                result.alpha_composite(tile,(x,y))
                continue
            drift_x=(wind_x+rng.uniform(-spread,spread))*age*image.width
            drift_y=(wind_y+rng.uniform(-spread,spread))*age*image.height
            opacity=min(1.,(1-age)/.25)
            scale=max(.01,1-shrink*age)
            moving.append((tile,((x+right)/2+drift_x,(y+bottom)/2+drift_y),scale,opacity))
    for tile,centre,scale,opacity in moving:
        if opacity<1:
            tile.putalpha(tile.getchannel("A").point(lambda value:round(value*opacity)))
        place_rgba(result,tile,centre,scale=scale,anchor=(tile.width/2,tile.height/2))
    return result

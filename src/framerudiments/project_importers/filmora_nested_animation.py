"""Explicit native bubble masks and beat-sampled texture assets."""
from pathlib import Path
from PIL import Image

from ..effect_graph import EffectGraph
from ..io import number
from ..sprite_animation import SpriteSheet
from . import pin

IDENTITIES={
    "TextureAnimation":("TextureAnimation.conf","EEECC02B-EDFD-4130-A77B-71D6E038DB60"),
    "VertMovingBubbleMask":("Data/VertMovingBubbleMask.conf","C2ACEAC8-2F94-48E7-82BA-A72A0B451EE9"),
    "VertMovingBubbleMask2":("Data/VertMovingBubbleMask2.conf","305E1AC6-A8A4-435F-9F40-ADCCEDBD3104"),
}


def texture_plan(controls,canvas):
    required={"sheet_asset","sprite_animation","center","width_px"}
    if not isinstance(controls,dict) or set(controls)!=required:
        raise ValueError("Explicit sheet_asset, sprite_animation, center and width_px required")
    ref=controls["sheet_asset"]
    if not isinstance(ref,dict) or set(ref)!={"path","sha256"} or not isinstance(ref["path"],str):
        raise ValueError("Texture animation requires a digest-pinned local sheet")
    path=Path(ref["path"])
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=32*1024*1024:
        raise ValueError("Texture sheet needs bounded explicit local file")
    pinned=pin(path)
    if pinned["sha256"]!=ref["sha256"]:
        raise ValueError("Pinned texture sheet changed")
    cfg=controls["sprite_animation"]
    if not isinstance(cfg,dict) or not {"columns","rows","cycle_beats","clock"}<=cfg.keys():
        raise ValueError("Explicit texture cell grid and native beat clock required")
    center=controls["center"]
    if not isinstance(center,list) or len(center)!=2:
        raise ValueError("Texture center must be two pixel coordinates")
    for x,limit in zip(center,canvas):
        number(x,"texture center",minimum=0,maximum=limit)
    width=number(controls["width_px"],"texture width",minimum=1,maximum=16384)
    with Image.open(path) as im:
        if getattr(im,"n_frames",1)!=1 or im.width*im.height>67_108_864:
            raise ValueError("Explicit single row-major texture sheet required")
        sheet=SpriteSheet(im,cfg)
        count=sheet.columns*sheet.rows
        sheet.close()
    if pin(path)["sha256"]!=pinned["sha256"]:
        raise ValueError("Pinned texture sheet changed during validation")
    layer={"id":"filmora-texture-animation","type":"sprite","asset":pinned,"center":center,"width":width,
           "sprite_animation":cfg}
    return {"kind":"native-beat-sprite-texture-plan","sprite_layer":layer,"cell_count":count,
            "comparison_scope":"explicit native sheet and beat clock, vendor UV/frame selector unverified",
            "output_parity":"unverified"}


def bubble_graph(progress,canvas,controls):
    required={"bubbles","travel_px","invert"}
    if not isinstance(controls,dict) or set(controls)!=required or type(controls["invert"]) is not bool:
        raise ValueError("Explicit bubbles, signed travel_px and invert required")
    bubbles=controls["bubbles"]
    if not isinstance(bubbles,list) or not 1<=len(bubbles)<=8:
        raise ValueError("Explicit moving bubble mask requires 1..8 circles")
    w,h=canvas
    travel=number(controls["travel_px"],"vertical travel",minimum=-2*h,maximum=2*h)
    nodes=[{"id":"a","type":"source"},{"id":"opaque","type":"procedural_field","inputs":["a"],
        "field_type":"constant","field_value":1,"field_output":"grayscale","field_alpha_source":"opaque"}]
    masks=[]
    for i,b in enumerate(bubbles):
        if not isinstance(b,dict) or set(b)!={"x","y","radius_px"}:
            raise ValueError("Bubble requires x, y and native radius_px")
        x=number(b["x"],"bubble x",minimum=0,maximum=1)
        y=number(b["y"],"bubble y",minimum=0,maximum=1)+travel/h*progress
        radius=number(b["radius_px"],"bubble radius",minimum=.5,maximum=min(w,h)/2)
        if y+radius/h<=0 or y-radius/h>=1:
            continue
        key=f"bubble-{i}"
        masks.append(key)
        nodes.append({"id":key,"type":"optical","inputs":["opaque"],"optic":"path_ellipse","optic_amount":1,
            "optic_path_width":2*radius/w,"optic_path_height":2*radius/h,"optic_x":x-.5,"optic_y":y-.5})
    if not masks:
        nodes.append({"id":"empty","type":"opacity","inputs":["opaque"],"opacity":0})
        masks=["empty"]
    nodes.append({"id":"result","type":"matte","inputs":["a",*masks],"matte_channel":"alpha",
                  "mask_combine":"max","invert":controls["invert"]})
    graph={"nodes":nodes,"output":"result"}
    EffectGraph(graph)
    return graph

"""Pinned visual colour/alpha-video comparison without fetching or decoding audio."""
from functools import lru_cache
from fractions import Fraction
from pathlib import Path

from PIL import Image
from .io import file_ref, number
from .video_adapters import VideoInput

OVERLAY_NODE_FIELDS={"overlay_asset","overlay_alpha_asset","overlay_frame"}


@lru_cache(maxsize=8)
def _index(path,digest):
    source=VideoInput.open(path,sha256=digest)
    if source.is_vfr or source.nominal_rate<=0 or not 1<=source.frame_count<=500 or source.width*source.height>8_294_400:
        raise ValueError("Pinned overlay needs bounded CFR visual frames")
    return source


def validated_pair(color,alpha,base=None):
    """Both streams must be exact hash-pinned and frame-aligned."""
    refs=[file_ref(v,base or Path.cwd()) for v in (color,alpha)]
    pair=[_index(ref["path"],ref["sha256"]) for ref in refs]
    a,b=pair
    if (a.width,a.height,a.timestamps)!=(b.width,b.height,b.timestamps):
        raise ValueError("Pinned overlay colour and alpha videos must have matching presentation geometry")
    return [{k:ref[k] for k in ("path","sha256")} for ref in refs],pair


def validate_overlay_node(node,asset_base=None):
    if not OVERLAY_NODE_FIELDS<=set(node) or type(node["overlay_frame"]) is not int:
        raise ValueError("Pinned overlay requires two video pins and an exact frame ordinal")
    refs,pair=validated_pair(node["overlay_asset"],node["overlay_alpha_asset"],asset_base)
    if not 0<=node["overlay_frame"]<pair[0].frame_count:
        raise ValueError("Pinned overlay frame outside aligned presentation index")
    number(node.get("mix",1),"overlay mix",minimum=0,maximum=1)
    return {**node,"overlay_asset":refs[0],"overlay_alpha_asset":refs[1]}


def select_overlay_frame(color,alpha,fraction):
    _,pair=validated_pair(color,alpha)
    source=pair[0]
    if not isinstance(fraction,Fraction):
        raise ValueError("Overlay sampling requires an exact clip fraction")
    fraction=min(Fraction(1),max(Fraction(0),fraction))
    # Use one frame interval beyond the final PTS so sample positions are
    # distributed over the whole bounded video, including its final frame.
    extent=source.timestamps[-1]+1/source.nominal_rate
    return source.frame_at(fraction*extent)


def render_overlay(image,node):
    """Blend aligned decoded colour through its alpha-video mask within input coverage."""
    refs,pair=validated_pair(node["overlay_asset"],node["overlay_alpha_asset"])
    index=node["overlay_frame"]
    mix=node.get("mix",1)
    if mix==0:
        return image.copy()
    with pair[0].read(index) as color,pair[1].read(index) as alpha:
        with color.resize(image.size,Image.Resampling.LANCZOS) as resized,alpha.convert("L") as luma:
            with luma.resize(image.size,Image.Resampling.LANCZOS) as mask:
                with mask.point(lambda n:round(n*mix)) as weighted,image.convert("RGB") as rgb:
                    with Image.composite(resized,rgb,weighted) as mixed:
                        result=mixed.convert("RGBA")
                        result.putalpha(image.getchannel("A"))
                        return result


def prepare_project_overlay_assets(project,spec):
    from copy import deepcopy
    if not isinstance(spec,dict) or not isinstance(spec.get("nodes"),list):
        return spec
    if not any(isinstance(n,dict) and n.get("type")=="pinned_overlay" for n in spec["nodes"]):
        return spec
    prepared=deepcopy(spec)
    for i,node in enumerate(prepared["nodes"]):
        if isinstance(node,dict) and node.get("type")=="pinned_overlay":
            node=validate_overlay_node(node,project.base)
            for k in ("overlay_asset","overlay_alpha_asset"):
                ref=project.ref(node[k])
                node[k]={name:ref[name] for name in ("path","sha256")}
            prepared["nodes"][i]=node
    return prepared

"""Pinned visual colour/alpha-video comparison without fetching or decoding audio."""
from functools import lru_cache
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageChops
from .io import file_ref, number
from .video_adapters import VideoInput
from .effect_graph_blend import BLEND_MODES,composite_blend

OVERLAY_NODE_FIELDS={"overlay_asset","overlay_alpha_asset","overlay_frame","overlay_layout","overlay_blend","overlay_pose","overlay_composite"}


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


def validated_single(asset,layout,base=None):
    if layout not in ("rgb","stacked_vertical_color_alpha","rgba_video_vp9"):
        raise ValueError("Unknown single-video overlay layout")
    ref=file_ref(asset,base or Path.cwd())
    source=_index(ref["path"],ref["sha256"])
    if layout=="rgba_video_vp9" and (source.codec!="vp9" or not source.embedded_alpha):
        raise ValueError("Pinned RGBA video requires tagged VP9 embedded alpha")
    if layout=="stacked_vertical_color_alpha" and source.height%2:
        raise ValueError("Stacked overlay needs equal colour and alpha halves")
    return {k:ref[k] for k in ("path","sha256")},source


def validated_image(asset,base=None):
    ref=file_ref(asset,base or Path.cwd())
    with Image.open(ref["path"]) as source:
        if source.format!="PNG" or source.mode!="RGBA" or source.width*source.height>8_294_400 or getattr(source,"n_frames",1)!=1:
            raise ValueError("Pinned image overlay requires a bounded single RGBA PNG")
    return {k:ref[k] for k in ("path","sha256")}


def validate_overlay_node(node,asset_base=None):
    if not {"overlay_asset","overlay_frame"}<=set(node) or type(node["overlay_frame"]) is not int:
        raise ValueError("Pinned overlay requires exact video pins and a frame ordinal")
    layout=node.get("overlay_layout","paired")
    blend=node.get("overlay_blend","normal")
    policy=node.get("overlay_composite","within_input")
    if policy not in ("within_input","over") or (policy=="over" and layout not in ("rgba_image","rgba_video_vp9")):
        raise ValueError("Source-over requires an embedded-alpha visual plate")
    if blend not in BLEND_MODES:
        raise ValueError("Unknown pinned overlay blend")
    if layout in ("rgba_image","rgba_video_vp9"):
        if "overlay_alpha_asset" in node or (layout=="rgba_image" and node["overlay_frame"]!=0):
            raise ValueError("Single pinned PNG needs frame zero and embedded alpha")
        pose=node.get("overlay_pose",{})
        if not isinstance(pose,dict) or set(pose)-{"scale","x","y","rotation"}:
            raise ValueError("Unknown pinned image pose")
        for key,low,high,default in (("scale",0,2,1),("x",-1,2,.5),("y",-1,2,.5),("rotation",0,360,0)):
            number(pose.get(key,default),key,minimum=low,maximum=high)
        number(node.get("mix",1),"overlay mix",minimum=0,maximum=1)
        if layout=="rgba_image":
            return {**node,"overlay_asset":validated_image(node["overlay_asset"],asset_base)}
        ref,source=validated_single(node["overlay_asset"],layout,asset_base)
        if not 0<=node["overlay_frame"]<source.frame_count:
            raise ValueError("Pinned overlay frame outside aligned presentation index")
        return {**node,"overlay_asset":ref}
    if "overlay_pose" in node:
        raise ValueError("Overlay pose requires a pinned RGBA image or VP9 alpha video")
    if layout=="paired":
        if "overlay_alpha_asset" not in node:
            raise ValueError("Paired overlay needs its separate alpha video")
        refs,pair=validated_pair(node["overlay_asset"],node["overlay_alpha_asset"],asset_base)
        source=pair[0]
        checked={**node,"overlay_asset":refs[0],"overlay_alpha_asset":refs[1]}
    else:
        if "overlay_alpha_asset" in node:
            raise ValueError("Single-video overlay cannot bind a second alpha stream")
        ref,source=validated_single(node["overlay_asset"],layout,asset_base)
        checked={**node,"overlay_asset":ref}
    if not 0<=node["overlay_frame"]<source.frame_count:
        raise ValueError("Pinned overlay frame outside aligned presentation index")
    number(node.get("mix",1),"overlay mix",minimum=0,maximum=1)
    return checked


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


def select_single_frame(asset,layout,fraction,*,aspect=None):
    _,source=validated_single(asset,layout)
    if not isinstance(fraction,Fraction):
        raise ValueError("Overlay sampling requires an exact clip fraction")
    height=source.height//2 if layout=="stacked_vertical_color_alpha" else source.height
    if aspect is not None and source.width*aspect[1]!=height*aspect[0]:
        raise ValueError("Overlay colour plane does not match declared aspect")
    extent=source.timestamps[-1]+1/source.nominal_rate
    return source.frame_at(min(Fraction(1),max(Fraction(0),fraction))*extent)


def select_loop_frame(asset,layout,seconds):
    _,source=validated_single(asset,layout)
    if not isinstance(seconds,Fraction):
        raise ValueError("Overlay loop requires exact clip seconds")
    extent=source.timestamps[-1]+1/source.nominal_rate
    return source.frame_at(seconds%extent)


def _blend_overlay(image,color,alpha,mix,mode):
    with color.convert("RGB") as rgb_plate, rgb_plate.resize(image.size,Image.Resampling.LANCZOS) as resized, alpha.convert("L") as luma:
        with luma.resize(image.size,Image.Resampling.LANCZOS) as mask:
            with mask.point(lambda n:round(n*mix)) as weighted,image.convert("RGB") as rgb:
                if mode=="screen":
                    blended=ImageChops.screen(rgb,resized)
                elif mode=="multiply":
                    blended=ImageChops.multiply(rgb,resized)
                elif mode=="normal":
                    blended=resized.copy()
                else:
                    # Reuse native SDR blend maths on opaque colour plates;
                    # the separate video mask and base coverage remain authoritative.
                    with rgb.convert("RGBA") as a,resized.convert("RGBA") as b,composite_blend(a,b,mode) as c:
                        blended=c.convert("RGB")
                with blended,Image.composite(blended,rgb,weighted) as mixed:
                    result=mixed.convert("RGBA")
                    result.putalpha(image.getchannel("A"))
                    return result


def render_overlay(image,node):
    """Blend decoded visual colour through its mask inside input coverage."""
    index=node["overlay_frame"]
    mix=node.get("mix",1)
    layout=node.get("overlay_layout","paired")
    mode=node.get("overlay_blend","normal")
    if layout in ("rgba_image","rgba_video_vp9"):
        from .transforms import transform_rgba
        d=node.get("overlay_pose",{})
        scale=d.get("scale",1)
        if mix==0 or scale==0:
            return image.copy()
        if layout=="rgba_image":
            ref=validated_image(node["overlay_asset"])
            plate=Image.open(ref["path"])
        else:
            _,source=validated_single(node["overlay_asset"],layout)
            plate=source.read(index,rgba=True)
        with plate:
            # Native aspect-preserving fit, then apply the explicitly authored
            # fractional canvas pose. Never stretch or flatten source alpha.
            factor=min(image.width/plate.width,image.height/plate.height)*scale
            with transform_rgba(plate,scale=factor,rotation=d.get("rotation",0),
                    offset=((d.get("x",.5)-.5)*image.width,(d.get("y",.5)-.5)*image.height),size=image.size) as placed:
                with placed.getchannel("A") as alpha:
                    if node.get("overlay_composite")=="over":
                        placed.putalpha(alpha.point(lambda n:round(n*mix)))
                        return composite_blend(image,placed,mode)
                    return _blend_overlay(image,placed,alpha,mix,mode)
    if layout=="paired":
        _,pair=validated_pair(node["overlay_asset"],node["overlay_alpha_asset"])
        if mix==0:
            return image.copy()
        with pair[0].read(index) as color,pair[1].read(index) as alpha:
            return _blend_overlay(image,color,alpha,mix,mode)
    _,source=validated_single(node["overlay_asset"],layout)
    if mix==0:
        return image.copy()
    with source.read(index) as frame:
        if layout=="rgb":
            with Image.new("L",frame.size,255) as alpha:
                return _blend_overlay(image,frame,alpha,mix,mode)
        w,h=frame.size
        with frame.crop((0,0,w,h//2)) as color,frame.crop((0,h//2,w,h)) as alpha:
            return _blend_overlay(image,color,alpha,mix,mode)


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
                if k not in node:
                    continue
                ref=project.ref(node[k])
                node[k]={name:ref[name] for name in ("path","sha256")}
            prepared["nodes"][i]=node
    return prepared

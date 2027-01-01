"""Resolve installed animation references to established native graph operators.

No vendor renderer or private shader is invoked. All named comparisons are
explicit, independently authored choices; character/MG2D remain separate.
"""
from fractions import Fraction
from pathlib import Path

from ..keyframes import exact_rational
from ..video_clip import VideoGeometryAnimation,VideoPlacement
from .filmora_catalog_assets import _within
from .filmora_catalog_motion import _read

# Additional exact installed transition GUID/name pairs. Resolve styles from
# the existing catalogue registry, rather than maintaining another renderer.
EXTRA_TRANSITIONS={
    "136d4ad9-f8e6-44ef-8485-730f0f269ffd":("Drop1","drop"),
    "0caa397e-6eb2-4e51-9df7-b7ddb338eb22":("Fade1","fade"),
    "0fbdabad-9bc5-42e7-9596-ec20ac763806":("Pixelate","Pixelate"),
    "664a7041-693d-47c1-81cb-dfaa211d485b":("Twrl","Twrl"),
    "evaporate 1":("Evaporate","Evaporate 1"),
}
TRANSITION_TITLES={
    "A679E80D-8647-4028-A366-6BFFEE34715A":"Crosszoom",
    "976B2502-3B22-4dd4-AEB4-0AAA2C1E5AC8":"Doorway",
    "667A322D-7351-44fd-AACC-17B0F766DA5F":"Erase",
    "FD4A4891-4E1C-4e05-B290-8195CC55E8C5":"LinearWipe",
    "668D3D30-43B8-41ef-A222-86E7912A497E":"Pinwheel",
    "925C36FB-9EE1-4fca-899F-549D8328F2DC":"Push",
    "1EE81222-189E-4159-A917-D15EE518D2FF":"Roll clockwise",
    "97D5B991-903E-43bc-9B03-A808F74692D3":"Round zoom out",
    "2D4099D2-9B28-437f-8FEB-2A7E25C0B549":"Skew right split",
}
ALGORITHMS={
    "953621cc-6153-4bfd-850d-ca26e32e4e23":("Up Roll","roll","up"),
    "6eeb6d91-a237-473c-9dcf-c754de365085":("Down Roll","roll","down"),
    "b5b513bd-d6ff-4142-8265-0850b6bc4c16":("Left Roll","roll","left"),
    "f2a199f6-44fe-48b3-84d0-d58da2624421":("Right Roll","roll","right"),
    "13c68e5a-746d-4645-8a84-52cbbb7f113b":("Right Dir Insert","directional","right"),
    "8c3b822d-8c59-4a7b-af96-56e280cfb7c0":("Down Dir Insert","directional","down"),
    "0a6ee4ab-01bc-4d82-aa52-03ffa6f708dc":("Left Dir Insert","directional","left"),
    "c6163b42-a2c4-45e2-8d5f-347a0ccc2631":("Up Dir Insert","directional","up"),
    "09913f15-9c83-438f-a226-0eb26e8b8f7a":("Up Insert","insert","up"),
    "7a5b04fb-9ae0-46e7-b6cc-62ba64d8e16d":("Down Insert","insert","down"),
}
SCENES={"animation_scene_in","animation_scene_out","animation_scene_loop"}
NONE_IDS={
    "{16C94426-3ECA-4c21-85F9-2168AD696BE6}":"animation_scene_out",
    "{523F3728-4E9A-4dec-BEE2-DD0E7FA5B1AC}":"animation_scene_loop",
    "{84FAF68F-7521-406a-9CC5-39426C504407}":"animation_scene_in",
}


def transition_reference(name,identity):
    from .filmora_catalog import BUILTIN_TRANSITIONS,BUILTIN_TRANSITION_NAMES
    for guid,(_,_,_,style) in BUILTIN_TRANSITIONS.items():
        if guid.casefold()==identity.casefold() and TRANSITION_TITLES.get(guid)==name:
            return style
    pair=EXTRA_TRANSITIONS.get(identity.casefold())
    if pair is not None and pair[0]==name:
        return BUILTIN_TRANSITION_NAMES[pair[1]]
    return None


def inspect_animation_reference(folder):
    """Resolve only installed, identity-pinned explicit native comparisons."""
    try:
        folder=Path(folder)
        info,info_sha=_read(_within(folder,"info.json"))
        param,param_sha=_read(_within(folder,"param.conf"))
        scene=info["category"]
        if (info["uuid"]!=folder.name or info["Version"]!=2 or info["type"]!=256
                or info["isDefaultItem"]!=1 or scene not in SCENES or set(param)!={"Animation","paramValues"}):
            return None
        controls=param["paramValues"]
        if set(controls)!={"AnimationScene","AnimationType"} or controls["AnimationScene"]!=scene:
            return None
        kind=controls["AnimationType"]
        result={"info_sha256":info_sha,"param_sha256":param_sha,"scene":scene,"name":info["title"],"kind":kind}
        if kind=="animation_type_none":
            return result if (NONE_IDS.get(folder.name)==scene and param["Animation"]=="None" and info["title"]=="None") else None
        file=param["Animation"]
        if not isinstance(file,str) or Path(file).name!=file or not file.endswith(".json"):
            return None
        doc,digest=_read(_within(folder,file))
        if set(doc)!={"animation","projectName","projectVersion","serializationVersion"}:
            return None
        a=doc["animation"]
        if set(a)!={"name","stringParam","type"} or a["name"]!=info["title"] or not isinstance(a["stringParam"],str):
            return None
        name,identity=a["name"],a["stringParam"]
        result.update(file=file,sha256=digest,reference_id=identity)
        if kind=="animation_type_transition" and a["type"]==4 and scene!="animation_scene_loop":
            style=transition_reference(name,identity)
            return {**result,"style":style} if style is not None else None
        if kind=="animation_type_algorithm" and a["type"]==2:
            chosen=ALGORITHMS.get(identity.casefold())
            if chosen is None or chosen[0]!=name or (scene=="animation_scene_loop")!=(chosen[1]=="roll"):
                return None
            return {**result,"algorithm":chosen[1],"direction":chosen[2]}
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return None
    return None


def _clock(duration_beats,duration_seconds,start_beat):
    if duration_beats is not None and duration_seconds is not None:
        raise ValueError("Specify one scene animation duration unit")
    if duration_beats is not None:
        duration=exact_rational(duration_beats,"animation duration beats")
        start=exact_rational(start_beat,"animation start beat")
        clock="beat"
    else:
        duration=exact_rational(duration_seconds if duration_seconds is not None else 1,"animation duration seconds")
        start=Fraction(0)
        clock="clip"
    if not 0<duration<=3600 or not 0<=start<=86400-duration:
        raise ValueError("Invalid scene animation timing")
    return clock,start,duration


def reference_preview(row,progress,*,install_root,canvas,duration_beats,duration_seconds,start_beat):
    recipe=row["animation_reference"]
    folder=_within(install_root,row["location"])
    if inspect_animation_reference(folder)!=recipe:
        raise ValueError("Installed animation reference changed after audit")
    if recipe["kind"]=="animation_type_none":
        return {"nodes":[{"id":"a","type":"source"}],"output":"a"}
    clock,start,duration=_clock(duration_beats,duration_seconds,start_beat)
    entering=recipe["scene"]=="animation_scene_in"
    if recipe["kind"]=="animation_type_transition" or recipe.get("algorithm")=="directional":
        style=recipe.get("style","wipe")
        node={"id":"result","type":"transition","inputs":["blank","a"] if entering else ["a","blank"],
              "transition_style":style,"progress":progress}
        if "direction" in recipe:
            node["direction"]=recipe["direction"]
        if duration_beats is not None:
            node["timing"]={"clock":"continuous","start_beat":float(start),"duration_beats":float(duration)}
        elif duration_seconds is not None:
            node["progress_ramp"]={"keys":[{"time":0,"value":0},{"time":float(duration),"value":1}]}
        return {"nodes":[{"id":"a","type":"source"},{"id":"blank","type":"opacity","inputs":["a"],"opacity":0},node],
                "output":"result"}
    # Insert and roll use the existing placement engine, with exact full-
    # canvas travel and one explicit loop period rather than an unrelated fade.
    if not isinstance(canvas,(tuple,list)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Scene animation needs a bounded canvas")
    direction=recipe["direction"]
    axis="x" if direction in ("left","right") else "y"
    distance=canvas[0 if axis=="x" else 1]*(1 if direction in ("right","down") else -1)
    rolling=recipe["algorithm"]=="roll"
    values=((-distance,distance) if rolling else (-distance,0) if entering else (0,distance))
    animation={"clock":clock,"channels":{"offset_"+axis:{"keys":[
        {"time":str(start),"value":str(values[0])},{"time":str(start+duration),"value":str(values[1])}]}}}
    VideoGeometryAnimation.from_spec(animation)
    placement={"animation":animation}
    VideoPlacement.from_spec(placement,canvas,canvas)
    return {"kind":"native-video-geometry-animation","placement":placement,"clock":clock,"duration":str(duration),
            "repeat":"one-loop-period" if rolling else "once","comparison":"named-native-layer-motion",
            "output_parity":"unverified"}

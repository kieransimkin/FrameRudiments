"""Resolve installed animation references to established native graph operators.

No vendor renderer or private shader is invoked. All named comparisons are
explicit, independently authored choices; character/MG2D remain separate.
"""
from fractions import Fraction
from pathlib import Path
import xml.etree.ElementTree as ET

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

# Observed XML control identities. The visual recipes interpret only broad
# perceptual families; numeric vendor duration/interpolation IDs are retained
# as evidence, not passed off as identical spline/scheduler semantics.
CHARACTER_RECIPES={
    "Type Writer":(1,{0},{"easing":"step","stagger":.95}),
    "Random 2":(6,{0},{"order":"random","easing":"step","stagger":.92}),
    "Random":(6,{0,2,205},{"order":"random","blur_em":.35,"stagger":.85,"rotation":12,"pattern":"alternate"}),
    "RichTick":(5,{0,203},{"rotation":25,"scale_x":.65,"scale_y":.65,"pattern":"alternate","stagger":.8}),
    "Cinema style":(3,{0,7},{"scale_y":.0625,"stagger":.72}),
    "String Blur":(20,{0,2},{"blur_em":.35,"stagger":.65}),
    "Wavy style":(21,{0,6},{"offset_y_em":.9,"scale_y":.6,"pattern":"alternate","stagger":.8}),
    "Doomo Design":(6,{0,6,2},{"scale_x":3,"scale_y":3,"blur_em":.35,"order":"random","stagger":.7}),
}

# Exact installed MG2D reference IDs and scene names. These native
# independent recipes move glyphs or words, not the entire composited frame.
# Opaque vendor shader/algorithm code is not inspected or reproduced.
MG2D_RECIPES={
    "MG_2d_13":({"in":"Forward Rotation Appears","out":"Forward Rotation Disappears"},{"rotation":105,"scale_x":.3,"offset_y_em":.4}),
    "MG_2d_04":({"in":"Single-word Enlargement","out":"Single-word Shrinks"},{"unit":"word","scale_x":.15,"scale_y":.15}),
    "MG_2d_07":({"out":"Lightning Flashes Out"},{"easing":"flash","order":"random","stagger":.85,"offset_x_em":.35,"pattern":"alternate"}),
    "MG_2d_11":({"in":"Lower-left Rotation Appears","out":"Lower-left Rotation Disappears"},{"rotation":-85,"offset_x_em":-1,"offset_y_em":1}),
    "MG_2d_10":({"in":"Rotate Upwards","out":"Rotate Downwards"},{"rotation":170,"offset_y_em":1,"scale_y":.4}),
    "MG_2d_43":({"in":"Character Page Roll-in","out":"Character Page Roll-out"},{"scale_x":.04,"rotation":-32,"offset_x_em":-.45,"stagger":.88}),
    "MG_2d_40":({"in":"Wavy Appearance","out":"Wavy Disappearance"},{"offset_y_em":1,"pattern":"wave","stagger":.72}),
    "MG_2d_01":({"in":"Typewriter Pops Out","out":"Typewriter Pops Away"},{"scale_x":.15,"scale_y":.15,"easing":"bounce","stagger":.92}),
    "MG_2d_12":({"in":"Right Rotation Appears","out":"Right Rotation Disappears"},{"rotation":95,"offset_x_em":1}),
    "MG_2d_21":({"in":"Single Character Gathers","out":"Single Character Separates"},{"offset_x_em":3,"offset_y_em":.65,"pattern":"fan","order":"centre"}),
    "MG_2d_02":({"in":"Jump from Below","out":"Leap Downwards"},{"offset_y_em":2,"easing":"bounce","stagger":.78}),
    "MG_2d_23":({"in":"Vertical Rotation Appears","out":"Vertical Rotation Disappears"},{"scale_x":.04,"rotation":12,"stagger":.75}),
    "MG_2d_09":({"in":"Appearing Verbatim","out":"Disappear Verbatim"},{"unit":"word","easing":"step","stagger":.95}),
    "MG_2d_06":({"in":"Characters Flash In","out":"Characters Flash Out"},{"easing":"flash","stagger":.8}),
    "MG_2d_25":({"in":"Character Fluctuation Amplification","out":"Character Fluctuations Shrink"},{"scale_x":.35,"scale_y":.35,"offset_y_em":.7,"pattern":"wave","easing":"bounce"}),
    "MG_2d_22":({"in":"Verbatim Enlargement","out":"Verbatim Reduction"},{"unit":"word","scale_x":.45,"scale_y":.45,"easing":"bounce"}),
    "MG_2d_33":({"in":"Fade in Shake","out":"Fade Out Shake"},{"offset_x_em":.6,"rotation":12,"pattern":"wave","stagger":.45}),
    "MG_2d_41":({"in":"Center Gradually Appears","out":"Center Gradually Disappears"},{"order":"centre","stagger":.9}),
    "MG_2d_32":({"in":"Random Flashing In","out":"Random Flashing Out"},{"order":"random","easing":"flash","stagger":.85}),
    "MG_2d_16":({"in":"Upper-left Flip Appears","out":"Upper-left Flip Disappears"},{"scale_x":.06,"scale_y":.3,"offset_x_em":-.7,"offset_y_em":-.7,"rotation":-35}),
    "MG_2d_34":({"in":"Scatter and Fly in","out":"Scatter and Fly out"},{"offset_x_em":3,"offset_y_em":2.5,"rotation":65,"pattern":"fan","order":"random"}),
    "MG_2d_08":({"in":"Typewriter Upwards","out":"Characters Disappear Downwards"},{"offset_y_em":1.3,"stagger":.94,"easing":"linear"}),
    "MG_2d_05":({"in":"Typewriter Appears","out":"Characters Disappear"},{"easing":"step","stagger":.95}),
    "MG_2d_20":({"in":"Enlarge and Pop Out","out":"Shrink and Pop Away"},{"scale_x":.08,"scale_y":.08,"easing":"bounce","stagger":.6}),
    "MG_2d_42":({"in":"Left Side Flips In","out":"Left Side Flips Out"},{"scale_x":.04,"offset_x_em":-1,"stagger":.85}),
    "MG_2d_15":({"in":"Upward Flip Appears","out":"Upward Flip Disappears"},{"scale_y":.04,"offset_y_em":-.8,"rotation":12}),
}


def _character_recipe(name,xml):
    known=CHARACTER_RECIPES.get(name)
    if known is None or not isinstance(xml,str) or len(xml)>8192 or "<!" in xml:
        return None
    root=ET.fromstring(xml)
    if root.tag!="AnimationParam" or root.attrib!={"MotionID":"","TransitionID":""}:
        return None
    controls=[]
    for e in root:
        if (e.tag!="AnimationConfig" or len(e) or set(e.attrib)!={"AnimationType","InterpolateType","DurationType",
                    "StartValue","EndValue","Property"}):
            return None
        row={k:int(v) for k,v in e.attrib.items()}
        if (row["AnimationType"] not in (0,1) or row["InterpolateType"] not in (0,101,102,103)
                or row["DurationType"] not in (0,known[0]) or not -1000<=row["StartValue"]<=1000
                or not -1000<=row["EndValue"]<=1000):
            return None
        controls.append(row)
    for scene in (0,1):
        rows=[r for r in controls if r["AnimationType"]==scene]
        if len(rows)!=len(known[1]) or {r["Property"] for r in rows}!=known[1]:
            return None
        opacity=next(r for r in rows if r["Property"]==0)
        if (opacity["StartValue"],opacity["EndValue"])!=((0,255) if scene==0 else (255,0)):
            return None
    return controls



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
        if kind=="animation_type_char" and scene!="animation_scene_loop":
            if set(a)!={"name","charXml","type"} or a["name"]!=info["title"] or a["type"]!=3:
                return None
            controls=_character_recipe(a["name"],a["charXml"])
            return {**result,"file":file,"sha256":digest,"character_controls":controls} if controls is not None else None
        if set(a)!={"name","stringParam","type"} or a["name"]!=info["title"] or not isinstance(a["stringParam"],str):
            return None
        name,identity=a["name"],a["stringParam"]
        result.update(file=file,sha256=digest,reference_id=identity)
        if kind=="animation_type_MG2D" and a["type"]==5 and scene!="animation_scene_loop":
            chosen=MG2D_RECIPES.get(identity)
            short="in" if scene=="animation_scene_in" else "out"
            return result if chosen and chosen[0].get(short)==name else None
        if kind=="animation_type_transition" and a["type"]==4 and scene!="animation_scene_loop":
            style=transition_reference(name,identity)
            return {**result,"style":style} if style is not None else None
        if kind=="animation_type_algorithm" and a["type"]==2:
            chosen=ALGORITHMS.get(identity.casefold())
            if chosen is None or chosen[0]!=name or (scene=="animation_scene_loop")!=(chosen[1]=="roll"):
                return None
            return {**result,"algorithm":chosen[1],"direction":chosen[2]}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ET.ParseError):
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
    if recipe["kind"] in ("animation_type_char","animation_type_MG2D"):
        from ..text_unit_animation import TextUnitAnimation
        is_char=recipe["kind"]=="animation_type_char"
        controls=CHARACTER_RECIPES[recipe["name"]][2] if is_char else MG2D_RECIPES[recipe["reference_id"]][1]
        spec={"clock":"beat" if clock=="beat" else "cue_seconds","start":str(start),"duration":str(duration),
              "scene":"in" if entering else "out","unit":"glyph",**controls}
        TextUnitAnimation(spec)
        return {"kind":"native-timed-subtitle-style-patch","style_patch":{"unit_animation":spec},
                "comparison":"named-native-character-animation" if is_char else "named-native-motion-graphics-animation",
                "output_parity":"unverified","source_descriptor_sha256":recipe["sha256"],
                **({"observed_controls":recipe["character_controls"]} if is_char else {"opaque_reference_id":recipe["reference_id"]})}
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

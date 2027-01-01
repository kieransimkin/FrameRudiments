"""Identity-bound comparisons for installed core, service and default effects."""
from pathlib import Path
from hashlib import sha256
import math

from ..io import parse_json
from .filmora_catalog_assets import _within,_relative_file,MAX_DESCRIPTOR
from .filmora_ai_services import AI_IDENTITIES,AI_WORKFLOW,ai_service_graph

IDENTITIES={
    ("default-effect-normal", "audio_ducking"): ("description.json", "audio/effect/ducking"),
    ("default-effect-normal", "dehum"): ("description.json", "audio/effect/dehum"),
    ("default-effect-normal", "dewind"): ("description.json", "audio/effect/dewind"),
    ("default-effect-advanced", "Cinema_219"): ("Cinema 21_9.conf", "78226871-9C6D-453B-B259-5FD4B63C05BC"),
    ("default-effect-advanced", "HumanSegmentationBackChange"): ("HumanSegmentationBackChange.conf", "496B0B93-9A49-4280-BB77-E939E2D51139"),
    ("default-effect-advanced", "HumanSegmentationCaptureBlur"): ("HumanSegmentationCaptureBlur.conf", "1AEA14C6-59BC-491F-A1D1-EB02009706B7"),
    ("default-effect-advanced", "HumanSegmentationHairEffect"): ("Data/HumanSegmentationHairEffect.conf", "B4CF1D0F-D10A-1613-6EF4-A4F0D0364978"),
    ("default-effect-advanced", "Mosaic"): ("roiBlur.conf", "43E7D729-DCA4-420D-A6CB-0DDCA64F8C51"),
    ("default-effect-advanced", "pipBorder"): ("PipBorder.conf", "7565A3DC-6BE2-48BA-9080-886E34EC497D"),
    ("core-effect", "crop_pan_zoom"): ("description.json", "video/effect/crop-pan-zoom"),
    ("core-effect", "panoramicrectify"): ("description.json", "video/effect/panoramicrectify"),
    ("core-effect", "trackmatte"): ("description.json", "video/effect/trackmatte"),
    ("core-effect", "transform"): ("description.json", "video/effect/transform"),
    ("service-effect", "ai_mask"): ("description.json", "video/effect/aimask"),
    ("service-effect", "complex_mask"): ("description.json", "video/effect/complexmask"),
    ("service-effect", "custom_mask"): ("description.json", "video/effect/custommask"),
    ("service-effect", "DoubleLineMask"): ("description.json", "video/effect/doublelinemask"),
    ("service-effect", "effect_chain_mask"): ("description.json", "video/effect/effectchainmask"),
    ("service-effect", "EllipseMask"): ("description.json", "video/effect/ellipsemask"),
    ("service-effect", "FiveStarMask"): ("description.json", "video/effect/fivestarmask"),
    ("service-effect", "HeartMask"): ("description.json", "video/effect/heartmask"),
    ("service-effect", "horizontal_filp"): ("description.json", "video/effect/horizontal_filp"),
    ("service-effect", "motion"): ("description.json", "video/effect/motion"),
    ("service-effect", "path_dropshadow"): ("description.json", "graphic/effect/path_dropshadow"),
    ("service-effect", "path_fill"): ("description.json", "graphic/effect/path_fill"),
    ("service-effect", "path_innershadow"): ("description.json", "graphic/effect/path_innershadow"),
    ("service-effect", "path_stroke"): ("description.json", "graphic/effect/path_stroke"),
    ("service-effect", "RoundRectMask"): ("description.json", "video/effect/roundrectmask"),
    ("service-effect", "SingleLineMask"): ("description.json", "video/effect/singlelinemask"),
    ("service-effect", "TextMask"): ("description.json", "video/effect/textmask"),
    ("service-effect", "transform_immediately"): ("description.json", "video/effect/transform_immediately"),
    ("service-effect", "vertical_filp"): ("description.json", "video/effect/vertical_filp"),
    ("video-merge", "colorBlending"): ("colorBlending.conf", "66C81C1A-CE2F-44EB-977B-0AFBD6063A7C"),
    ("video-merge", "overlay"): ("overlay.conf", "56D37319-8F37-4593-BBAF-9FF0A6318D02"),
}
STEREO_IDENTITIES={("service-effect","Stereoscopic"):("description.json","video/effect/stereoscopic")}
CORNER_IDENTITIES = {("service-effect","path_graphic_cornerpin"):("description.json","graphic/effect/corner_pin")}
MERGE_UTILITY_IDENTITIES = {
    ("video-merge","channelControl"):("channelControl.conf","80770BC9-904D-437F-9521-51C4B91B3B09"),
    ("video-merge","imageResizeNearest"):("imageResizeNearest.conf","892D1D4B-90F3-4795-BF20-D9AB8E7703E3"),
}
PATH_STAGE_IDENTITIES = {
    ("service-effect","path"):("description.json","graphic/effect/path"),
    ("service-effect","path_render"):("description.json","graphic/effect/path_render"),
    ("service-effect","path_trim"):("description.json","graphic/effect/path_trim"),
    ("service-effect","shape_render"):("description.json","graphic/effect/shape_render"),
    ("service-effect","path_bind"):("description.json","graphic/effect_bind/path_bind"),
    ("service-effect","path_clear"):("description.json","graphic/effect/path_clear"),
}
PATH_INFRASTRUCTURE={"path_bind","path_clear"}
PATH_IDENTITIES = {('service-effect', 'path_graphic_arrow'): ('description.json', 'graphic/effect/path_graphic_arrow'), ('service-effect', 'path_graphic_circle'): ('description.json', 'graphic/effect/path_graphic_circle'), ('service-effect', 'path_graphic_line'): ('description.json', 'graphic/effect/path_graphic_line'), ('service-effect', 'path_graphic_polygon'): ('description.json', 'graphic/effect/path_graphic_polygon'), ('service-effect', 'path_graphic_rect'): ('description.json', 'graphic/effect/path_graphic_rect'), ('service-effect', 'path_graphic_star'): ('description.json', 'graphic/effect/path_graphic_star'), ('service-effect', 'path_graphic_triangle'): ('description.json', 'graphic/effect/path_graphic_triangle'), ('service-effect', 'path_slider'): ('description.json', 'graphic/effect/slider')}
SHAPES={"DoubleLineMask":"band","EllipseMask":"ellipse","FiveStarMask":"star","HeartMask":"heart",
        "RoundRectMask":"rectangle","SingleLineMask":"wipe"}
MASK_INPUT={"trackmatte","ai_mask","complex_mask","custom_mask","effect_chain_mask","TextMask",
            "HumanSegmentationBackChange","HumanSegmentationCaptureBlur","HumanSegmentationHairEffect"}
ALPHA_PLATE={"path_dropshadow","path_fill","path_innershadow","path_stroke","pipBorder"}
TRANSFORM={"transform","motion","transform_immediately"}


def inspect_service(folder,kind,name):
    if (kind,name)==("service-effect","path_shape"):
        from .filmora_shape_library import inspect_shape_library
        return inspect_shape_library(folder)
    try:
        rel,identity=(IDENTITIES | PATH_IDENTITIES | CORNER_IDENTITIES | PATH_STAGE_IDENTITIES | MERGE_UTILITY_IDENTITIES | STEREO_IDENTITIES | AI_IDENTITIES)[(kind,name)]
        rel=Path(rel)
        path=_relative_file(_within(folder,rel.parent.as_posix()),rel.name,{".conf",".json"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        descriptor=raw.decode("utf-8-sig")
        # This exact installed ComplexMask metadata repeats ui_type for the
        # CaptionJson parameter. Neither UI label contributes a render control.
        # Keep the original hash, discard only the witnessed redundant label,
        # and leave every other JSON duplicate subject to the strict parser.
        if (kind,name)==("service-effect","complex_mask") and sha256(raw).hexdigest()==(
                "70c941a3e094a4910ac5049bb2b4d5388361996d75b34225e2b99bd90c9167b5"):
            descriptor=descriptor.replace('"ui_type": "Caption",',"",1)
        doc=parse_json(descriptor)
        if (doc.get("GUID") or doc.get("unique_name"))!=identity:
            return None
        defaults={}
        for p in doc.get("PARAMS",doc.get("params",[])):
            key=p.get("NAME",p.get("name"))
            v=p.get("DEFAULT",p.get("default_value"))
            if type(v) in (int,float) and math.isfinite(v):
                defaults[key]=v
        if (kind,name) in AI_IDENTITIES and (doc.get("type")!="video_effect" or doc.get("display_name")!=name):
            return None
        return {"kind":"installed-service-graph","identity":identity,"descriptor_sha256":sha256(raw).hexdigest(),
                "observed_numeric_defaults":defaults,
                "input_scope":"explicit-pose-pairs-and-plate" if name=="ai_pose_binding" else
                "explicit-alpha-matte-and-visual-branches" if name in ("ai_background_effect","ai_portrait_effect","ai_portrait_transform") else
                "explicit-stereo-eye-plates" if (kind,name) in STEREO_IDENTITIES else "explicit-native-raster-controls" if (kind,name) in MERGE_UTILITY_IDENTITIES else
                "audio-dag" if kind=="default-effect-normal" else "source-matte" if name in MASK_INPUT else
                "alpha-plate" if name in ALPHA_PLATE else "two-source" if kind=="video-merge" else "visual-source",
                "comparison_scope":"ai-workflow-boundary" if name in AI_WORKFLOW else
                "native-explicit-subject-or-pose-component" if (kind,name) in AI_IDENTITIES else
                "native-two-eye-presentation" if (kind,name) in STEREO_IDENTITIES else "mask-component-only" if name=="HumanSegmentationHairEffect" else
                "parameterized-path-alpha-plate" if (kind,name) in PATH_IDENTITIES else
                "projective-corner-pin" if (kind,name) in CORNER_IDENTITIES else
                "path-workflow-stage" if name in PATH_INFRASTRUCTURE else
                "explicit-path-stroke-and-trim" if (kind,name) in PATH_STAGE_IDENTITIES else
                "explicit-channel-or-nearest-grid" if (kind,name) in MERGE_UTILITY_IDENTITIES else "native-comparison"}
    except (KeyError,OSError,ValueError,TypeError,AttributeError):
        return None


def crop_to_fill_controls(x,y,w,h):
    """Map normalized crop geometry onto the existing focal affine."""
    if not (.1<=w<=1 and .1<=h<=1 and x+w<=1+1e-9 and y+h<=1+1e-9 and x>=0 and y>=0):
        raise ValueError("Crop ROI outside supported native bounds")
    tx,ty=(.5-x-w/2)/w,(.5-y-h/2)/h
    if abs(tx)>1 or abs(ty)>1:
        raise ValueError("Crop translation exceeds native transform bounds")
    return {"scale_x":1/w,"scale_y":1/h,"x":tx,"y":ty}


def service_graph(row,*,install_root,source_matte,canvas,rate,channels,bpm,start_beat,duration_beats,duration_seconds,visual_controls=None):
    kind,name=row["kind"],row["name"]
    recipe=row["service_recipe"]
    if inspect_service(_within(install_root,row["location"]),kind,name)!=recipe:
        raise ValueError("Installed service descriptor changed since catalogue audit")
    if (kind,name)==("service-effect","path_shape"):
        from .filmora_shape_library import shape_library_graph
        return shape_library_graph(_within(install_root,row["location"]),recipe,canvas,visual_controls)
    if (kind,name) in AI_IDENTITIES:
        return ai_service_graph(name,recipe["observed_numeric_defaults"],canvas,source_matte,visual_controls)
    if (kind,name) in STEREO_IDENTITIES:
        from ..effect_graph import EffectGraph
        controls={} if visual_controls is None else visual_controls
        if not isinstance(controls,dict) or set(controls)-{"mode","convergence_px"}:
            raise ValueError("Unknown stereo comparison control")
        mode=controls.get("mode")
        if mode not in ("anaglyph","side_by_side"):
            raise ValueError("Explicit native stereo mode required")
        defaults=recipe["observed_numeric_defaults"]
        if defaults["Convergence"]!=0 and "convergence_px" not in controls:
            raise ValueError("Explicit convergence_px required; vendor convergence units unverified")
        graph={"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                        {"id":"stereo","type":"optical","optic":"stereo_"+mode,"inputs":["a","b"],
                         "optic_stereo_shift_px":controls.get("convergence_px",0),
                         "optic_stereo_fit":defaults["AutoScale"],"optic_stereo_swap":defaults["SwapEyes"]}],
               "output":"stereo"}
        EffectGraph(graph)
        return graph
    if (kind,name) in MERGE_UTILITY_IDENTITIES:
        from .filmora_merge_utilities import merge_utility_graph
        return merge_utility_graph(name,canvas,visual_controls)
    if (kind,name) in PATH_STAGE_IDENTITIES:
        if name in PATH_INFRASTRUCTURE:
            raise ValueError("Path workflow stage has no standalone visual comparison")
        from .filmora_path_graphs import stroke_path_graph
        return stroke_path_graph(name,recipe["observed_numeric_defaults"],canvas,visual_controls)
    if (kind,name) in CORNER_IDENTITIES:
        from .filmora_path_graphs import corner_pin_graph
        return corner_pin_graph(recipe["observed_numeric_defaults"],canvas,visual_controls)
    if (kind,name) in PATH_IDENTITIES:
        from .filmora_path_graphs import path_graph
        return path_graph(name,recipe["observed_numeric_defaults"],canvas,visual_controls)
    controls={} if visual_controls is None else visual_controls
    allowed=({"Position_x":(0,1),"Position_y":(0,1),"Scale_x":(1,1000),"Scale_y":(1,1000),
              "Rotation":(-3600,3600),**({"Opacity":(0,100)} if name=="motion" else {})} if name in TRANSFORM else
             {key:(0,1) for key in ("crop_x","crop_y","crop_width","crop_height")} if name=="crop_pan_zoom" else
             {"x":(0,1),"y":(0,1),"width":(0,1),"height":(0,1),"angle":(-360,360),
              "Intensity":(0,100),"Opacity":(0,100)} if name=="Mosaic" else
             {"Size":(0,30),"Blur":(0,30),"Opacity":(0,100),"Start":(0,16777215),"End":(0,16777215)} if name=="pipBorder" else {})
    if not isinstance(controls,dict) or set(controls)-set(allowed):
        raise ValueError("Unknown service comparison control")
    if any(type(v) not in (int,float) or not math.isfinite(v) or not allowed[k][0]<=v<=allowed[k][1]
           for k,v in controls.items()):
        raise ValueError("Service comparison control outside native bounds")
    if kind=="default-effect-normal":
        from .filmora_catalog_audio import audio_comparison_graph
        if name=="dehum":
            from .filmora_catalog import BUILTIN_AUDIO
            from ..audio_effect_graph import AudioEffectGraph,SCHEMA
            spec={"schema":SCHEMA,"nodes":[{"id":"effect","inputs":["input"],**BUILTIN_AUDIO[name][0]}],"output":"effect"}
            AudioEffectGraph(spec,channels,rate=rate)
            return spec
        return audio_comparison_graph(name,rate,channels,bpm=bpm,start_beat=start_beat,
                                      duration_beats=duration_beats,duration_seconds=duration_seconds)
    if not isinstance(canvas,(tuple,list)) or len(canvas)!=2 or any(type(v) is not int or not 16<=v<=7680 for v in canvas):
        raise ValueError("Service comparison needs bounded canvas")
    d={**recipe["observed_numeric_defaults"],**controls}
    nodes=[{"id":"a","type":"source"}]
    def add(node_type,*inputs,**controls):
        uid=f"effect-{len(nodes)}"
        nodes.append({"id":uid,"type":node_type,"inputs":list(inputs),**controls})
        return uid
    def optic(source,mode,**controls):
        return add("optical",source,optic=mode,**{"optic_"+k:v for k,v in controls.items()})
    def colour(v):
        return "#{:06x}".format(int(v))
    def source(uid):
        nodes.append({"id":uid,"type":"source"})
        return uid
    out="a"
    if name in MASK_INPUT:
        if not source_matte:
            raise ValueError("Explicit source matte required for installed mask/segmentation comparison")
        matte=source("source-matte")
        channel="alpha" if name=="trackmatte" else "luminance"
        subject=add("matte",out,matte,matte_channel=channel,
                    invert=bool(d.get("Track_matte_invert",d.get("PathInvMask",d.get("InvMask",0)))),
                    mask_opacity=d.get("PathOpacity",1),feather=d.get("Edge Feather",0))
        if name=="HumanSegmentationBackChange":
            out=add("composite",source("b"),subject,mode="over")
        elif name=="HumanSegmentationCaptureBlur":
            background=optic("a","box_blur",amount=1,size=d["Back Blur"]/30)
            out=add("composite",background,subject,mode="over")
        else:
            out=subject
    elif name in SHAPES:
        out=optic(out,"mask_"+SHAPES[name],amount=1,size=d.get("Scale",.5),softness=d["Feather"],
                  x=d["Position_x"]-.5,y=d["Position_y"]-.5,angle=d["Rotation"],
                  scale_x=d.get("Horizontal",1),scale_y=d.get("Vertical",1))
    elif name in ("horizontal_filp","vertical_filp"):
        out=optic(out,"mirror_x" if name=="horizontal_filp" else "mirror_y")
    elif name in TRANSFORM:
        out=optic(out,"transform",x=d["Position_x"]-.5,y=d["Position_y"]-.5,
                  scale_x=d["Scale_x"]/100,scale_y=d["Scale_y"]/100,angle=d["Rotation"])
        if name=="motion":
            out=add("opacity",out,opacity=d["Opacity"]/100)
    elif name=="crop_pan_zoom":
        # Static normalized crop-to-fill using the existing optical transform.
        # Authored motion scripts remain the existing geometry-animation importer's domain.
        x,y,w,h=(d[key] for key in ("crop_x","crop_y","crop_width","crop_height"))
        out=optic(out,"transform",**crop_to_fill_controls(x,y,w,h))
    elif name=="panoramicrectify":
        out=optic(out,"panorama",amount=1,angle=d["yaw"],pitch=d["pitch"],size=d["fov"]/180)
    elif name=="Cinema_219":
        pad=max(0.,(canvas[1]-canvas[0]*9/21)/2)
        out=optic(out,"film_bars",amount=d["alpha"],size=min(1,pad/(canvas[1]*.4)))
    elif name=="Mosaic":
        patch=optic(out,"mosaic",amount=d["Opacity"]/100,size=d["Intensity"]/100)
        k=min(canvas)
        patch=optic(patch,"mask_rectangle",amount=1,size=1,softness=0,angle=d["angle"],
                    x=d["x"]-.5,y=d["y"]-.5,scale_x=d["width"]*canvas[0]/(1.37*k),
                    scale_y=d["height"]*canvas[1]/(1.37*k))
        out=add("composite",out,patch,mode="over")
    elif name=="pipBorder":
        if d["Start"]!=d["End"]:
            raise ValueError("Nonuniform border needs explicit native gradient mapping")
        out=add("layer_style",out,style_type="outline",style_color=colour(d["Start"]),
                style_width=d["Size"],style_blur=d["Blur"],style_strength=d["Opacity"]/100)
    elif name in ("path_dropshadow","path_innershadow"):
        angle=math.radians(d["angle"])
        out=add("layer_style",out,style_type="drop_shadow" if name=="path_dropshadow" else "inner_shadow",
                style_offset=[math.cos(angle)*d["distance"],math.sin(angle)*d["distance"]],
                style_color=colour(d["color"]),style_blur=d["blur"],style_strength=d["alpha"]/100)
    elif name=="path_fill":
        out=add("layer_style",out,style_type="color_overlay",style_color=colour(d["color"]),
                style_strength=d["alpha"]/100)
    elif name=="path_stroke":
        out=add("layer_style",out,style_type="outline",style_color=colour(d["color"]),style_width=d["lineSize"],
                style_blur=d["blur"],style_strength=d["alpha"]/100,outline_position="center")
    elif name in ("colorBlending","overlay"):
        if d["blendingMode"]!=0:
            raise ValueError("Unmapped installed blend enum")
        out=add("composite",out,source("b"),mode="over")
    else:
        raise ValueError("Unknown installed service comparison")
    return {"nodes":nodes,"output":out}

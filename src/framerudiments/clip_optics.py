"""Ordered post-placement static optical effects shared by native clips."""
from copy import deepcopy
from PIL import Image
from .keyframes import CLIP_CLOCKS, ExactEnvelope, clip_animation_time, clip_animation_side

from . import optics
from .cube_lut import load_lut
from .transforms import MAX_TRANSFORM_PIXELS

# Only intrinsically time-independent operators may be animated through exact sampled controls.
STATIC_MODES = {"hue","hue_shift","rgb_split","channel_offset","highlight","halation","tinted_halation","zoom_blur",
                "spin_blur","directional","drawing_blur","mini_zoom","color_correction",
                "tone_curves","hue_curves","color_wheels","zone_grade","sharpen"}


class ClipOpticalStack:
    """Compile exact clip/source/timeline/beat curves once, sample before cache lookup."""

    def __init__(self,config,canvas,project=None):
        if not isinstance(config,list) or len(config)>16:
            raise ValueError("Clip optics require at most 16 ordered effects")
        if config and canvas[0]*canvas[1]>MAX_TRANSFORM_PIXELS:
            raise ValueError("Clip optics exceed bounded canvas size")
        self.config=deepcopy(config)
        self.stages=[]
        for stage in self.config:
            if isinstance(stage,dict) and stage.get("optic")=="pinned_lut":
                if set(stage)!={"optic","asset","encoding","optic_mix"} or not isinstance(stage["encoding"],str) or type(stage["optic_mix"]) not in (int,float) or not 0<=stage["optic_mix"]<=1:
                    raise ValueError("Local LUT stage requires asset, explicit encoding and bounded mix")
                if project is not None:
                    ref=project.ref(stage["asset"])
                    stage["asset"]={"path":ref["path"],"sha256":ref["sha256"]}
                load_lut(stage["asset"],stage["encoding"])
                self.stages.append((stage,None,{}))
                continue
            if (not isinstance(stage,dict) or stage.get("optic") not in STATIC_MODES
                    or set(stage)-optics.FIELDS-{"animation"} or stage.get("optic_keys") or stage.get("optic_easing")):
                raise ValueError("Clip optics require a static supported optical mode and explicit animation clock")
            base={k:v for k,v in stage.items() if k!="animation"}
            optics.validate(base,1)
            animation=stage.get("animation")
            clock=None
            curves={}
            if animation is not None:
                if (not isinstance(animation,dict) or set(animation)!={"clock","channels"}
                        or animation["clock"] not in CLIP_CLOCKS or not isinstance(animation["channels"],dict)
                        or not animation["channels"] or set(animation["channels"])-(optics.targets(base["optic"])-{"opacity"})):
                    raise ValueError("Unknown clip optical animation channels or clock")
                clock=animation["clock"]
                for name,spec in animation["channels"].items():
                    low,high=optics.BOUNDS[name[6:]]
                    curves[name]=ExactEnvelope.from_spec(spec,minimum=low,maximum=high)
            self.stages.append((base,clock,curves))

    def sample(self,clip_clock,source_time,ctx):
        result,times=[],[]
        for base,clock,curves in self.stages:
            time=clip_animation_time(clock,clip_clock,source_time,ctx) if clock else None
            side=clip_animation_side(clock,clip_clock,ctx) if clock else "right"
            result.append({**base,**{k:float(curve.sample(time,side=side)) for k,curve in curves.items()}})
            times.append(str(time) if time is not None else None)
        return result,times


def validate_clip_optics(config,canvas):
    return ClipOpticalStack(config,canvas).config


def clip_optical_graph(stages):
    """Build ordinary graph edges from sampled clip optics, preserving order."""
    from .effect_graph import EffectGraph
    nodes = [{"id": "source", "type": "source"}]
    for i, stage in enumerate(stages):
        config = ({"type": "pinned_lut", "lut_asset": stage["asset"],
                   "lut_encoding": stage["encoding"], "mix": stage["optic_mix"]}
                  if stage["optic"] == "pinned_lut" else {"type": "optical", **stage})
        nodes.append({"id": f"effect-{i}", "inputs": [nodes[-1]["id"]], **config})
    return EffectGraph({"nodes": nodes, "output": nodes[-1]["id"]})


def apply_clip_optics(sampled, canvas, stages):
    """Own the sampled tile; filter the full isolated canvas before blending."""
    if sampled is None or not stages:
        return sampled
    tile, origin=sampled
    if tile.size==canvas and origin==(0,0):
        current=tile
    else:
        current=Image.new("RGBA",canvas)
        with tile:
            current.alpha_composite(tile,origin)
    with current:
        return clip_optical_graph(stages).render({"source": current}, release_linear=True), (0,0)

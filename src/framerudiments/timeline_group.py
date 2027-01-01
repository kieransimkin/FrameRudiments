"""Isolated visual sequence clips with exact local source clocks.

Audio has a separate native mix contract; this group never infers audio,
speed or editor-specific graph flattening. Each occurrence owns its children.
"""
from copy import copy
from dataclasses import replace
from fractions import Fraction
from math import ceil, floor

from PIL import Image

from .io import fields, integer
from .keyframes import clip_animation_side
from .video_clip import ClipClock, VideoPlacement, VideoGeometryAnimation, clip_source_time, VideoClipLayer
from .video_clip import validate_source_key, prepare_source_color, source_effect_order
from .color_correction import ColorCorrectionAnimation, validate_color_correction
from .tone_curves import ToneCurves
from .hue_curves import HueCurves
from .sharpen import validate_sharpen
from .color_wheels import validate_color_wheels
from .zone_grade import validate_zone_grade
from .image_clip import StillImageClipLayer
from .timed_subtitles import TimedSubtitleLayer
from .adjustment_clip import AdjustmentClipLayer
from .clip_optics import ClipOpticalStack, apply_clip_optics
from .clip_canvas_fill import ClipCanvasFill
from .effects import transformed_bounds
from .transforms import MAX_TRANSFORM_PIXELS
from .effect_graph_blend import BLEND_MODES,composite_blend
from .source_dissolves import SourceDissolves

MAX_DEPTH=4
MAX_CHILDREN=64
MAX_GROUP_PIXELS=33_554_432


class TimelineGroupLayer:
    def __init__(self,project,cfg,*,depth=1,budget=None):
        fields(cfg,{"id","type","ticks_per_second","timeline_start","timeline_end","source_in","source_out",
                    "source_duration_ticks","source_size","layers","geometry","clip_optics","blend_mode",
                    "chroma_key","color_correction","color_animation","tone_curves","hue_curves",
                    "source_sharpen","color_wheels","zone_grade","canvas_fill","retime","source_dissolves","source_effect_order","source_matte","source_style"},
               "timeline group")
        if depth>MAX_DEPTH:
            raise ValueError("Timeline group nesting exceeds bound")
        self.project,self.cfg,self.id,self.motion=project,cfg,cfg["id"],None
        self.blend_mode=cfg.get("blend_mode","normal")
        if not isinstance(self.blend_mode,str) or self.blend_mode not in BLEND_MODES:
            raise ValueError("Unknown native timeline group blend mode")
        self.clock=ClipClock.from_spec(cfg)
        first,stop=self.clock.frame_interval(project.fps,output_limit=project.frame_count
            if getattr(project,"explicit_output_grid",False) else None,
            output_limit_slack=getattr(project,"_time_sampling_factor",1))
        if (first>=stop and not getattr(project,"fractional_timeline_sampling",False)) or stop>project.frame_count:
            raise ValueError("Timeline group must cover output frames within its parent")
        duration=Fraction(integer(cfg["source_duration_ticks"],"sequence duration ticks",minimum=1,
            maximum=86400*self.clock.ticks_per_second),self.clock.ticks_per_second)
        if self.clock.source_end>duration:
            raise ValueError("Timeline group source trim exceeds declared sequence duration")
        size=cfg["source_size"]
        if not isinstance(size,list) or len(size)!=2:
            raise ValueError("Timeline group requires source canvas dimensions")
        self.size=tuple(integer(v,"sequence dimension",minimum=16,maximum=7680) for v in size)
        if any(v%2 for v in self.size) or self.size[0]*self.size[1]>MAX_TRANSFORM_PIXELS:
            raise ValueError("Invalid or oversized sequence canvas")
        children=cfg["layers"]
        if not isinstance(children,list) or not 1<=len(children)<=MAX_CHILDREN:
            raise ValueError("Timeline group requires bounded ordered child layers")
        budget=budget if budget is not None else {"children":0,"pixels":0}
        budget["children"]+=len(children)
        budget["pixels"]+=self.size[0]*self.size[1]
        if budget["children"]>MAX_CHILDREN or budget["pixels"]>MAX_GROUP_PIXELS:
            raise ValueError("Nested sequence exceeds aggregate render budget")
        canvas=(project.width,project.height)
        self.fill=ClipCanvasFill(cfg.get("canvas_fill"),self.size,canvas)
        self.placement=VideoPlacement.from_spec(cfg.get("geometry",{}),self.size,canvas)
        animation=cfg.get("geometry",{}).get("animation")
        self.animation=VideoGeometryAnimation.from_spec(animation) if animation is not None else None
        self.source_effect_order=source_effect_order(cfg)
        from .source_matte import source_matte
        from .effect_graph_layer_styles import STYLE_FIELDS,validate_style,validate_style_inputs
        self.source_matte=source_matte(project,cfg["source_matte"],self.size) if "source_matte" in cfg else None
        self.source_style=cfg.get("source_style")
        if self.source_style is not None:
            if not isinstance(self.source_style,dict) or set(self.source_style)-STYLE_FIELDS:
                raise ValueError("Invalid timeline group source style fields")
            validate_style(self.source_style)
            validate_style_inputs(self.source_style,1)
        self.source_key=validate_source_key(cfg["chroma_key"],self.size) if "chroma_key" in cfg else None
        self.source_color=validate_color_correction(cfg["color_correction"]) if "color_correction" in cfg else None
        self.color_animation=ColorCorrectionAnimation.from_spec(cfg["color_animation"]) if "color_animation" in cfg else None
        self.source_curves=ToneCurves(cfg["tone_curves"]) if "tone_curves" in cfg else None
        self.source_hue_curves=HueCurves(cfg["hue_curves"]) if "hue_curves" in cfg else None
        self.source_sharpen=validate_sharpen(cfg["source_sharpen"]) if "source_sharpen" in cfg else None
        self.source_wheels=validate_color_wheels(cfg["color_wheels"]) if "color_wheels" in cfg else None
        self.source_zone_grade=validate_zone_grade(cfg["zone_grade"]) if "zone_grade" in cfg else None
        self.source_grade_evidence={
            "source_effect_order":list(self.source_effect_order),"source_chroma_key":self.source_key,"source_color_correction":self.source_color,
            "source_matte":self.source_matte.config if self.source_matte else None,"source_style":self.source_style,
            "source_color_animation":self.color_animation.document() if self.color_animation else None,
            "source_tone_curves":self.source_curves.config if self.source_curves else None,
            "source_hue_curves":self.source_hue_curves.config if self.source_hue_curves else None,
            "source_sharpen":self.source_sharpen,"source_color_wheels":self.source_wheels,
            "source_zone_grade":self.source_zone_grade}
        self.optical_stack=ClipOpticalStack(cfg.get("clip_optics",[]),canvas,project)
        local=copy(project)
        local.width,local.height=self.size
        local.duration=duration
        local.frame_count=ceil(duration*project.fps)
        local.explicit_output_grid=False
        local.fractional_timeline_sampling=True
        local._compound_source_rate=getattr(project,"_compound_source_rate",Fraction(1))*self.clock.rate
        self.children=[]
        seen=set()
        try:
            for child in children:
                if not isinstance(child,dict) or not isinstance(child.get("id"),str) or child["id"] in seen:
                    raise ValueError("Timeline group has duplicate/invalid child layer identity")
                seen.add(child["id"])
                typ=child.get("type")
                if typ not in ("image-clip","video-clip","timeline-group","timed-subtitles","adjustment-clip"):
                    raise ValueError("Timeline group requires native timed child clips")
                clock=ClipClock.from_spec(child)
                if clock.end>duration:
                    raise ValueError("Child clip exceeds declared sequence duration")
                if typ=="timeline-group":
                    layer=TimelineGroupLayer(local,child,depth=depth+1,budget=budget)
                elif typ=="adjustment-clip":
                    layer=AdjustmentClipLayer(local,child)
                elif typ=="timed-subtitles":
                    from .compositor import TextBlock
                    layer=TimedSubtitleLayer(local,child,TextBlock)
                else:
                    layer=(VideoClipLayer if typ=="video-clip" else StillImageClipLayer)(local,child)
                self.children.append(layer)
            self.dissolves=SourceDissolves(cfg["source_dissolves"],self.children,self.clock.ticks_per_second,project=local) if "source_dissolves" in cfg else None
        except BaseException:
            self.close()
            raise
        self.frame_report=None
        self.bounds=None
        self.evidence={"clock":{k:cfg[k] for k in ("ticks_per_second","timeline_start","timeline_end","source_in","source_out")},
            "source_size":list(self.size),"source_duration_seconds":str(duration),
            "output_frame_interval":[first,stop],"retime":cfg.get("retime"),"source_rate":str(self.clock.rate),"blend_mode":self.blend_mode,
            "geometry":self.placement.document(),"canvas_fill":self.fill.config,"clip_optics":self.optical_stack.config,**self.source_grade_evidence,
            "children":{x.id:x.evidence for x in self.children},
            **({"source_dissolves":cfg["source_dissolves"]} if self.dissolves else {})}

    def before_draw(self,frame):
        self.before_draw_time(self.clock.source_time(frame,self.project.fps),side=self.clock.source_side())

    def before_draw_time(self,time,*,side="right"):
        if time is None:
            for layer in self.children:
                layer.before_draw_time(None)
            self.frame_report=None
            self.bounds=None
            if self.source_matte:
                self.source_matte.close()
        else:
            if self.source_matte:
                self.source_matte.check()
            active=self.dissolves.active(time,side) if self.dissolves else None
            for layer in self.children:
                sample,sample_side=SourceDissolves.child_time(layer,time,side,active)
                child_time=layer.clock.source_time_at(sample,side=sample_side)
                if isinstance(layer,TimelineGroupLayer):
                    layer.before_draw_time(child_time,side=layer.clock.source_side(sample_side))
                else:
                    layer.before_draw_time(child_time)

    def draw(self,image,ctx):
        time=clip_source_time(self.clock,ctx,self.project.fps)
        side=self.clock.source_side(getattr(ctx,"timeline_side","right"))
        self.before_draw_time(time,side=side)
        if time is None:
            return None
        # Child sampled clocks use exact seconds, never rounded frame index;
        # beat remains the parent's programme beat for explicit beat envelopes.
        local_ctx=replace(ctx,frame=floor(time*self.project.fps),timeline_time=time,timeline_side=side)
        active=self.dissolves.active(time,side) if self.dissolves else None
        transition_report=None
        with Image.new("RGBA",self.size) as canvas:
            for layer in self.children:
                if active is not None and active[2] is not None and layer is active[3]:
                    continue
                if active is not None and layer is (active[2] or active[3]):
                    begin,end,first,second,style,mask=active
                    progress=(time-begin)/(end-begin)
                    a,aside=SourceDissolves.child_time(first,time,side,active) if first is not None else (None,None)
                    b,bside=SourceDissolves.child_time(second,time,side,active) if second is not None else (None,None)
                    with Image.new("RGBA",self.size) as left,Image.new("RGBA",self.size) as right:
                        if first is not None:
                            first.draw(left,replace(local_ctx,timeline_time=a,timeline_side=aside))
                        if second is not None:
                            second.draw(right,replace(local_ctx,timeline_time=b,timeline_side=bside))
                        with self.dissolves.blend(left,right,progress,style,mask) as mixed:
                            canvas.alpha_composite(mixed)
                    transition_report={"from":first.id if first is not None else None,"to":second.id if second is not None else None,
                        "progress":str(progress),"style":style,"from_time":str(a) if a is not None else None,
                        "from_side":aside,"to_time":str(b) if b is not None else None,"to_side":bside,
                        **({"mask_sha256":mask[0]["sha256"],"mask_channel":mask[1]} if mask else {})}
                elif layer.blend_mode=="normal":
                    layer.draw(canvas,local_ctx)
                else:
                    with Image.new("RGBA",self.size) as scratch:
                        layer.draw(scratch,local_ctx)
                        with composite_blend(canvas,scratch,layer.blend_mode) as mixed:
                            canvas.paste(mixed)
            placement=self.placement
            if self.animation:
                placement=self.animation.sample(placement,self.animation.sample_time(self.clock,time,ctx),
                    side=clip_animation_side(self.animation.clock,self.clock,ctx))
            color,color_time=self.source_color,None
            if self.color_animation:
                color_time=self.color_animation.sample_time(self.clock,time,ctx)
                color=self.color_animation.sample(color,color_time,side=clip_animation_side(self.color_animation.clock,self.clock,ctx))
            if any(v is not None for v in (self.source_key,color,self.source_curves,self.source_hue_curves,
                                           self.source_sharpen,self.source_wheels,self.source_zone_grade,self.source_matte,self.source_style)):
                with prepare_source_color(canvas,self.source_key,color,self.source_curves,self.source_hue_curves,
                                          self.source_sharpen,self.source_wheels,self.source_zone_grade,order=self.source_effect_order,
                                          matte=self.source_matte,style=self.source_style,matte_frame=floor(time*self.project.fps),matte_seconds=time) as graded:
                    sample=self.fill.sample(placement,graded)
            else:
                sample=self.fill.sample(placement,canvas)
        stages,times=self.optical_stack.sample(self.clock,time,ctx)
        sample=apply_clip_optics(sample,(self.project.width,self.project.height),stages)
        self.bounds=None
        if sample is not None:
            tile,origin=sample
            with tile:
                image.alpha_composite(tile,origin)
                self.bounds=transformed_bounds(tile,*origin)
        self.frame_report={"source_time":str(time),"source_side":side,"source_frame_position":str(time*self.project.fps),
            "visible_bounds":self.bounds,"geometry":placement.document(),"canvas_fill":self.fill.config,"sampled_clip_optics":stages,
            **self.source_grade_evidence,"source_color_correction":color,
            **({"source_matte_tracking":self.source_matte.report()} if getattr(self.source_matte,"dynamic",False) else {}),
            "color_animation_time":str(color_time) if color_time is not None else None,
            "clip_optics_times":times,**({"source_dissolve":transition_report} if transition_report is not None else {}),"children":{x.id:x.frame_report for x in self.children if x.frame_report is not None}}
        return self.bounds

    def close(self):
        error=None
        if self.source_matte:
            try:
                self.source_matte.close()
            except Exception as exc:
                error=exc
        for layer in self.children:
            try:
                layer.close()
            except Exception as exc:
                if error is None:
                    error=exc
        if error is not None:
            raise error

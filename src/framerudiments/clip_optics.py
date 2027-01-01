"""Ordered post-placement static optical effects shared by native clips."""
from copy import deepcopy
from fractions import Fraction
from math import isfinite, tau
from pathlib import Path
from PIL import Image
from .keyframes import CLIP_CLOCKS, ExactEnvelope, CubicBezierEnvelope, clip_animation_time, clip_animation_side

from . import optics
from .cube_lut import load_lut
from .transforms import MAX_TRANSFORM_PIXELS

# Time-independent modes use sampled controls; temporal modes require an explicit sampled phase clock.
STATIC_MODES = {"hue","hue_shift","rgb_split","channel_offset","highlight","halation","tinted_halation","zoom_blur",
                "spin_blur","radial_spin_blur","directional","drawing_blur","mini_zoom","color_correction",
                "tone_curves","hue_curves","color_wheels","zone_grade","sharpen","transform","channel_blur","pulse_blur","shine_flare","mirror_repeat_2x2",
                "expose","blue_tint","chromatic_zoom","gradient","tile","auto_levels","rainbow","prism","perspective_clone","outline"}
# These existing native optics interpret optic_phase as elapsed time. Preserve
# the declared clip/timeline clock exactly rather than invent a periodic wrap.
ELAPSED_PHASE_MODES={"sound_wave","afterglow","colour_bands","audio_bars","plexus"}
PHASE_RATE_MODES={"signal":tau/8,"sway":tau/3}
TEMPORAL_MODES={"light_beam","pulse_zoom","phase_shake","waves"}|ELAPSED_PHASE_MODES|PHASE_RATE_MODES.keys()


class ClipOpticalStack:
    """Compile exact clip/source/timeline/beat curves once, sample before cache lookup."""

    def __init__(self,config,canvas,project=None):
        if not isinstance(config,list) or len(config)>16:
            raise ValueError("Clip optics require at most 16 ordered effects")
        if config and canvas[0]*canvas[1]>MAX_TRANSFORM_PIXELS:
            raise ValueError("Clip optics exceed bounded canvas size")
        self.config=deepcopy(config)
        self.stages=[]
        expanded=[]
        for stage in self.config:
            if isinstance(stage,dict) and stage.get("optic")=="sequence":
                if (set(stage)!={"optic","stages"} or not isinstance(stage["stages"],list) or not stage["stages"]
                        or any(not isinstance(s,dict) or s.get("optic")=="sequence" for s in stage["stages"])):
                    raise ValueError("Clip optical sequence requires bounded non-nested stages")
                expanded.extend(stage["stages"])
            else:
                expanded.append(stage)
        if len(expanded)>32:
            raise ValueError("Clip optics expanded sequence exceeds 32 stages")
        for stage in expanded:
            if isinstance(stage,dict) and stage.get("optic")=="alpha_contour":
                from .clip_contour import validate_contour
                validate_contour(stage)
                self.stages.append((stage,None,{},None,None))
                continue
            if isinstance(stage,dict) and stage.get("optic")=="layer_style":
                from .effect_graph_layer_styles import STYLE_FIELDS, validate_style, validate_style_inputs
                if set(stage)!={"optic","style"} or not isinstance(stage["style"],dict) or set(stage["style"])-STYLE_FIELDS:
                    raise ValueError("Clip layer style requires explicit style controls")
                validate_style(stage["style"])
                validate_style_inputs(stage["style"],1)
                self.stages.append((stage,None,{},None,None))
                continue
            if isinstance(stage,dict) and stage.get("optic")=="pinned_video_overlay":
                from .pinned_overlay import validated_pair,validated_single
                layout=stage.get("layout","paired")
                required={"optic","asset","optic_mix","clock"}|({"alpha_asset"} if layout=="paired" else {"layout","blend"})
                if (set(stage)!=required or stage["clock"]!=("clip_fraction" if layout=="paired" else "clip_loop")
                        or type(stage["optic_mix"]) not in (int,float) or not 0<=stage["optic_mix"]<=1
                        or stage.get("blend","normal") not in ("normal","screen","multiply")):
                    raise ValueError("Pinned video overlay requires explicit asset layout and clip clock")
                for k in ("asset","alpha_asset"):
                    if project is not None and k in stage:
                        ref=project.ref(stage[k])
                        stage[k]={name:ref[name] for name in ("path","sha256")}
                if layout=="paired":
                    refs,_=validated_pair(stage["asset"],stage["alpha_asset"])
                    stage["asset"],stage["alpha_asset"]=refs
                else:
                    stage["asset"],_=validated_single(stage["asset"],layout)
                self.stages.append((stage,None,{},None,None))
                continue
            if isinstance(stage,dict) and stage.get("optic")=="pinned_lut_sequence":
                from .lut_sequence import prepare_lut_sequence
                self.stages.append((prepare_lut_sequence(stage,project),None,{},None,None))
                continue
            if isinstance(stage,dict) and stage.get("optic")=="pinned_image_overlay":
                from .pinned_overlay import validate_overlay_node
                if set(stage)!={"optic","asset","optic_mix","blend"}:
                    raise ValueError("Pinned image stage requires asset, mix and blend")
                ref=project.ref(stage["asset"]) if project is not None else stage["asset"]
                node=validate_overlay_node({"overlay_asset":{k:ref[k] for k in ("path","sha256")},
                    "overlay_layout":"rgba_image","overlay_frame":0,"overlay_blend":stage["blend"],"mix":stage["optic_mix"]})
                self.stages.append(({**stage,"asset":node["overlay_asset"]},None,{},None,None))
                continue
            if isinstance(stage,dict) and stage.get("optic")=="pinned_lut":
                if set(stage)!={"optic","asset","encoding","optic_mix"} or not isinstance(stage["encoding"],str) or type(stage["optic_mix"]) not in (int,float) or not 0<=stage["optic_mix"]<=1:
                    raise ValueError("Local LUT stage requires asset, explicit encoding and bounded mix")
                if project is not None:
                    ref=project.ref(stage["asset"])
                    stage["asset"]={"path":ref["path"],"sha256":ref["sha256"]}
                load_lut(stage["asset"],stage["encoding"])
                self.stages.append((stage,None,{},None,None))
                continue
            if (not isinstance(stage,dict) or stage.get("optic") not in STATIC_MODES|TEMPORAL_MODES
                    or set(stage)-optics.FIELDS-{"animation","audio_drive","phase_clock","phase_rate"} or stage.get("optic_keys") or stage.get("optic_easing")):
                raise ValueError("Clip optics require a static supported optical mode and explicit animation clock")
            phase_clock=stage.get("phase_clock")
            if stage["optic"] in TEMPORAL_MODES:
                if phase_clock not in ("source","clip","timeline") or "optic_phase" in stage:
                    raise ValueError("Clip temporal optic requires an explicit phase clock")
            elif "phase_clock" in stage:
                raise ValueError("Phase clock is unsupported for this optical mode")
            if "phase_rate" in stage:
                if (stage["optic"] not in PHASE_RATE_MODES or type(stage["phase_rate"]) not in (int,float)
                        or not isfinite(stage["phase_rate"]) or not 0<=stage["phase_rate"]<=100):
                    raise ValueError("Invalid explicit phase rate for optical mode")
            base={k:v for k,v in stage.items() if k not in ("animation","audio_drive","phase_clock","phase_rate")}
            optics.validate(base,1)
            if stage["optic"] in PHASE_RATE_MODES:
                base["phase_rate"]=stage.get("phase_rate",1)
            animation=stage.get("animation")
            clock=None
            curves={}
            if animation is not None:
                if (not isinstance(animation,dict) or set(animation)!={"clock","channels"}
                        or animation["clock"] not in (*CLIP_CLOCKS,"clip_fraction") or not isinstance(animation["channels"],dict)
                        or not animation["channels"] or set(animation["channels"])-(optics.targets(base["optic"])-{"opacity"})):
                    raise ValueError("Unknown clip optical animation channels or clock")
                clock=animation["clock"]
                for name,spec in animation["channels"].items():
                    low,high=optics.BOUNDS[name[6:]]
                    envelope=CubicBezierEnvelope if isinstance(spec,dict) and "segments" in spec else ExactEnvelope
                    curves[name]=envelope.from_spec(spec,minimum=low,maximum=high)
                    if clock=="clip_fraction" and curves[name].times[-1]>1:
                        raise ValueError("Clip fraction animation keys must be in [0,1]")
            audio=stage.get("audio_drive")
            driver=None
            if audio is not None:
                if (not isinstance(audio,dict) or audio.get("clock") not in ("programme","motion") or not isinstance(audio.get("motion"),dict)
                        or not isinstance(audio.get("channels"),dict) or not audio["channels"]
                        or set(audio["channels"])-(optics.targets(base["optic"])-{"opacity"})
                        or set(audio["channels"]) & set(curves)):
                    raise ValueError("Invalid clip optical audio binding or conflicting animation")
                kind=audio["motion"].get("kind")
                if kind=="audio-graph":
                    if audio["clock"]!="programme":
                        raise ValueError("Audio graph input requires programme clock")
                    from .audio_graph_visual import AudioGraphMotion,motion_key
                    if set(audio)-{"input_range","input_power"}!={"clock","motion","axis","channels"} or audio["axis"] not in AudioGraphMotion.value_dimensions:
                        raise ValueError("Invalid clip optical audio-graph axis or fields")
                    motion_key(audio["motion"])
                    motion=AudioGraphMotion(audio["motion"],project) if project is not None else None
                elif kind=="analysis" and audio["clock"]=="programme":
                    from .music_motion import AnalysisMotion
                    from .io import file_ref
                    if set(audio)-{"input_range","input_power"}!={"clock","source","motion","channels"}:
                        raise ValueError("Invalid clip optical recording binding fields")
                    source=(project.ref(audio["source"]) if project is not None else file_ref(audio["source"],Path.cwd()))
                    if audio["motion"].get("source_sha256")!=source["sha256"]:
                        raise ValueError("Clip optical audio recording requires matching soundtrack source pin")
                    motion=AnalysisMotion(audio["motion"], project.base if project is not None else Path.cwd())
                    if project is not None:
                        project.ref(audio["motion"]["file"])
                elif audio["clock"]=="motion" and kind in ("named","table","recording","match","composite","beat-envelope",
                                                           "analysis","peak-envelope","motion-peaks"):
                    from .motion import Motion
                    axis=audio.get("axis",0)
                    if (set(audio)-{"input_range","input_power","axis"}!={"clock","motion","channels"}
                            or not isinstance(axis,(str,int)) or isinstance(axis,bool) or isinstance(axis,int) and axis<0):
                        raise ValueError("Invalid clip optical native motion axis or fields")
                    motion=Motion(audio["motion"],project.base,project.clock) if project is not None else None
                    if motion is not None:
                        dims=motion.value_dimensions
                        if not (axis in dims if isinstance(axis,str) else axis<len(dims)):
                            raise ValueError("Unknown clip optical motion axis")
                        for ref in motion.files:
                            project.ref(ref)
                else:
                    raise ValueError("Unknown clip optical audio binding motion")
                for name,endpoints in audio["channels"].items():
                    if not isinstance(endpoints,list) or len(endpoints)!=2:
                        raise ValueError("Audio binding needs two optical endpoints")
                    for endpoint in endpoints:
                        if type(endpoint) not in (float,int) or not isfinite(endpoint):
                            raise ValueError("Invalid audio binding endpoint")
                        optics.checked(name,endpoint)
                interval=audio.get("input_range",[0,1])
                if (not isinstance(interval,list) or len(interval)!=2 or any(type(v) not in (int,float) or not isfinite(v) for v in interval)
                        or not 0<=interval[0]<interval[1]<=1):
                    raise ValueError("Invalid clip optical audio input threshold range")
                power=audio.get("input_power",1)
                if type(power) not in (int,float) or not isfinite(power) or not .1<=power<=4:
                    raise ValueError("Invalid audio response power")
                driver=(motion,audio["channels"],audio.get("axis",0) if audio["clock"]=="motion" else audio.get("axis"),interval,power,audio["clock"])
            if phase_clock and ("optic_phase" in curves or driver and "optic_phase" in driver[1]):
                raise ValueError("Phase clock conflicts with an explicit phase driver")
            if base["optic"]=="pulse_zoom" and ("optic_frequency" in curves or driver and "optic_frequency" in driver[1]):
                raise ValueError("Pulse zoom frequency must be constant for a source-phase comparison")
            if base["optic"]=="phase_shake" and (("optic_frequency" in curves and clock!=phase_clock)
                    or isinstance(curves.get("optic_frequency"),CubicBezierEnvelope)
                    or driver and "optic_frequency" in driver[1]):
                raise ValueError("Shake frequency curve must use its phase clock")
            self.stages.append((base,clock,curves,driver,phase_clock))

    def sample(self,clip_clock,source_time,ctx):
        result,times=[],[]
        for base,clock,curves,driver,phase_clock in self.stages:
            if base["optic"]=="alpha_contour":
                from .clip_contour import sample_contour
                time=clip_animation_time(base["clock"],clip_clock,source_time,ctx) if "clock" in base else Fraction(0)
                result.append(sample_contour(base,time))
                times.append(str(time) if "clock" in base else None)
                continue
            if base["optic"]=="pinned_lut_sequence":
                from .lut_sequence import sample_lut_sequence
                phase=clip_clock.clip_time_at_source(source_time)
                result.append(sample_lut_sequence(base,phase))
                times.append(str(phase))
                continue
            if base["optic"]=="pinned_video_overlay":
                from .pinned_overlay import select_overlay_frame,select_loop_frame
                phase=clip_clock.clip_time_at_source(source_time)
                sampled={k:v for k,v in base.items() if k!="clock"}
                if base.get("layout","paired")=="paired":
                    phase/=clip_clock.end-clip_clock.begin
                    sampled["frame"]=select_overlay_frame(base["asset"],base["alpha_asset"],phase)
                else:
                    sampled["frame"]=select_loop_frame(base["asset"],base["layout"],phase)
                result.append(sampled)
                times.append(str(phase))
                continue
            if clock=="clip_fraction":
                # The exact output duration, not source duration, also supports
                # affine-retimed clips and seeks in either timeline direction.
                time=clip_clock.clip_time_at_source(source_time)/(clip_clock.end-clip_clock.begin)
                side=clip_animation_side("clip",clip_clock,ctx)
            else:
                time=clip_animation_time(clock,clip_clock,source_time,ctx) if clock else None
                side=clip_animation_side(clock,clip_clock,ctx) if clock else "right"
            sampled={**{k:v for k,v in base.items() if k!="phase_rate"},**{k:float(curve.sample(time,side=side)) for k,curve in curves.items()}}
            if driver is not None:
                motion,channels,axis,interval,power,driver_clock=driver
                if motion is None:
                    raise ValueError("Clip optical motion/audio driver must bind to the prepared project")
                if driver_clock=="motion":
                    index=motion.value_dimensions.index(axis) if isinstance(axis,str) else axis
                    value=(motion.values(ctx.source_seconds,continuous_beat=ctx.beat)[index]+1)/2
                elif axis is not None:
                    value=(motion.values_at_context(ctx)[motion.value_dimensions.index(axis)]+1)/2
                else:
                    value=0 if all(motion.silent) else (motion.values(ctx.output_seconds)[0]+1)/2
                value=min(1,max(0,(value-interval[0])/(interval[1]-interval[0])))**power
                sampled.update({k:lo+(hi-lo)*value for k,(lo,hi) in channels.items()})
            if phase_clock:
                phase_time=clip_animation_time(phase_clock,clip_clock,source_time,ctx)
                # The native light-beam cosine repeats every tau/4 seconds.
                # Reduce phase to keep even hour-offset clips within bounds.
                if base["optic"]=="phase_shake":
                    # Integrate frequency rather than multiplying by the
                    # current value, preventing phase jumps on animated rate.
                    frequency=curves.get("optic_frequency")
                    cycles=(frequency.integral_from_zero(phase_time) if frequency else
                            phase_time*Fraction(str(optics.base(sampled,"optic_frequency"))))
                    sampled["optic_phase"]=float(cycles%1)
                elif base["optic"]=="pulse_zoom":
                    sampled["optic_phase"]=(float(phase_time)*optics.base(sampled,"optic_frequency"))%1
                elif base["optic"] in PHASE_RATE_MODES:
                    sampled["optic_phase"]=float(phase_time*Fraction(str(base["phase_rate"])))%PHASE_RATE_MODES[base["optic"]]
                elif base["optic"] in ELAPSED_PHASE_MODES:
                    phase=float(phase_time)
                    optics.checked("optic_phase",phase)
                    sampled["optic_phase"]=phase
                else:
                    sampled["optic_phase"]=float(phase_time)%(tau/(8 if base["optic"]=="waves" else 4))
                if time is None:
                    time=phase_time
            result.append(sampled)
            times.append(str(time) if time is not None else (str(ctx.output_seconds) if driver is not None else None))
        return result,times


def validate_clip_optics(config,canvas):
    return ClipOpticalStack(config,canvas).config


def clip_optical_graph(stages):
    """Build ordinary graph edges from sampled clip optics, preserving order."""
    from .effect_graph import EffectGraph
    nodes = [{"id": "source", "type": "source"}]
    for i, stage in enumerate(stages):
        if stage["optic"]=="alpha_contour":
            from .clip_contour import append_contour,validate_contour
            validate_contour(stage)
            append_contour(nodes,stage,f"effect-{i}",nodes[-1]["id"])
            continue
        config = ({"type":"pinned_overlay","overlay_asset":stage["asset"],
                   **({"overlay_alpha_asset":stage["alpha_asset"]} if "alpha_asset" in stage else
                      {"overlay_layout":stage["layout"],"overlay_blend":stage["blend"]}),
                   "overlay_frame":stage["frame"],"mix":stage["optic_mix"]} if stage["optic"]=="pinned_video_overlay" else
                  {"type":"pinned_overlay","overlay_asset":stage["asset"],"overlay_layout":"rgba_image",
                   "overlay_frame":0,"overlay_blend":stage["blend"],"mix":stage["optic_mix"]}
                  if stage["optic"]=="pinned_image_overlay" else
                  {"type": "pinned_lut", "lut_asset": stage["asset"],
                   "lut_encoding": stage["encoding"], "mix": stage["optic_mix"]}
                  if stage["optic"] == "pinned_lut" else
                  {"type": "layer_style", **stage["style"]} if stage["optic"] == "layer_style" else
                  {"type": "optical", **stage})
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

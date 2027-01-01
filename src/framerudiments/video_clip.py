"""Exact-clock local video clips with explicit native geometry.

The layer never infers source fitting, color grading, alpha, display rotation,
speed curves or audio. Explicit authored native geometry is optional. It uses the native VideoInput decoded
PTS index and one owned RGB frame rather than preparing PNG frame directories.
"""
from contextlib import ExitStack
from bisect import bisect_left
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, isfinite

from .io import fields
from .video_adapters import VideoInput, _rate
from .encoding import binaries, probe
from .transforms import sample_rgba_tile
from .effects import alpha_scaled, transformed_bounds
from .keyframes import CLIP_CLOCKS, ExactEnvelope, clip_animation_time, exact_rational, clip_animation_side
from .effect_graph_blend import BLEND_MODES
from .effect_graph_mattes import validate_key
from .color_correction import ColorCorrectionAnimation, validate_color_correction
from .tone_curves import ToneCurves
from .hue_curves import HueCurves
from .sharpen import validate_sharpen
from .color_wheels import validate_color_wheels
from .zone_grade import validate_zone_grade
from .clip_optics import ClipOpticalStack, apply_clip_optics
from .clip_canvas_fill import ClipCanvasFill
from .clip_opacity import ClipOpacityEnvelope


def media_offset_rational(raw,label):
    # Observed editor offsets include small scientific-notation decimals
    # with a denominator of 2e21. Bound this exception to media endpoints.
    return exact_rational(raw,label,numerator_limit=10**28,denominator_limit=10**22)


@dataclass(frozen=True)
class ClipClock:
    ticks_per_second: int
    timeline_start: int
    timeline_end: int
    source_in: int
    source_out: int
    retime: dict | None = None

    def __post_init__(self):
        values = (self.timeline_start, self.timeline_end, self.source_in, self.source_out)
        if type(self.ticks_per_second) is not int or not 1 <= self.ticks_per_second <= 1_000_000_000:
            raise ValueError("Clip clock needs a bounded positive integer ticks-per-second")
        if any(type(v) is not int or not 0 <= v <= self.ticks_per_second * 86400 for v in values):
            raise ValueError("Clip times must be bounded nonnegative integer ticks")
        if self.timeline_start >= self.timeline_end or self.source_in >= self.source_out:
            raise ValueError("Clip intervals must be nonempty")
        if self.retime is None:
            if self.timeline_end - self.timeline_start != self.source_out - self.source_in:
                raise ValueError("Native neutral clip requires exact 1x source duration")
            a,b=Fraction(self.source_in,self.ticks_per_second),Fraction(self.source_out,self.ticks_per_second)
        else:
            if not isinstance(self.retime,dict) or set(self.retime)!={"mode","source_start","source_end"} or self.retime["mode"] not in ("affine-forward","affine-reverse"):
                raise ValueError("Native retime needs an explicit affine source interval and direction")
            a,b=(media_offset_rational(self.retime[k],f"retime {k}") for k in ("source_start","source_end"))
            if not 0<=a<b<=86400:
                raise ValueError("Invalid retimed media source interval")
        rate=(b-a)/(self.end-self.begin)
        if not Fraction(1,128)<=rate<=128:
            raise ValueError("Native affine rate outside 1/128..128")
        object.__setattr__(self,"_media_begin",a)
        object.__setattr__(self,"_media_end",b)
        reverse=self.retime is not None and self.retime["mode"]=="affine-reverse"
        object.__setattr__(self,"_rate",-rate if reverse else rate)

    @classmethod
    def from_spec(cls,cfg):
        return cls(*(cfg[k] for k in ("ticks_per_second","timeline_start","timeline_end","source_in","source_out")),
                   retime=cfg.get("retime"))

    @property
    def rate(self):
        return self._rate

    @property
    def playback_start(self):
        return self.source_end if self.rate<0 else self.source_begin

    def source_side(self,timeline_side="right"):
        if timeline_side not in ("right","left"):
            raise ValueError("Unknown exact sampling side")
        return ("left" if timeline_side=="right" else "right") if self.rate<0 else timeline_side

    def clip_time_at_source(self,source_time):
        return (source_time-self.playback_start)/self.rate

    @property
    def begin(self):
        return Fraction(self.timeline_start, self.ticks_per_second)

    @property
    def end(self):
        return Fraction(self.timeline_end, self.ticks_per_second)

    @property
    def source_begin(self):
        return self._media_begin

    @property
    def source_end(self):
        return self._media_end

    def frame_interval(self, fps, *, output_limit=None, output_limit_slack=1):
        """Output sample instants in [start,end); preserve off-grid boundaries."""
        rate = _rate(fps)
        first,stop=ceil(self.begin*rate),ceil(self.end*rate)
        if output_limit is not None:
            if (type(output_limit) is not int or output_limit<1 or type(output_limit_slack) is not int
                    or not 1<=output_limit_slack<=16 or stop>output_limit+output_limit_slack):
                raise ValueError("Clip exceeds explicit output grid by more than one frame")
            stop=min(stop,output_limit)
        return first,stop

    def source_time(self, frame, fps):
        if type(frame) is not int or frame < 0:
            raise ValueError("Output frame must be a nonnegative integer")
        t = Fraction(frame, 1) / _rate(fps)
        return self.source_time_at(t)

    def source_time_at(self,t,*,side="right"):
        """Exact time and inward sampling side for nested forward/reverse clips."""
        if not isinstance(t,Fraction) or t<0:
            raise ValueError("Clip local time must be a nonnegative exact rational")
        if side not in ("right","left"):
            raise ValueError("Unknown exact sampling side")
        visible=self.begin<=t<self.end if side=="right" else self.begin<t<=self.end
        if not visible:
            return None
        return self.playback_start+(t-self.begin)*self.rate


def clip_source_time(clock,ctx,fps):
    local=getattr(ctx,"timeline_time",None)
    return clock.source_time(ctx.frame,fps) if local is None else clock.source_time_at(local,side=getattr(ctx,"timeline_side","right"))


def display_end(video, streams):
    """Use the selected video's exact container duration and start PTS.

    An absent duration proves no presentation beyond the last decoded PTS.
    Never extrapolate a last-frame interval from an average rate.
    """
    rows = [s for s in streams if s.get("index") == video.stream_index and s.get("codec_type") == "video"]
    if len(rows) != 1:
        raise ValueError("Cannot identify selected video stream extent")
    row = rows[0]
    if row.get("duration_ts") in (None, "N/A") or row.get("start_pts") in (None, "N/A"):
        return video.timestamps[-1], False
    if Fraction(row["time_base"]) != video.time_base:
        raise ValueError("Stream time base differs from decoded presentation index")
    end = (int(row["start_pts"]) + int(row["duration_ts"]) - video.pts[0]) * video.time_base
    if end <= video.timestamps[-1]:
        raise ValueError("Container duration does not cover decoded presentation index")
    return end, True


def source_frame(video, time, end, *, end_exclusive, side="right"):
    """Floor PTS selection only over independently bounded source presentation."""
    if time is None:
        return None
    if side not in ("left","right"):
        raise ValueError("Unknown exact video sampling side")
    if time < 0 or time > end or (side=="right" and end_exclusive and time==end) or (side=="left" and time==0):
        raise ValueError("Requested clip sample lies outside the verified video extent")
    if side=="left":
        # The reverse traversal samples the open upper endpoint from
        # inside the interval. At an exact PTS use the preceding frame,
        # without subtracting an epsilon or rounding to a media tick.
        return bisect_left(video.timestamps,time)-1
    # The existing adapter's clamp is used only after the exact stream extent
    # check above, so the final decoded image may cover its actual display tail.
    return video.frame_at(time, policy="floor", boundary="clamp")


def source_frame_pair(video,time,end,*,end_exclusive,source_end,side="right",mode="floor"):
    """Exact neighbouring PTS sample; never blend beyond the selected trim."""
    index=source_frame(video,time,end,end_exclusive=end_exclusive,side=side)
    if index is None:
        return None
    if mode=="floor":
        return index,index,Fraction(0)
    if mode not in ("linear-blend","optical-flow"):
        raise ValueError("Unknown native frame interpolation mode")
    upper=index+1
    times=video.timestamps
    if upper>=len(times) or times[upper]>=source_end:
        return index,index,Fraction(0)
    fraction=(time-times[index])/(times[upper]-times[index])
    if not 0<=fraction<=1:
        raise ValueError("Source interpolation lies outside adjacent PTS")
    if fraction==0:
        return index,index,Fraction(0)
    if fraction==1:
        # Preserve the native inward presentation side for reverse playback.
        # At an exact source PTS the left limit must not expose the following
        # frame/shot through the new automatic optical-flow policy.
        if mode=="optical-flow" and side=="left":
            return index,index,Fraction(0)
        return upper,upper,Fraction(0)
    return index,upper,fraction


def fit_scales(source, canvas, fit):
    """Exact dimension ratios; authored fit must be explicit for nonidentity."""
    if any(len(size) != 2 or any(type(v) is not int or v <= 0 for v in size) for size in (source, canvas)):
        raise ValueError("Video fitting needs positive integer dimensions")
    x, y = Fraction(canvas[0], source[0]), Fraction(canvas[1], source[1])
    if fit == "exact":
        if (x, y) != (1, 1):
            raise ValueError("Neutral video clip needs exact full-canvas coded dimensions")
        return x, y
    if fit == "contain":
        return min(x, y), min(x, y)
    if fit == "cover":
        return max(x, y), max(x, y)
    if fit == "stretch":
        return x, y
    raise ValueError("Unknown video fit; choose exact, contain, cover or stretch")


def _bounded_pair(value, label, low, high):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(type(v) not in (int, float) or not isfinite(v) or not low <= v <= high for v in value)):
        raise ValueError(f"Invalid bounded video {label}")
    return tuple(float(v) for v in value)


@dataclass(frozen=True)
class VideoPlacement:
    fit: str
    fit_scale: tuple[Fraction, Fraction]
    scale: tuple[float, float]
    offset: tuple[float, float]
    rotation: float
    opacity: float
    anchor: tuple[float, float] = (.5, .5)
    source_crop: tuple[int, int, int, int] | None = None

    @classmethod
    def from_spec(cls, spec, source, canvas):
        fields(spec, {"fit", "scale", "offset", "rotation", "opacity", "expected_source_size", "animation",
                      "anchor", "source_crop"}, "video geometry")
        expected = spec.get("expected_source_size")
        if expected is not None and (not isinstance(expected, (list, tuple)) or len(expected) != 2
                                     or any(type(v) is not int for v in expected)
                                     or tuple(expected) != tuple(source)):
            raise ValueError("Video source geometry differs from declared import evidence")
        crop = spec.get("source_crop")
        fit_source = source
        if "source_crop" in spec:
            if (not isinstance(crop, (list, tuple)) or len(crop) != 4
                    or any(type(v) is not int for v in crop)
                    or not (0 <= crop[0] < crop[2] <= source[0] and 0 <= crop[1] < crop[3] <= source[1])):
                raise ValueError("Video source crop must be a nonempty integer rectangle within coded pixels")
            crop = tuple(crop)
            fit_source = (crop[2] - crop[0], crop[3] - crop[1])
        anchor = _bounded_pair(spec.get("anchor", [.5, .5]), "normalized source anchor", 0, 1)
        fit = spec.get("fit", "exact")
        base = fit_scales(fit_source, canvas, fit)
        scale = _bounded_pair(spec.get("scale", [1, 1]), "scale", 1/1024, 1024)
        offset = _bounded_pair(spec.get("offset", [0, 0]), "offset", -65536, 65536)
        rotation, opacity = spec.get("rotation", 0), spec.get("opacity", 1)
        if (type(rotation) not in (int, float) or not isfinite(rotation)
                or abs(rotation) > 36000 or type(opacity) not in (int, float)
                or not isfinite(opacity) or not 0 <= opacity <= 1):
            raise ValueError("Invalid bounded video rotation or opacity")
        return cls(fit, base, scale, offset, float(rotation), float(opacity), anchor, crop)

    @property
    def identity(self):
        return (self.fit_scale == (1, 1) and self.scale == (1, 1) and self.offset == (0, 0)
                and self.rotation % 360 == 0 and self.opacity == 1 and self.anchor == (.5, .5)
                and self.source_crop is None)

    def document(self):
        return {"fit": self.fit, "fit_scale": [str(v) for v in self.fit_scale],
                "scale": list(self.scale), "offset": list(self.offset), "rotation": self.rotation,
                "opacity": self.opacity, "anchor": list(self.anchor),
                "source_crop": list(self.source_crop) if self.source_crop is not None else None,
                "sampling": "native-associated-alpha-affine"}

    def sample(self, image, canvas):
        """Return only the visible tile, never an unbounded scaled canvas."""
        if self.identity and image.size == canvas:
            return image.copy(), (0, 0)
        if not self.opacity:
            return None
        with ExitStack() as stack:
            if self.source_crop is not None:
                image = stack.enter_context(image.crop(self.source_crop))
            if self.opacity != 1:
                image = stack.enter_context(alpha_scaled(image, self.opacity))
            return sample_rgba_tile(image, (canvas[0]/2 + self.offset[0], canvas[1]/2 + self.offset[1]),
                                    scale=tuple(float(a)*b for a, b in zip(self.fit_scale, self.scale, strict=True)),
                                    anchor=(image.width*self.anchor[0], image.height*self.anchor[1]),
                                    rotation=self.rotation, clip=(0, 0, *canvas))


@dataclass(frozen=True)
class VideoGeometryAnimation:
    clock: str
    curves: tuple

    @classmethod
    def from_spec(cls, spec):
        fields(spec, {"clock", "channels"}, "video geometry animation")
        clock = spec.get("clock")
        if clock not in CLIP_CLOCKS:
            raise ValueError("Video geometry animation needs an explicit clip/source/timeline/beat clock")
        bounds = {"scale_x": (Fraction(1, 1024), 1024), "scale_y": (Fraction(1, 1024), 1024),
                  "offset_x": (-65536, 65536), "offset_y": (-65536, 65536),
                  "rotation": (-36000, 36000), "opacity": (0, 1)}
        channels = spec.get("channels")
        fields(channels, bounds, "video geometry animation channels")
        if not channels:
            raise ValueError("Video geometry animation needs at least one property")
        curves = tuple((name, ExactEnvelope.from_spec(value, minimum=bounds[name][0], maximum=bounds[name][1]))
                       for name, value in sorted(channels.items()))
        return cls(clock, curves)

    def sample_time(self, clip_clock, source_time, ctx):
        return clip_animation_time(self.clock, clip_clock, source_time, ctx)

    def sample(self, base, time, *, side="right"):
        values = {name: float(curve.sample(time,side=side)) for name, curve in self.curves}
        return replace(base, scale=(values.get("scale_x", base.scale[0]), values.get("scale_y", base.scale[1])),
                       offset=(values.get("offset_x", base.offset[0]), values.get("offset_y", base.offset[1])),
                       rotation=values.get("rotation", base.rotation), opacity=values.get("opacity", base.opacity))

    def document(self):
        return {"clock": self.clock, "channels": {name: curve.document() for name, curve in self.curves}}


def validate_source_key(config, source_size):
    """Reuse the native matte implementation, before any affine sampling."""
    from PIL import ImageColor

    fields(config, {"key_color", "key_colors", "key_space", "tolerance", "softness", "despill",
                    "edge_decontaminate", "edge_expand", "edge_feather", "edge_radius", "matte_pedestal"}, "video chroma key")
    if not ({"tolerance", "softness"} <= set(config)
            and ("key_color" in config or isinstance(config.get("key_colors"), list))):
        raise ValueError("Video chroma key needs explicit colours, tolerance and softness")
    validate_key(config)
    colors = ([config["key_color"]] if "key_color" in config else []) + (config.get("key_colors") or [])
    if any(len(ImageColor.getrgb(color)) != 3 for color in colors):
        raise ValueError("Video chroma key requires opaque RGB key colours")
    if source_size[0] * source_size[1] > 8_388_608:
        raise ValueError("Video chroma key exceeds bounded source raster size")
    return config.copy()


SOURCE_EFFECT_ORDER = ("source_matte", "chroma_key", "color_correction", "source_sharpen", "hue_curves",
                       "tone_curves", "color_wheels", "zone_grade", "source_style")


def source_effect_order(cfg):
    """An explicit list must reference every configured source operator once."""
    active = tuple(name for name in SOURCE_EFFECT_ORDER if name in cfg or (name == "color_correction" and "color_animation" in cfg))
    order = cfg.get("source_effect_order", list(active))
    if (not isinstance(order, list) or any(not isinstance(v, str) for v in order)
            or len(order) != len(active) or set(order) != set(active)):
        raise ValueError("Source effect order must list every configured source operator exactly once")
    return tuple(order)


def source_color_graph(key, color, curves, hue_curves=None, source_sharpen=None, wheels=None, grade=None, *, order=None, matte=None, style=None):
    """Adapt sampled native parameters to ordinary effect-graph nodes and edges."""
    from .effect_graph import EffectGraph
    stages = {
        "source_matte": {"type": "matte", **matte.node} if matte is not None else None,
        "source_style": {"type": "layer_style", **style} if style is not None else None,
        "chroma_key": {"type": "chroma_key", **key} if key is not None else None,
        "color_correction": {"type": "optical", "optic": "color_correction",
                             **{"optic_" + k: v for k, v in color.items()}} if color is not None else None,
        "source_sharpen": {"type": "optical", "optic": "sharpen",
                           "optic_sharpness": source_sharpen["strength"]} if source_sharpen is not None else None,
        "hue_curves": {"type": "optical", "optic": "hue_curves",
                       "optic_hue_curves": hue_curves.config} if hue_curves is not None else None,
        "tone_curves": {"type": "optical", "optic": "tone_curves",
                        "optic_curves": curves.config} if curves is not None else None,
        "color_wheels": {"type": "optical", "optic": "color_wheels",
                         "optic_color_wheels": wheels} if wheels is not None else None,
        "zone_grade": {"type": "optical", "optic": "zone_grade",
                       "optic_zone_grade": grade} if grade is not None else None,
    }
    active = {name for name, stage in stages.items() if stage is not None}
    order = tuple(name for name in SOURCE_EFFECT_ORDER if name in active) if order is None else tuple(order)
    if len(order) != len(active) or set(order) != active:
        raise ValueError("Source effect graph order differs from sampled operators")
    nodes = [{"id": "source", "type": "source"}]
    previous = "source"
    if matte is not None:
        nodes.append({"id": "coverage", "type": "source"})
    for name in order:
        stage = stages[name]
        if stage["type"] == "optical":
            stage = {**stage, "optic_amount": 1, "optic_mix": 1}
        inputs = [previous, "coverage"] if name == "source_matte" else [previous]
        nodes.append({"id": name, "inputs": inputs, **stage})
        previous = name
    return EffectGraph({"nodes": nodes, "output": previous})


def prepare_source_color(image, key, color, curves, hue_curves=None, source_sharpen=None, wheels=None, grade=None, *, order=None, matte=None, style=None, matte_frame=0, matte_seconds=None):
    graph = source_color_graph(key, color, curves, hue_curves, source_sharpen, wheels, grade,
                               order=order, matte=matte, style=style)
    if matte is not None:
        with matte.rgba(image,frame=matte_frame,seconds=matte_seconds) as coverage:
            return graph.render({"source": image, "coverage": coverage}, release_linear=True)
    return graph.render({"source": image}, release_linear=True)


class VideoClipLayer:
    def __init__(self, project, cfg):
        fields(cfg, {"id", "type", "asset", "ticks_per_second", "timeline_start", "timeline_end",
                     "source_in", "source_out", "stream", "geometry", "blend_mode", "chroma_key",
                     "color_correction", "color_animation", "tone_curves", "hue_curves", "source_sharpen", "color_wheels", "zone_grade", "opacity_envelope", "clip_optics", "canvas_fill", "retime", "frame_interpolation", "source_effect_order", "source_matte", "source_style"}, "native video clip")
        self.project, self.cfg, self.id, self.motion = project, cfg, cfg["id"], None
        self.blend_mode = cfg.get("blend_mode", "normal")
        if not isinstance(self.blend_mode, str) or self.blend_mode not in BLEND_MODES:
            raise ValueError("Unknown video blend mode")
        self.clock = ClipClock.from_spec(cfg)
        requested_interpolation=cfg.get("frame_interpolation","auto")
        if requested_interpolation not in ("auto","floor","linear-blend","optical-flow"):
            raise ValueError("Unknown native frame interpolation mode")
        self.asset = project.ref(cfg["asset"])
        ffmpeg, ffprobe = binaries()
        self.ffmpeg = ffmpeg
        self.video = VideoInput.open(self.asset["path"], sha256=self.asset["sha256"],
                                     ffprobe=ffprobe, stream=cfg.get("stream", 0))
        effective_rate=self.clock.rate*getattr(project,"_compound_source_rate",Fraction(1))
        needs_interpolation=(abs(effective_rate)!=1 or self.video.is_vfr or self.video.nominal_rate!=project.fps)
        self.frame_interpolation=("optical-flow" if needs_interpolation else "floor") if requested_interpolation=="auto" else requested_interpolation
        self.interpolation_request=requested_interpolation
        if self.frame_interpolation=="optical-flow":
            try:
                import cv2
            except ImportError as exc:
                raise ValueError("Optical-flow frame interpolation requires the OpenCV runtime") from exc
            self.interpolation_runtime=cv2.__version__
        else:
            self.interpolation_runtime=None
        self.fill=ClipCanvasFill(cfg.get("canvas_fill"),(self.video.width,self.video.height),(project.width,project.height))
        self.source_effect_order = source_effect_order(cfg)
        from .source_matte import source_matte
        from .effect_graph_layer_styles import STYLE_FIELDS, validate_style, validate_style_inputs
        self.source_matte=source_matte(project,cfg["source_matte"],(self.video.width,self.video.height)) if "source_matte" in cfg else None
        self.source_style=cfg.get("source_style")
        if self.source_style is not None:
            if not isinstance(self.source_style,dict) or set(self.source_style)-STYLE_FIELDS:
                raise ValueError("Invalid video source style fields")
            validate_style(self.source_style)
            validate_style_inputs(self.source_style,1)
        self.source_key = (validate_source_key(cfg["chroma_key"], (self.video.width, self.video.height))
                           if "chroma_key" in cfg else None)
        self.source_color = validate_color_correction(cfg["color_correction"]) if "color_correction" in cfg else None
        self.color_animation = ColorCorrectionAnimation.from_spec(cfg["color_animation"]) if "color_animation" in cfg else None
        self.source_curves = ToneCurves(cfg["tone_curves"]) if "tone_curves" in cfg else None
        self.source_hue_curves = HueCurves(cfg["hue_curves"]) if "hue_curves" in cfg else None
        self.source_sharpen = validate_sharpen(cfg["source_sharpen"]) if "source_sharpen" in cfg else None
        self.source_wheels = validate_color_wheels(cfg["color_wheels"]) if "color_wheels" in cfg else None
        self.source_zone_grade = validate_zone_grade(cfg["zone_grade"]) if "zone_grade" in cfg else None
        self.optical_stack = ClipOpticalStack(cfg.get("clip_optics", []), (project.width,project.height),project)
        self.clip_optics = self.optical_stack.config
        self._last_optics = None
        self.placement = VideoPlacement.from_spec(cfg.get("geometry", {}), (self.video.width, self.video.height),
                                                  (project.width, project.height))
        animation = cfg.get("geometry", {}).get("animation")
        self.animation = VideoGeometryAnimation.from_spec(animation) if animation is not None else None
        self.opacity_envelope=ClipOpacityEnvelope(cfg["opacity_envelope"]) if "opacity_envelope" in cfg else None
        streams = probe(self.video.path, ffprobe, timeout=30)["streams"]
        row = next(s for s in streams if s["index"] == self.video.stream_index)
        if any(float(side.get("rotation", 0)) != 0 for side in row.get("side_data_list", [])):
            raise ValueError("Neutral video clip does not map display rotation")
        if row.get("sample_aspect_ratio") not in (None, "N/A", "0:1", "1:1"):
            raise ValueError("Native video clip does not map non-square source pixels")
        self.end, self.exclusive = display_end(self.video, streams)
        first, stop = self.clock.frame_interval(project.fps, output_limit=project.frame_count if getattr(project,"explicit_output_grid",False) else None,
            output_limit_slack=getattr(project,"_time_sampling_factor",1))
        if (first>=stop and not getattr(project,"fractional_timeline_sampling",False)) or stop>project.frame_count:
            raise ValueError("Video clip must cover output frames within the native programme")
        if self.clock.source_end > self.end and self.exclusive:
            raise ValueError("Video source trim exceeds the verified display extent")
        times=(self.clock.source_time(first,project.fps),self.clock.source_time(stop-1,project.fps)) if first<stop else (self.clock.playback_start,)
        for time in times:
            source_frame(self.video,time,self.end,end_exclusive=self.exclusive,side=self.clock.source_side())
        self.reader = self.video.sequential_reader(ffmpeg=self.ffmpeg)
        self._last_index = None
        self._last_sample=None
        self._blend_frames={}
        self._flow_plan=None
        self._flow_pair=None
        self._flow_inputs=[]
        self._flow_report=None
        self._last_placement = None
        self._last_color = None
        self._keyed_image = None
        self._keyed_index = None
        self._keyed_color = None
        self._image = None
        self._origin = None
        self.bounds = None
        self.frame_report = None
        self.evidence = {"source": self.video.document(), "selection": {"floor":"floor-presentation","linear-blend":"adjacent-pts-linear-blend",
                         "optical-flow":"adjacent-pts-structure-aware-optical-flow"}[self.frame_interpolation],
                         "interpolation_request":self.interpolation_request,"optical_flow_runtime":self.interpolation_runtime,
                         "effective_source_rate":str(effective_rate),
                         "clock": {k: cfg[k] for k in ("ticks_per_second", "timeline_start", "timeline_end",
                                                        "source_in", "source_out")},
                         "output_frame_interval": [first, stop], "retime":cfg.get("retime"),"source_rate":str(self.clock.rate), "display_end": str(self.end),
                         "display_end_exclusive": self.exclusive,
                         "geometry": self.placement.document(),
                         "animation": self.animation.document() if self.animation else None,
                         "blend_mode": self.blend_mode, "source_effect_order": list(self.source_effect_order), "source_chroma_key": self.source_key,
                         "source_matte":self.source_matte.config if self.source_matte else None,"source_style":self.source_style,
                         "source_color_correction": self.source_color,
                         "source_color_animation": self.color_animation.document() if self.color_animation else None,
                         "source_tone_curves": self.source_curves.config if self.source_curves else None,
                         "source_sharpen": self.source_sharpen,
                         "source_color_wheels": self.source_wheels,
                         "source_zone_grade": self.source_zone_grade,
                         "canvas_fill":self.fill.config,
                         "clip_optics": self.clip_optics,
                         "source_hue_curves": self.source_hue_curves.config if self.source_hue_curves else None}

    def before_draw(self, frame):
        """Release inactive decoders even if native layer pixels are cache hits."""
        self.before_draw_time(self.clock.source_time(frame,self.project.fps))

    def before_draw_time(self,time):
        if time is None:
            if self._last_index is not None:
                try:
                    self.reader.reset()
                finally:
                    if self._image is not None:
                        self._image.close()
                    if self._keyed_image is not None:
                        self._keyed_image.close()
                        self._keyed_image = None
                    self._keyed_index = None
                    self._image = None
                    self._origin = None
                    self.bounds = None
                    self._last_index = None
                    self._last_sample=None
                    self._clear_blend_frames()
                    self._last_placement = None
                    self._last_color = None
                    self._last_optics = None
                    self._keyed_color = None
                    if self.source_matte:
                        self.source_matte.close()
            self.frame_report = None
        else:
            self.reader.check_unchanged()
            if self.source_matte:
                self.source_matte.check()

    def _clear_flow_pair(self):
        if self._flow_plan is not None:
            self._flow_plan.close()
        for frame in self._flow_inputs:
            frame.close()
        self._flow_plan=None
        self._flow_pair=None
        self._flow_inputs=[]
        self._flow_report=None

    def _clear_blend_frames(self):
        self._clear_flow_pair()
        for frame in self._blend_frames.values():
            frame.close()
        self._blend_frames.clear()

    def _read_sample(self,sample):
        from PIL import Image
        first,second,weight=sample
        if self.frame_interpolation=="floor":
            return self.reader.read(first)
        # Keep at most the two current neighbours. The existing sequential
        # decoder remains the sole owner of source presentation indexing.
        for index in tuple(self._blend_frames):
            if index not in (first,second):
                self._blend_frames.pop(index).close()
        for index in (first,second):
            if index not in self._blend_frames:
                self._blend_frames[index]=self.reader.read(index)
        if first==second:
            self._clear_flow_pair()
            return self._blend_frames[first].copy()
        if self.frame_interpolation=="optical-flow":
            if self._flow_pair!=(first,second):
                self._clear_flow_pair()
                from .structure_morph import StructureMorph
                self._flow_inputs=[self._blend_frames[i].convert("RGBA") for i in (first,second)]
                try:
                    self._flow_plan=StructureMorph(*self._flow_inputs,align_coverage=False,scene_cut_guard=True)
                except BaseException:
                    self._clear_flow_pair()
                    raise
                self._flow_pair=(first,second)
            self._flow_report=self._flow_plan.report()
            return self._flow_plan.render(float(weight))
        return Image.blend(self._blend_frames[first],self._blend_frames[second],float(weight))

    def draw(self, image, ctx):
        time=clip_source_time(self.clock,ctx,self.project.fps)
        self.before_draw_time(time)
        side=self.clock.source_side(getattr(ctx,"timeline_side","right"))
        sample=source_frame_pair(self.video,time,self.end,end_exclusive=self.exclusive,
                                 source_end=self.clock.source_end,side=side,mode=self.frame_interpolation)
        if sample is None:
            return None
        index=sample[0]
        placement = self.placement
        animation_time = None
        if self.animation:
            animation_time = self.animation.sample_time(self.clock, time, ctx)
            placement = self.animation.sample(placement,animation_time,side=clip_animation_side(self.animation.clock,self.clock,ctx))
        color, color_time = self.source_color, None
        if self.color_animation:
            color_time = self.color_animation.sample_time(self.clock, time, ctx)
            color = self.color_animation.sample(color,color_time,side=clip_animation_side(self.color_animation.clock,self.clock,ctx))
        effects, effect_times = self.optical_stack.sample(self.clock,time,ctx)
        if (sample != self._last_sample or placement != self._last_placement or color != self._last_color
                or effects != self._last_optics):
            if (self.source_key is not None or color is not None or self.source_curves is not None
                    or self.source_hue_curves is not None or self.source_sharpen is not None or self.source_wheels is not None or self.source_zone_grade is not None
                    or self.source_matte is not None or self.source_style is not None):
                if sample != self._keyed_index or self._keyed_image is None or color != self._keyed_color:
                    with self._read_sample(sample) as raw, raw.convert("RGBA") as converted:
                        prepared = prepare_source_color(converted,self.source_key,color,self.source_curves,self.source_hue_curves,self.source_sharpen,self.source_wheels,self.source_zone_grade,order=self.source_effect_order,
                            matte=self.source_matte,style=self.source_style,matte_frame=index,matte_seconds=time)
                    if self._keyed_image is not None:
                        self._keyed_image.close()
                    self._keyed_image = prepared
                    self._keyed_index = sample
                    self._keyed_color = color
                sampled = self.fill.sample(placement,self._keyed_image)
            else:
                with self._read_sample(sample) as raw, raw.convert("RGBA") as converted:
                    sampled = self.fill.sample(placement,converted)
            sampled = apply_clip_optics(sampled, (self.project.width,self.project.height), effects)
            if self._image is not None:
                self._image.close()
            self._image, self._origin = sampled if sampled is not None else (None, None)
            self.bounds = transformed_bounds(self._image, *self._origin) if self._image is not None else None
            self._last_index = index
            self._last_sample=sample
            self._last_placement = placement
            self._last_color = color
            self._last_optics = effects
        else:
            self.reader.check_unchanged()
        opacity=None
        if self.opacity_envelope is not None:
            opacity=self.opacity_envelope.sample(self.clock,time,ctx)
            self.bounds=self.opacity_envelope.composite(image,self._image,self._origin,opacity)
        elif self._image is not None:
            image.alpha_composite(self._image, self._origin)
        self.frame_report = {"source_time": str(time), "source_side":side, "source_frame": index,
                             "source_pts": self.video.pts[index],
                             **({"frame_interpolation":{"mode":self.frame_interpolation,"next_frame":sample[1],
                                 "weight":str(sample[2]),
                                 **({"correspondence":self._flow_report} if self._flow_report is not None else {})}} if self.frame_interpolation!="floor" else {}),
                             "geometry": placement.document(),
                             "animation_time": str(animation_time) if animation_time is not None else None,
                             "visible_bounds": self.bounds, "blend_mode": self.blend_mode,
                             **({"opacity_envelope_value":str(opacity)} if opacity is not None else {}),
                             "source_effect_order": list(self.source_effect_order), "source_chroma_key": self.source_key, "source_color_correction": color,
                             "source_matte":self.source_matte.config if self.source_matte else None,"source_style":self.source_style,
                             **({"source_matte_tracking":self.source_matte.report()} if getattr(self.source_matte,"dynamic",False) else {}),
                             "color_animation_time": str(color_time) if color_time is not None else None,
                             "source_tone_curves": self.source_curves.config if self.source_curves else None,
                         "source_sharpen": self.source_sharpen,
                         "source_color_wheels": self.source_wheels,
                         "source_zone_grade": self.source_zone_grade,
                         "canvas_fill":self.fill.config,
                         "clip_optics": self.clip_optics,
                         "sampled_clip_optics": effects, "clip_optics_times": effect_times,
                         "source_hue_curves": self.source_hue_curves.config if self.source_hue_curves else None}
        return self.bounds

    def close(self):
        try:
            self.reader.close()
        finally:
            if self._image is not None:
                self._image.close()
                self._image = None
            if self._keyed_image is not None:
                self._keyed_image.close()
                self._keyed_image = None
            self._keyed_index = None
            self._last_index = None
            self._last_sample=None
            self._clear_blend_frames()
            if self.source_matte:
                self.source_matte.close()

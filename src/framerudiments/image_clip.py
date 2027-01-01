"""Exact-clock pinned still images sharing native video geometry and blends."""

from pathlib import Path

from PIL import Image

from .io import fields, sha256
from .keyframes import clip_animation_side
from .video_clip import ClipClock, VideoPlacement, VideoGeometryAnimation, validate_source_key, prepare_source_color, clip_source_time, source_effect_order
from .effect_graph_blend import BLEND_MODES
from .color_correction import ColorCorrectionAnimation, validate_color_correction
from .tone_curves import ToneCurves
from .hue_curves import HueCurves
from .sharpen import validate_sharpen
from .color_wheels import validate_color_wheels
from .zone_grade import validate_zone_grade
from .clip_optics import ClipOpticalStack, apply_clip_optics
from .effects import transformed_bounds
from .clip_canvas_fill import ClipCanvasFill
from .clip_opacity import ClipOpacityEnvelope
from .source_matte import source_matte
from .effect_graph_layer_styles import STYLE_FIELDS, validate_style, validate_style_inputs
from .transforms import MAX_TRANSFORM_PIXELS


def still_header(path):
    """Inspect a bounded, nonanimated PNG without inferring its color profile."""
    path = Path(path)
    if path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError("Still source exceeds bounded file size")
    with Image.open(path) as image:
        if (image.format != "PNG" or image.mode not in ("RGB", "RGBA")
                or getattr(image, "n_frames", 1) != 1):
            raise ValueError("Still clip requires a single RGB or RGBA PNG")
        if max(image.size) > 32768 or image.width * image.height > MAX_TRANSFORM_PIXELS:
            raise ValueError("Still source exceeds bounded raster size")
        if any(k in image.info for k in ("icc_profile", "gamma", "srgb", "chromaticity", "transparency", "exif")):
            raise ValueError("Still image color/alpha metadata requires an explicit interpretation")
        size, mode = image.size, image.mode
        image.verify()
    return size, mode


def _identity(path):
    stat = Path(path).stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_dev, stat.st_ino


class StillImageClipLayer:
    def __init__(self, project, cfg):
        fields(cfg, {"id", "type", "asset", "ticks_per_second", "timeline_start", "timeline_end",
                     "source_in", "source_out", "geometry", "blend_mode", "chroma_key", "canvas_fill", "source_alpha", "retime",
                     "color_correction", "color_animation", "tone_curves", "hue_curves", "source_sharpen", "color_wheels", "zone_grade", "opacity_envelope", "clip_optics", "source_effect_order", "source_matte", "source_style"},
               "native image clip")
        self.project, self.cfg, self.id, self.motion = project, cfg, cfg["id"], None
        self.clock = ClipClock.from_spec(cfg)
        self.asset = project.ref(cfg["asset"])
        self.source_alpha = cfg.get("source_alpha", "preserve")
        if self.source_alpha not in ("preserve", "opaque_rgb"):
            raise ValueError("Image clip source alpha must be preserve or opaque_rgb")
        self._identity = _identity(self.asset["path"])
        self.size, self.mode = still_header(self.asset["path"])
        self._check()
        canvas = (project.width, project.height)
        self.placement = VideoPlacement.from_spec(cfg.get("geometry", {}), self.size, canvas)
        animation = cfg.get("geometry", {}).get("animation")
        self.animation = VideoGeometryAnimation.from_spec(animation) if animation is not None else None
        self.opacity_envelope=ClipOpacityEnvelope(cfg["opacity_envelope"]) if "opacity_envelope" in cfg else None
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
        self.source_effect_order = source_effect_order(cfg)
        self.source_matte = source_matte(project,cfg["source_matte"],self.size) if "source_matte" in cfg else None
        self.source_style = cfg.get("source_style")
        if self.source_style is not None:
            if not isinstance(self.source_style,dict) or set(self.source_style)-STYLE_FIELDS:
                raise ValueError("Invalid still source style fields")
            validate_style(self.source_style)
            validate_style_inputs(self.source_style,1)
        self.source_key = validate_source_key(cfg["chroma_key"], self.size) if "chroma_key" in cfg else None
        self.blend_mode = cfg.get("blend_mode", "normal")
        if not isinstance(self.blend_mode, str) or self.blend_mode not in BLEND_MODES:
            raise ValueError("Unknown image clip blend mode")
        self.fill=ClipCanvasFill(cfg.get("canvas_fill"),self.size,(project.width,project.height))
        first, stop = self.clock.frame_interval(project.fps, output_limit=project.frame_count if getattr(project,"explicit_output_grid",False) else None,
            output_limit_slack=getattr(project,"_time_sampling_factor",1))
        if (first>=stop and not getattr(project,"fractional_timeline_sampling",False)) or stop>project.frame_count:
            raise ValueError("Image clip must cover output frames within the native programme")
        self._source = None
        self._tile = None
        self._origin = None
        self._placement = None
        self._last_color = None
        self.bounds = None
        self.frame_report = None
        self.evidence = {"source": self.asset, "source_size": list(self.size), "source_mode": self.mode,
                         "selection": "constant-still-no-source-seek",
                         "clock": {k: cfg[k] for k in ("ticks_per_second", "timeline_start", "timeline_end",
                                                      "source_in", "source_out")},
                         "output_frame_interval": [first, stop], "retime":cfg.get("retime"),"source_rate":str(self.clock.rate),"geometry": self.placement.document(),
                         "animation": self.animation.document() if self.animation else None,
                         "blend_mode": self.blend_mode, "source_effect_order": list(self.source_effect_order), "source_matte": self.source_matte.config if self.source_matte else None, "source_style": self.source_style, "source_chroma_key": self.source_key,
                         "source_color_correction": self.source_color,
                         "source_color_animation": self.color_animation.document() if self.color_animation else None,
                         "source_tone_curves": self.source_curves.config if self.source_curves else None,
                         "source_sharpen": self.source_sharpen,
                         "source_color_wheels": self.source_wheels,
                         "source_zone_grade": self.source_zone_grade,
                         "clip_optics": self.clip_optics,
                         "source_hue_curves": self.source_hue_curves.config if self.source_hue_curves else None,
                         "canvas_fill": cfg.get("canvas_fill"), "source_alpha": self.source_alpha}

    def _check(self):
        if _identity(self.asset["path"]) != self._identity:
            raise ValueError("Pinned image clip source changed")
        if getattr(self,"source_matte",None) is not None:
            self.source_matte.check()

    def _load(self):
        self._check()
        if sha256(self.asset["path"]) != self.asset["sha256"]:
            raise ValueError("Pinned image clip source checksum changed")
        with Image.open(self.asset["path"]) as source:
            if source.size != self.size or source.mode != self.mode:
                raise ValueError("Pinned image clip header changed")
            image = source.convert("RGBA")
            if self.source_alpha == "opaque_rgb":
                image.putalpha(255)
        try:
            self._check()
            if self.color_animation is None and self.source_effect_order:
                corrected = prepare_source_color(image,self.source_key,self.source_color,self.source_curves,
                    self.source_hue_curves,self.source_sharpen,self.source_wheels,self.source_zone_grade,
                    order=self.source_effect_order,matte=self.source_matte,style=self.source_style)
                image.close()
                image = corrected
        except BaseException:
            image.close()
            raise
        self._source = image

    def before_draw(self, frame):
        self.before_draw_time(self.clock.source_time(frame,self.project.fps))

    def before_draw_time(self,time):
        if time is None:
            self._release()
            self.frame_report = None
        else:
            self._check()

    def _release(self):
        for name in ("_source", "_tile"):
            image = getattr(self, name)
            if image is not None:
                image.close()
                setattr(self, name, None)
        self._placement = self._origin = self.bounds = self._last_color = self._last_optics = None
        if self.source_matte:
            self.source_matte.close()

    def _sample(self, placement, source):
        return self.fill.sample(placement,source)

    def draw(self, image, ctx):
        time=clip_source_time(self.clock,ctx,self.project.fps)
        self.before_draw_time(time)
        if time is None:
            return None
        if self._source is None:
            self._load()
        placement, animation_time = self.placement, None
        if self.animation:
            animation_time = self.animation.sample_time(self.clock, time, ctx)
            placement = self.animation.sample(placement,animation_time,side=clip_animation_side(self.animation.clock,self.clock,ctx))
        color, color_time = self.source_color, None
        if self.color_animation:
            color_time = self.color_animation.sample_time(self.clock, time, ctx)
            color = self.color_animation.sample(color,color_time,side=clip_animation_side(self.color_animation.clock,self.clock,ctx))
        effects, effect_times = self.optical_stack.sample(self.clock,time,ctx)
        if placement != self._placement or color != self._last_color or effects != self._last_optics:
            if self.color_animation:
                with prepare_source_color(self._source,self.source_key,color,self.source_curves,self.source_hue_curves,self.source_sharpen,self.source_wheels,self.source_zone_grade,order=self.source_effect_order,matte=self.source_matte,style=self.source_style) as corrected:
                    sampled = self._sample(placement, corrected)
            else:
                sampled = self._sample(placement, self._source)
            sampled = apply_clip_optics(sampled, (self.project.width,self.project.height), effects)
            if self._tile is not None:
                self._tile.close()
            self._tile, self._origin = sampled if sampled is not None else (None, None)
            self.bounds = transformed_bounds(self._tile, *self._origin) if self._tile is not None else None
            self._placement = placement
            self._last_color = color
            self._last_optics = effects
        opacity=None
        if self.opacity_envelope is not None:
            opacity=self.opacity_envelope.sample(self.clock,time,ctx)
            self.bounds=self.opacity_envelope.composite(image,self._tile,self._origin,opacity)
        elif self._tile is not None:
            image.alpha_composite(self._tile, self._origin)
        self.frame_report = {"source_time": str(time), "source_frame": 0, "geometry": placement.document(),
                             "animation_time": str(animation_time) if animation_time is not None else None,
                             "visible_bounds": self.bounds, "blend_mode": self.blend_mode,
                             **({"opacity_envelope_value":str(opacity)} if opacity is not None else {}),
                             "source_effect_order": list(self.source_effect_order), "source_matte": self.source_matte.config if self.source_matte else None, "source_style": self.source_style, "source_chroma_key": self.source_key, "source_color_correction": color,
                             **({"source_matte_tracking":self.source_matte.report()} if getattr(self.source_matte,"dynamic",False) else {}),
                             "color_animation_time": str(color_time) if color_time is not None else None,
                             "source_tone_curves": self.source_curves.config if self.source_curves else None,
                         "source_sharpen": self.source_sharpen,
                         "source_color_wheels": self.source_wheels,
                         "source_zone_grade": self.source_zone_grade,
                         "clip_optics": self.clip_optics,
                         "sampled_clip_optics": effects, "clip_optics_times": effect_times,
                         "source_hue_curves": self.source_hue_curves.config if self.source_hue_curves else None,
                             "canvas_fill": self.cfg.get("canvas_fill"),
                             "source_alpha": self.source_alpha}
        return self.bounds

    def close(self):
        try:
            self._check()
            if sha256(self.asset["path"]) != self.asset["sha256"]:
                raise ValueError("Pinned image clip source checksum changed")
        finally:
            self._release()

"""Native bounded SDR straight-RGB colour correction, preserving source alpha."""
from dataclasses import dataclass
from math import isfinite

from PIL import Image

from .transforms import MAX_TRANSFORM_PIXELS
from .io import fields
from .keyframes import CLIP_CLOCKS, ExactEnvelope, clip_animation_time

CONTROLS = {name: (-1, 1) for name in (
    "brightness", "contrast", "saturation", "warmth", "tint", "vibrance",
    "highlights", "shadows", "white_level", "black_level")}
CONTROLS["exposure"] = (-3, 3)
HUE_BANDS = {"red": 0, "orange": 30, "yellow": 60, "green": 120,
             "aqua": 180, "blue": 240, "purple": 270, "magenta": 300}
BAND_CONTROLS = {f"{band}_{control}": (-1, 1) for band in HUE_BANDS
                 for control in ("hue", "saturation", "lightness")}
CONTROLS.update(BAND_CONTROLS)
ROWS = 128


def validate_color_correction(config):
    if not isinstance(config, dict) or set(config) - CONTROLS.keys():
        raise ValueError("Unknown native color correction control")
    for name, value in config.items():
        lo, hi = CONTROLS[name]
        if type(value) not in (int, float) or not isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"Invalid native color correction {name}")
    return config.copy()


def selective_hsl(rgb, config):
    """Smooth circular band interpolation in straight sRGB HSL coordinates."""
    import numpy as np

    high, low = np.max(rgb, axis=-1), np.min(rgb, axis=-1)
    delta = high-low
    lightness = (high+low)*.5
    sat_den = 1-np.abs(2*lightness-1)
    sat = np.divide(delta, sat_den, out=np.zeros_like(delta), where=sat_den>1e-7)
    sat = np.clip(sat, 0, 1)
    r,g,b = np.moveaxis(rgb,-1,0)
    safe = np.where(delta>1e-7, delta, 1)
    hue = np.where(high == r, (g-b)/safe, np.where(high == g, (b-r)/safe+2, (r-g)/safe+4))
    hue = np.mod(hue*60,360)
    centers = np.array([*HUE_BANDS.values(),360], dtype=np.float32)
    index = np.clip(np.searchsorted(centers, hue, side="right")-1, 0, len(HUE_BANDS)-1)
    u = (hue-centers[index])/(centers[index+1]-centers[index])
    u = u*u*(3-2*u)
    # Desaturated pixels have no stable hue. Fade corrections in over the
    # first five percent of HSL saturation; exact neutrals stay unchanged.
    gate = np.clip(sat/.05,0,1)

    def adjustment(control):
        vals = [config.get(f"{band}_{control}",0) for band in HUE_BANDS]
        table = np.asarray([*vals, vals[0]], dtype=np.float32)
        return (table[index]*(1-u)+table[index+1]*u)*gate

    shift = adjustment("hue")
    sat_adj = adjustment("saturation")
    light_adj = adjustment("lightness")
    changed = (shift != 0) | (sat_adj != 0) | (light_adj != 0)
    hue = np.mod(hue+60*shift,360)
    sat = np.clip(sat*(1-np.abs(sat_adj))+np.maximum(0,sat_adj),0,1)
    lightness = np.clip(lightness*(1-np.abs(light_adj))+np.maximum(0,light_adj),0,1)
    c = (1-np.abs(2*lightness-1))*sat
    x = c*(1-np.abs(np.mod(hue/60,2)-1))
    m = lightness-c*.5
    z = np.zeros_like(c)
    sector = np.floor(hue/60).astype(np.int8)
    channels = [np.select([sector==k for k in range(6)], options, default=0)+m
                for options in ((c,x,z,z,x,c),(x,c,c,x,z,z),(z,z,x,c,c,x))]
    out = np.stack(channels,axis=-1)
    return np.where(changed[...,None], np.clip(out,0,1), rgb)


def color_correction(image, config, *, mix=1):
    """Apply an explicit SDR correction in bounded row blocks, alpha unchanged.

    Exposure is stops; other controls are signed around zero. The operation
    works on encoded, straight sRGB channel values, not scene-linear HDR.
    """
    import numpy as np

    config = validate_color_correction(config)
    if image.mode != "RGBA" or image.width*image.height > MAX_TRANSFORM_PIXELS:
        raise ValueError("Native color correction requires a bounded RGBA raster")
    if type(mix) not in (int, float) or not isfinite(mix) or not 0 <= mix <= 1:
        raise ValueError("Invalid color correction mix")
    if not mix or not any(config.values()):
        return image.copy()

    def val(name):
        return config.get(name, 0)

    selective = any(config.get(k,0) for k in BAND_CONTROLS)
    result = Image.new("RGBA", image.size)
    try:
        for y in range(0, image.height, ROWS):
            box = (0, y, image.width, min(y+ROWS, image.height))
            with image.crop(box) as block:
                raw = np.array(block, dtype=np.uint8)
            original = raw[..., :3].astype(np.float32) / 255
            rgb = original.copy()
            rgb *= 2 ** val("exposure")  # exposure before tonal controls
            brightness = val("brightness")
            rgb = rgb*(1-abs(brightness)) + max(0, brightness)
            rgb = (rgb-.5)*(1+val("contrast"))+.5
            warmth, tint = val("warmth"), val("tint")
            rgb *= np.array([1+.35*warmth+.2*tint, 1-.35*tint, 1-.35*warmth+.2*tint], dtype=np.float32)
            rgb = np.clip(rgb, 0, 1)
            luma = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
            dark, light = (1-luma)**2, luma**2
            mid_dark, mid_light = 4*luma*(1-luma)*dark, 4*luma*(1-luma)*light
            shift = (val("black_level")*dark + val("white_level")*light
                     + val("shadows")*mid_dark + val("highlights")*mid_light)
            rgb = np.clip(rgb + shift[..., None], 0, 1)
            luma = (rgb @ np.array([.2126, .7152, .0722], dtype=np.float32))[..., None]
            chroma = np.max(rgb, axis=-1, keepdims=True)-np.min(rgb, axis=-1, keepdims=True)
            saturation = np.maximum(0, 1+val("saturation")+val("vibrance")*(1-chroma))
            rgb = luma + (rgb-luma)*saturation
            rgb = np.clip(rgb, 0, 1)
            if selective:
                rgb = selective_hsl(rgb, config)
            raw[..., :3] = np.rint((original*(1-mix)+rgb*mix)*255).astype(np.uint8)
            with Image.fromarray(raw) as corrected:
                result.paste(corrected, (0,y))
        return result
    except BaseException:
        result.close()
        raise


@dataclass(frozen=True)
class ColorCorrectionAnimation:
    """Native exact-clock envelopes for global and selective source colors."""
    clock: str
    curves: tuple

    @classmethod
    def from_spec(cls, spec):
        fields(spec, {"clock","channels"}, "source color animation")
        clock = spec.get("clock")
        if clock not in CLIP_CLOCKS:
            raise ValueError("Source color animation needs an explicit clip/source/timeline/beat clock")
        channels = spec.get("channels")
        fields(channels, CONTROLS, "source color animation channels")
        if not channels:
            raise ValueError("Source color animation needs at least one property")
        return cls(clock, tuple((name, ExactEnvelope.from_spec(value, minimum=CONTROLS[name][0],
            maximum=CONTROLS[name][1])) for name,value in sorted(channels.items())))

    def sample_time(self, clip_clock, source_time, ctx):
        return clip_animation_time(self.clock, clip_clock, source_time, ctx)

    def sample(self,base,time,*,side="right"):
        return {**(base or {}), **{name: float(curve.sample(time,side=side)) for name,curve in self.curves}}

    def document(self):
        return {"clock": self.clock, "channels": {name: curve.document() for name,curve in self.curves}}

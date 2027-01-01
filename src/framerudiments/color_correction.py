"""Native bounded SDR straight-RGB colour correction, preserving source alpha."""
from math import isfinite

from PIL import Image

from .transforms import MAX_TRANSFORM_PIXELS

CONTROLS = {name: (-1, 1) for name in (
    "brightness", "contrast", "saturation", "warmth", "tint", "vibrance",
    "highlights", "shadows", "white_level", "black_level")}
CONTROLS["exposure"] = (-3, 3)
ROWS = 128


def validate_color_correction(config):
    if not isinstance(config, dict) or set(config) - CONTROLS.keys():
        raise ValueError("Unknown native color correction control")
    for name, value in config.items():
        lo, hi = CONTROLS[name]
        if type(value) not in (int, float) or not isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"Invalid native color correction {name}")
    return config.copy()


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
            raw[..., :3] = np.rint((original*(1-mix)+rgb*mix)*255).astype(np.uint8)
            with Image.fromarray(raw) as corrected:
                result.paste(corrected, (0,y))
        return result
    except BaseException:
        result.close()
        raise

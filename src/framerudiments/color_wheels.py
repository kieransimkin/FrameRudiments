"""Native three-zone SDR colour wheels, with explicit exposure and hue units."""
from PIL import Image

from .io import fields, number
from .transforms import MAX_TRANSFORM_PIXELS

ZONES = ("lift", "gamma", "gain")
CONTROLS = {"exposure": (-6, 6), "red": (-6, 6), "green": (-6, 6), "blue": (-6, 6),
            "hue": (-360, 360), "saturation": (-1, 3)}


def validate_color_wheels(config):
    fields(config, set(ZONES), "color wheels")
    out = {}
    for zone, values in config.items():
        fields(values, set(CONTROLS), f"color wheel {zone}")
        out[zone] = {k: number(v, k, minimum=CONTROLS[k][0], maximum=CONTROLS[k][1])
                     for k, v in values.items()}
    return out


def adjust_hsl(rgb, shift, saturation):
    """Rotate hue in degrees and multiply HSL saturation, preserving lightness."""
    import numpy as np

    high, low = rgb.max(axis=-1), rgb.min(axis=-1)
    delta = high-low
    light = (high+low)*.5
    den = 1-np.abs(2*light-1)
    sat = np.divide(delta, den, out=np.zeros_like(delta), where=den>1e-7)
    r, g, b = np.moveaxis(rgb, -1, 0)
    safe = np.where(delta>1e-7, delta, 1)
    h = np.where(high==r, (g-b)/safe, np.where(high==g, (b-r)/safe+2, (r-g)/safe+4))
    h = np.mod(h+shift/60, 6)
    sat = np.clip(sat*saturation, 0, 1)
    c = den*sat
    x = c*(1-np.abs(np.mod(h, 2)-1))
    m = light-c*.5
    z = np.zeros_like(c)
    sector = np.floor(h).astype(np.int8)
    out = np.stack([np.select([sector==k for k in range(6)], opts, default=0)+m
                    for opts in ((c,x,z,z,x,c),(x,c,c,x,z,z),(z,z,x,c,c,x))], axis=-1)
    return np.where(((shift!=0)|(saturation!=1))[...,None], np.clip(out,0,1), rgb)


def color_wheels(image, config, *, mix=1):
    """Blend lift/midtone/gain controls at encoded Rec.709 luminance 0/.5/1.

    Adjacent wheels interpolate with smoothstep; the three weights sum to
    one. Global and per-channel values are additive exposure stops, then
    HSL hue rotation (degrees) and saturation gain (1 + signed adjustment).
    All weights use the *original* luminance; alpha and hidden RGB are exact.
    This is a native SDR operator, not a Filmora proprietary algorithm.
    """
    import numpy as np

    config = validate_color_wheels(config)
    mix = number(mix, "wheel mix", minimum=0, maximum=1)
    if image.mode != "RGBA" or image.width*image.height > MAX_TRANSFORM_PIXELS:
        raise ValueError("Color wheels require a bounded RGBA raster")
    if not mix or not any(v for zone in config.values() for v in zone.values()):
        return image.copy()
    table = {k: np.array([config.get(z, {}).get(k, 0) for z in ZONES], dtype=np.float32)
             for k in CONTROLS}
    result = Image.new("RGBA", image.size)
    rows = max(1, min(128, 262144//image.width))
    try:
        for y in range(0, image.height, rows):
            with image.crop((0, y, image.width, min(y+rows, image.height))) as tile:
                raw = np.array(tile, dtype=np.uint8)
            original = raw[..., :3].astype(np.float32)/255
            luma = np.clip(original @ np.array([.2126,.7152,.0722], dtype=np.float32), 0, 1)
            t = np.clip(2*luma, 0, 1)
            s = np.clip(2*luma-1, 0, 1)
            t, s = t*t*(3-2*t), s*s*(3-2*s)
            weights = (1-t, t-s, s)
            def value(k):
                return sum(w*v for w,v in zip(weights, table[k]))
            stops = value("exposure")[...,None]+np.stack([value(k) for k in ("red","green","blue")], axis=-1)
            rgb = np.clip(original*np.exp2(stops), 0, 1)
            rgb = adjust_hsl(rgb, value("hue"), 1+value("saturation"))
            output = np.rint((original*(1-mix)+rgb*mix)*255).astype(np.uint8)
            raw[..., :3] = np.where(raw[...,3:4]>0, output, raw[..., :3])
            with Image.fromarray(raw) as block:
                result.paste(block, (0,y))
        return result
    except BaseException:
        result.close()
        raise

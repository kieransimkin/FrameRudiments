"""Ordered post-placement static optical effects shared by native clips."""
from PIL import Image

from . import optics
from .transforms import MAX_TRANSFORM_PIXELS

# These are time-independent native modes. Animated optical effects require
# an explicit clock and sampled cache identity, rather than freezing at t=0.
STATIC_MODES = {"hue","rgb_split","channel_offset","highlight","halation","zoom_blur",
                "spin_blur","directional","drawing_blur","mini_zoom","color_correction",
                "tone_curves","hue_curves","color_wheels","zone_grade","sharpen"}


def validate_clip_optics(config, canvas):
    if not isinstance(config,list) or len(config)>16:
        raise ValueError("Clip optics require at most 16 ordered static effects")
    if config and canvas[0]*canvas[1]>MAX_TRANSFORM_PIXELS:
        raise ValueError("Clip optics exceed bounded canvas size")
    for stage in config:
        if (not isinstance(stage,dict) or stage.get("optic") not in STATIC_MODES
                or set(stage)-optics.FIELDS or stage.get("optic_keys") or stage.get("optic_easing")):
            raise ValueError("Clip optics require a static supported optical mode")
        optics.validate(stage,1)
    return config.copy()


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
    try:
        for stage in stages:
            new=optics.render(current,stage)
            current.close()
            current=new
        return current,(0,0)
    except BaseException:
        current.close()
        raise

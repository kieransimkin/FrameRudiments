"""Explicit isolated clip canvas fills, shared by still/video/sequence layers."""
from dataclasses import replace
from math import isfinite

from PIL import Image, ImageColor, ImageFilter, ImageOps

from .effects import alpha_scaled
from .transforms import MAX_TRANSFORM_PIXELS


def _opaque_rgb(value):
    if not isinstance(value,str):
        raise ValueError("Clip canvas fill needs an opaque RGB color")
    rgb=ImageColor.getrgb(value)
    if len(rgb)!=3:
        raise ValueError("Clip canvas fill needs an opaque RGB color")
    return rgb


class ClipCanvasFill:
    """Fill before foreground opacity and post-placement optics.

    Source blur is a centered cover of the prepared source (including its
    matte/grade), flattened onto an explicit opaque matte before filtering.
    Foreground geometry does not move or scale the background.
    """
    def __init__(self,config,source_size,canvas):
        self.canvas=canvas
        self.config=config
        self.radius=None
        self.color=None
        if config is None:
            return
        if canvas[0]*canvas[1]>MAX_TRANSFORM_PIXELS or source_size[0]*source_size[1]>MAX_TRANSFORM_PIXELS:
            raise ValueError("Clip canvas fill exceeds bounded raster size")
        if isinstance(config,str):
            self.color=_opaque_rgb(config)
        elif isinstance(config,dict) and set(config)=={"mode","radius","matte"} and config["mode"]=="source-blur":
            radius=config["radius"]
            if type(radius) not in (int,float) or not isfinite(radius) or not 0<=radius<=128:
                raise ValueError("Source blur radius must be 0..128 output pixels")
            self.radius=float(radius)
            self.color=_opaque_rgb(config["matte"])
            self.config=dict(config)
        else:
            raise ValueError("Unknown clip canvas fill; use opaque color or explicit source-blur")

    def sample(self,placement,source):
        if self.config is None:
            return placement.sample(source,self.canvas)
        if not placement.opacity:
            return None
        if self.radius is None:
            result=Image.new("RGBA",self.canvas,(*self.color,255))
        else:
            # Resize/crop directly to the bounded target, not an oversized
            # intermediate cover raster. Flatten first for correct alpha.
            with Image.new("RGBA",source.size,(*self.color,255)) as opaque:
                opaque.alpha_composite(source)
                with ImageOps.fit(opaque,self.canvas,method=Image.Resampling.BICUBIC) as cover:
                    result=cover.filter(ImageFilter.GaussianBlur(self.radius))
        try:
            sampled=replace(placement,opacity=1).sample(source,self.canvas)
            if sampled is not None:
                tile,origin=sampled
                with tile:
                    result.alpha_composite(tile,origin)
            if placement.opacity!=1:
                adjusted=alpha_scaled(result,placement.opacity)
                result.close()
                result=adjusted
            return result,(0,0)
        except BaseException:
            result.close()
            raise

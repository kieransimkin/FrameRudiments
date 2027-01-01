"""Exact, post-optics opacity modulation shared by source-backed clips."""
from .effects import alpha_scaled, transformed_bounds
from .keyframes import CLIP_CLOCKS, ExactEnvelope, clip_animation_time, clip_animation_side


class ClipOpacityEnvelope:
    def __init__(self,spec):
        if not isinstance(spec,dict) or set(spec)!={"clock","envelope"} or spec["clock"] not in CLIP_CLOCKS:
            raise ValueError("Clip opacity envelope needs explicit clip/source/timeline/beat clock")
        self.clock=spec["clock"]
        self.curve=ExactEnvelope.from_spec(spec["envelope"],minimum=0,maximum=1)

    def sample(self,clip_clock,source_time,ctx):
        return self.curve.sample(clip_animation_time(self.clock,clip_clock,source_time,ctx),
                                 side=clip_animation_side(self.clock,clip_clock,ctx))

    def composite(self,canvas,tile,origin,weight):
        if tile is None or not weight:
            return None
        if weight==1:
            canvas.alpha_composite(tile,origin)
            return transformed_bounds(tile,*origin)
        with alpha_scaled(tile,float(weight)) as faded:
            canvas.alpha_composite(faded,origin)
            return transformed_bounds(faded,*origin)

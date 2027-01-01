"""Prepared scene-to-scene structure bridges as native beat-timed transitions.

The independent image generator produces actual coherent intermediate images.
FrameRudiments never claims to generate novel geometry from two opaque images
alone; it registers adjacent prepared structures, without the centre handoff.
"""
from bisect import bisect_right
from fractions import Fraction
import math
import re

from .structure_morph import StructureMorph
from .effect_graph_transition_timing import validate_transition_timing

MAX_KEYFRAMES=8


def _positions(count, positions=None):
    if not 3<=count<=MAX_KEYFRAMES:
        raise ValueError("Scene morph needs 3..8 ordered images including a prepared structural bridge")
    if positions is None:
        return tuple(Fraction(i,count-1) for i in range(count))
    if not isinstance(positions,(list,tuple)) or len(positions)!=count:
        raise ValueError("One position is required for every scene keyframe")
    if any(type(p) not in (int,float,Fraction) or not math.isfinite(p) for p in positions):
        raise ValueError("Scene keyframe positions must be finite numbers")
    times=tuple(Fraction(str(p)) for p in positions)
    if times[0]!=0 or times[-1]!=1 or any(a>=b for a,b in zip(times,times[1:])):
        raise ValueError("Scene keyframe positions must strictly increase from 0 to 1")
    return times


def scene_morph_graph(source_ids, *, start_beat, duration_beats, positions=None):
    """Build a native EffectGraph recipe; source IDs refer to prepared images."""
    if (not isinstance(source_ids,(list,tuple)) or
            any(not isinstance(name,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,31}',name)
                for name in source_ids) or len(set(source_ids))!=len(source_ids)
            or "scene-morph" in source_ids):
        raise ValueError("Scene morph requires distinct stable source IDs")
    timing={"clock":"continuous","start_beat":start_beat,"duration_beats":duration_beats,"preset":"linear"}
    validate_transition_timing(timing)
    positions=_positions(len(source_ids),positions)
    start,duration=Fraction(str(start_beat)),Fraction(str(duration_beats))
    stages=[]
    for i,(a,b) in enumerate(zip(positions,positions[1:])):
        timing={"clock":"continuous","start_beat":float(start+a*duration),
                "duration_beats":float((b-a)*duration),"preset":"linear"}
        validate_transition_timing(timing)
        stages.append({"id":f"bridge-{i}","transition_style":"scene_morph_step","timing":timing})
    return {"nodes":[*({"id":name,"type":"source"} for name in source_ids),
                      {"id":"scene-morph","type":"transition_chain","inputs":list(source_ids),"stages":stages}],
            "output":"scene-morph"}


class SceneMorph:
    """Reusable adjacent-frame plans for bounded efficient sequential preview."""

    def __init__(self,images,positions=None):
        self.images=tuple(images)
        self.positions=_positions(len(self.images),positions)
        if (any(im.mode!="RGBA" or im.size!=self.images[0].size for im in self.images)
                or self.images[0].width*self.images[0].height>8_294_400):
            raise ValueError("Scene morph inputs need equal-sized RGBA working images (up to 4K)")
        self.active_index=None
        self.active=None
        self.reports={}

    def render(self,progress):
        if type(progress) not in (int,float,Fraction) or not math.isfinite(progress):
            raise ValueError("Scene morph progress must be finite")
        time=Fraction(str(progress))
        if not 0<=time<=1:
            raise ValueError("Scene morph progress must be in [0,1]")
        if time in self.positions:
            return self.images[self.positions.index(time)].copy()
        index=bisect_right(self.positions,time)-1
        if index!=self.active_index:
            self.close()
            self.active=StructureMorph(self.images[index],self.images[index+1],coarse_handoff=False)
            self.active_index=index
            self.reports[index]=self.active.report()
        a,b=self.positions[index:index+2]
        return self.active.render(float((time-a)/(b-a)))

    def close(self):
        if self.active is not None:
            self.active.close()
        self.active,self.active_index=None,None

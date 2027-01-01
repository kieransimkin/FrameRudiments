"""Native clip-effect DAGs sampled across two-source transition template time."""
from fractions import Fraction
from types import SimpleNamespace

from .clip_optics import ClipOpticalStack, clip_optical_graph
from .keyframes import exact_rational
from .video_clip import ClipClock


class CompoundTransition:
    """Sequence of bounded template-time source selections and native effects.

    Template timing and each effect's clip-local clock remain independent of
    the host transition duration. No placeholder media is ever opened.
    """
    def __init__(self,spec,canvas,project=None):
        if (not isinstance(spec,dict) or set(spec)!={"duration","phases"}
                or not isinstance(spec["phases"],list) or not 1<=len(spec["phases"])<=16):
            raise ValueError("Compound transition requires explicit bounded phases")
        self.duration=exact_rational(spec["duration"],"template duration")
        if not 0<self.duration<=60:
            raise ValueError("Compound transition template duration exceeds bounds")
        self.phases=[]
        end=Fraction(0)
        for row in spec["phases"]:
            if (not isinstance(row,dict) or set(row)!={"side","begin","end","clip_begin","clip_end","stages"}
                    or row["side"] not in ("from","to")):
                raise ValueError("Invalid compound transition phase")
            begin,next_end,clip_begin,clip_end=(exact_rational(row[k],k) for k in ("begin","end","clip_begin","clip_end"))
            if not 0<=clip_begin<=begin==end<next_end<=clip_end<=self.duration:
                raise ValueError("Compound transition clock must cover its phase")
            stack=ClipOpticalStack(row["stages"],canvas,project)
            # ClipClock uses integral ticks; choose exact common denominator.
            elapsed=clip_end-clip_begin
            scale=elapsed.denominator
            clip=ClipClock(scale,0,elapsed.numerator,0,elapsed.numerator)
            self.phases.append((begin,next_end,clip_begin,row["side"],stack,clip))
            end=next_end
        if end!=self.duration or self.phases[0][3]!="from" or self.phases[-1][3]!="to":
            raise ValueError("Compound transition must cover both endpoints")

    def render(self,a,b,progress):
        if not isinstance(progress,Fraction):
            raise ValueError("Compound template sampling requires exact progress")
        if progress<=0:
            return a.copy()
        if progress>=1:
            return b.copy()
        t=progress*self.duration
        for begin,end,origin,side,stack,clip in self.phases:
            if begin<=t<end:
                image=a if side=="from" else b
                if not stack.stages:
                    return image.copy()
                sampled,_=stack.sample(clip,t-origin,SimpleNamespace())
                return clip_optical_graph(sampled).render({"source":image})
        raise ValueError("Compound transition phase not found")

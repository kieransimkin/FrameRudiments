"""Explicit comparison policy for Filmora PCM clocks and grid placement."""
from fractions import Fraction
import math

from ..audio_mix import sample_position
from .filmora_metadata import speed_kind,unit_clip_clock
from .filmora_retime import affine_candidate,REVERSE_PROFILE

PROFILE="affine-pcm-varispeed"
GRID_PROFILE="nearest-sample-boundaries"
TICKS=10_000_000


def audio_clock_candidate(clip,profile,*,pcm_tail_end=None):
    if speed_kind(clip) in ("implicit_unit_candidate","explicit_unit_candidate"):
        unit_clip_clock(clip,TICKS,pcm_tail_end=pcm_tail_end)
        return None
    if profile!=PROFILE or pcm_tail_end is not None:
        raise ValueError("Retimed audio requires explicit PCM varispeed candidate")
    result=affine_candidate(clip,REVERSE_PROFILE)
    return {**result,"audio_profile":PROFILE,"pitch_policy":"varispeed-not-pitch-preserving"}


def grid_position(ticks,rate,profile):
    if profile is None:
        return sample_position(ticks,TICKS,rate),None
    if profile!=GRID_PROFILE or type(ticks) is not int or ticks<0 or type(rate) is not int or rate<=0:
        raise ValueError("Unknown audio sample grid candidate")
    value=Fraction(ticks*rate,TICKS)
    near=(2*value.numerator+value.denominator)//(2*value.denominator)
    return near,{"ticks":ticks,"sample":near,"error_samples":str(Fraction(near)-value)}


def mix_retime(native,rate,output_rate=None):
    start,end=(Fraction(native[k])*rate for k in ("source_start","source_end"))
    return math.floor(start),{"mode":"varispeed","direction":"reverse" if native["mode"]=="affine-reverse" else "forward",
                              "source_start":str(start),"source_end":str(end),
                              **({"source_rate":rate} if output_rate is not None and rate!=output_rate else {})}


def clipped_retime(native,begin,end,left,right):
    """Exact source endpoints after clipping a retimed leaf through a unit group."""
    a,b=(Fraction(native[k]) for k in ("source_start","source_end"))
    span=b-a
    f0,f1=Fraction(left-begin,end-begin),Fraction(right-begin,end-begin)
    lo,hi=(b-span*f1,b-span*f0) if native["mode"]=="affine-reverse" else (a+span*f0,a+span*f1)
    return {**native,"source_start":str(lo),"source_end":str(hi)}

def mix_rate_conversion(trim,out,source_rate,output_rate):
    if source_rate==output_rate:
        raise ValueError("Sample rate conversion requires different rate")
    lo,hi=(Fraction(t*source_rate,TICKS) for t in (trim,out))
    return math.floor(lo),{"mode":"sample-rate-conversion","direction":"forward","source_start":str(lo),
                           "source_end":str(hi),"source_rate":source_rate}

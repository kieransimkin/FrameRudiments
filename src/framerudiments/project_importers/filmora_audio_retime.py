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


def muted_audio_clock_candidate(clip,profile):
    """Validate an omitted neutral audio occurrence without reading its media.

    The narrowly observed unit clock can declare a shorter source end.
    For a proven muted track this is only evidence, never source-tail
    padding or a claim about missing PCM. Audible clips stay strict.
    """
    try:
        audio_clock_candidate(clip,profile)
        return None
    except ValueError:
        if speed_kind(clip)!="explicit_unit_candidate":
            raise
        from ..video_clip import ClipClock,media_offset_rational
        from ..io import parse_json
        from .filmora_basic import _digest
        import re
        speed=clip["speed"]
        if set(speed)!={"offset","offsetEnd","reverse","speedParam"}:
            raise
        curve=parse_json(speed["speedParam"])
        if (set(curve)!={"Version","ParameterType","keyframeSets","MD5","_totalTime"}
                or type(curve["Version"]) is not int or type(curve["ParameterType"]) is not int
                or not isinstance(curve["MD5"],str) or not re.fullmatch(r"[0-9a-fA-F]{32}",curve["MD5"])):
            raise
        keys=curve["keyframeSets"]
        if (len(keys)!=2 or any(set(k)!={"_time","_value","Interpolation"} for k in keys)
                or any(type(k["Interpolation"]) is not int or type(k["_value"]) not in (int,float) for k in keys)):
            raise
        if any(type(x) not in (int,float) for x in (speed["offset"],speed["offsetEnd"],curve["_totalTime"],keys[1]["_time"])):
            raise
        clock=ClipClock(TICKS,*(clip[k] for k in ("tlBegin","tlEnd","inPoint","outPoint")))
        begin=media_offset_rational(speed["offset"],"offset")
        end=media_offset_rational(speed["offsetEnd"],"offsetEnd")
        total=media_offset_rational(curve["_totalTime"],"speed total")
        last=media_offset_rational(keys[1]["_time"],"speed terminal time")
        difference=clock.source_end-end
        if (last!=total or abs(total-clock.source_end)>Fraction(1,TICKS)
                or abs(begin-clock.source_begin)>Fraction(1,TICKS)
                or not clock.source_begin<end<clock.source_end
                or not Fraction(1,TICKS)<difference<=Fraction(1,10)):
            raise
        return {"policy":"muted-unit-short-end-discrepancy-no-source-verification",
                "payload_sha256":_digest(speed),
                "timeline_ticks":[clock.timeline_start,clock.timeline_end],
                "raw_source_ticks":[clock.source_in,clock.source_out],
                "declared_source_end_seconds":str(end),"end_discrepancy_seconds":str(difference),
                "source_opened":False,"source_tail_verified":False}


def grid_position(ticks,rate,profile):
    # Fractional ticks occur only when mapping a validated affine compound.
    # Preserve exact world time until the one explicit sample-grid decision.
    if type(ticks) not in (int,Fraction) or ticks<0 or type(rate) is not int or rate<=0:
        raise ValueError("Unknown audio sample grid candidate")
    if profile is None:
        if type(ticks) is int:
            return sample_position(ticks,TICKS,rate),None
        value=ticks*rate/TICKS
        if value.denominator!=1:
            raise ValueError("Audio clip boundary is not exactly on the sample grid")
        return int(value),None
    if profile!=GRID_PROFILE:
        raise ValueError("Unknown audio sample grid candidate")
    value=Fraction(ticks)*rate/TICKS
    near=(2*value.numerator+value.denominator)//(2*value.denominator)
    exact_ticks=int(ticks) if Fraction(ticks).denominator==1 else str(ticks)
    return near,{"ticks":exact_ticks,"sample":near,"error_samples":str(Fraction(near)-value)}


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

def compound_retime_entries(audio,begin,end,parent_native):
    """Flatten a validated affine audio parent into exact leaf occurrences.

    Clock positions are rational ticks, not rounded at an intermediate
    nesting level. A reverse parent flips placement and leaf playback
    direction; local source endpoints remain in ascending order. No gain,
    pitch-preservation or authored automation behavior is inferred.
    """
    a,b=(Fraction(parent_native[k])*TICKS for k in ("source_start","source_end"))
    reverse=parent_native["mode"]=="affine-reverse"
    duration=end-begin
    if b<=a or duration<=0:
        raise ValueError("Invalid affine compound audio interval")
    scale=Fraction(duration)/(b-a)
    entries=[]
    for cb,ce,si,so,ref,child_muted,tail,native in audio:
        left,right=max(Fraction(cb),a),min(Fraction(ce),b)
        if left>=right:
            continue
        if tail:
            raise ValueError("Retimed compound audio source tail needs explicit composed silence policy")
        if native is None:
            lo,hi=(Fraction(si)+left-cb)/TICKS,(Fraction(si)+right-cb)/TICKS
            leaf_reverse=False
        else:
            clipped=clipped_retime(native,cb,ce,left,right)
            lo,hi=(Fraction(clipped[k]) for k in ("source_start","source_end"))
            leaf_reverse=clipped["mode"]=="affine-reverse"
        if reverse:
            start,stop=begin+(b-right)*scale,begin+(b-left)*scale
        else:
            start,stop=begin+(left-a)*scale,begin+(right-a)*scale
        direction="affine-reverse" if reverse!=leaf_reverse else "affine-forward"
        composed={"mode":direction,"source_start":str(lo),"source_end":str(hi)}
        entries.append((start,stop,lo*TICKS,hi*TICKS,ref,child_muted,False,composed))
    return entries


def mix_rate_conversion(trim,out,source_rate,output_rate):
    if source_rate==output_rate:
        raise ValueError("Sample rate conversion requires different rate")
    lo,hi=(Fraction(t*source_rate,TICKS) for t in (trim,out))
    return math.floor(lo),{"mode":"sample-rate-conversion","direction":"forward","source_start":str(lo),
                           "source_end":str(hi),"source_rate":source_rate}

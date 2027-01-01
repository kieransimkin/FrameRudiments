"""Evidence-bounded comparison for observed forward Filmora speed records."""
from decimal import Decimal
from fractions import Fraction
import json
import re

from ..io import parse_json
from ..video_clip import ClipClock, media_offset_rational
from .filmora_basic import _digest
from .filmora_curve import number_token
from .filmora_metadata import speed_kind, unit_clip_clock

PROFILE="offset-affine-forward"
REVERSE_PROFILE="offset-affine-forward-reverse"
PROFILES=(PROFILE,REVERSE_PROFILE)
TICKS=10_000_000


def affine_candidate(clip,profile):
    """Use exact offset endpoints only for independently consistent records.

    Interpolation-6 is not interpreted as a vendor speed ramp. The
    observed two-point profile (initial value, terminal 1, linear-looking
    derivatives) consistently matches an affine offset span; this explicit
    candidate retains the raw curve and uses the measured endpoints.
    """
    kind=speed_kind(clip)
    if profile not in PROFILES or kind not in ("retimed","reverse") or (kind=="reverse" and profile!=REVERSE_PROFILE):
        raise ValueError("Clip speed is not an established affine candidate for the selected direction")
    reverse=kind=="reverse"
    speed=clip["speed"]
    if set(speed)!={"offset","offsetEnd","reverse","speedParam"} or speed["reverse"] is not reverse:
        raise ValueError("Unknown affine speed descriptor")
    raw=speed["speedParam"]
    if not isinstance(raw,str) or not 1<=len(raw)<=65536:
        raise ValueError("Invalid affine speed curve payload")
    parse_json(raw)
    d=json.loads(raw,parse_float=Decimal)
    schema={"Version","ParameterType","keyframeSets","MD5","_totalTime"}|({"reverse"} if reverse else set())
    if (not isinstance(d,dict) or set(d)!=schema or (reverse and (type(d["reverse"]) is not int or d["reverse"]!=1))
            or type(d["Version"]) is not int or d["Version"]!=3 or type(d["ParameterType"]) is not int
            or d["ParameterType"]!=0 or not isinstance(d["MD5"],str) or not re.fullmatch(r"[0-9a-fA-F]{32}",d["MD5"])):
        raise ValueError("Unknown affine speed curve schema")
    keys=d["keyframeSets"]
    if (not isinstance(keys,list) or len(keys)!=2 or any(not isinstance(k,dict) for k in keys)
            or any(not {"_time","_value","Interpolation"}<=set(k) for k in keys)
            or any(type(k["Interpolation"]) is not int or k["Interpolation"]!=6 for k in keys)):
        raise ValueError("Unknown affine speed curve shape")
    t0,t1=(number_token(k["_time"],"speed time") for k in keys)
    initial,terminal=(number_token(k["_value"],"speed value") for k in keys)
    total=number_token(d["_totalTime"],"speed total")
    if t0!=0 or t1!=total or not 0<total<=86400 or not Fraction(1,128)<=initial<=128 or terminal!=1:
        raise ValueError("Speed knots do not match the observed affine profile")
    base={"_time","_value","Interpolation"}
    if initial==1:
        if not reverse or any(set(k)!=base for k in keys):
            raise ValueError("Unknown reverse unit-speed key shape")
    else:
        if set(keys[0])!=base|{"_rightDerivative"} or set(keys[1])!=base|{"_leftDerivative"}:
            raise ValueError("Unknown affine speed tangent shape")
        # The observed fixed-precision derivatives describe the straight
        # secant between the initial rate and terminal value. This validates
        # shape only; we do not integrate an unknown interpolation code.
        derivative=(terminal-initial)/total
        if any(abs(number_token(k[field],field)-derivative)>Fraction(1,100_000_000)
               for k,field in ((keys[0],"_rightDerivative"),(keys[1],"_leftDerivative"))):
            raise ValueError("Speed derivatives differ from observed affine profile")
    clock=ClipClock(TICKS,*(clip[k] for k in ("tlBegin","tlEnd","inPoint","outPoint")))
    if any(type(speed[k]) not in (int,float) for k in ("offset","offsetEnd")):
        raise ValueError("Speed offsets must be finite numeric seconds")
    a,b=(media_offset_rational(speed[k],k) for k in ("offset","offsetEnd"))
    if not 0<=a<b<=total+Fraction(1,TICKS):
        raise ValueError("Speed offsets outside declared source extent")
    duration=clock.end-clock.begin
    deviation=abs((b-a)-duration*initial)
    # Raw timeline ticks and serialized decimal rate can each differ by
    # their original quantization. No broad timing tolerance or rounding
    # is used when building the actual native endpoints.
    budget=(initial+1)/TICKS+duration/Fraction(100_000_000)
    if deviation>budget:
        raise ValueError("Affine speed offsets materially contradict initial rate")
    native={"mode":"affine-reverse" if reverse else "affine-forward","source_start":str(a),"source_end":str(b)}
    mapped=ClipClock(TICKS,clock.timeline_start,clock.timeline_end,clock.source_in,clock.source_out,retime=native)
    return {"profile":profile,"direction":"reverse" if reverse else "forward","payload_sha256":_digest(speed),"wall_clock_ticks":[clock.timeline_start,clock.timeline_end],
            "raw_trim_ticks":[clock.source_in,clock.source_out],"initial_rate":str(initial),"native_rate":str(mapped.rate),
            "offset_span_error_ticks":str(deviation*TICKS),"serialization_budget_ticks":str(budget*TICKS),
            "native":native,"output_parity":"unverified"}


def visual_clock_candidate(clip,profile):
    """Unit paths unchanged; only explicitly scoped visual directions admitted."""
    if speed_kind(clip) in ("implicit_unit_candidate","explicit_unit_candidate"):
        unit_clip_clock(clip,TICKS)
        return None
    return affine_candidate(clip,profile)


def validate_static_retimed_effects(layer):
    # Filmora retimed property clocks have not yet been compared. Native
    # affine layers support explicit clock animation, but we do not infer
    # vendor source-vs-output key semantics for imported animated effects.
    if (layer.get("geometry",{}).get("animation") is not None or layer.get("color_animation") is not None
            or any(stage.get("animation") is not None for stage in layer.get("clip_optics",[]))):
        raise ValueError("Animated retimed clip property clocks require a qualified mapping")

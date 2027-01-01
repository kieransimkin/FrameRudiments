"""Deterministic output-time keyframe envelopes for compositor properties.

No implicit DSP or motion synthesis: samples are pure functions of timestamp.
DanceRudiments motion and StemLab recordings remain independent drivers.
"""

import bisect
import math
import re
from dataclasses import dataclass
from fractions import Fraction

from .interpolation import hermite


def validate_envelope(config, *, minimum=0, maximum=1):
    if not isinstance(config, dict) or set(config) != {"keys"}:
        raise ValueError("Keyframe envelope needs only keys")
    keys = config["keys"]
    if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
        raise ValueError("Keyframe envelope needs 1..128 points")
    times = []
    result = []
    for item in keys:
        if (
            not isinstance(item, dict)
            or set(item) - {"time", "value", "ease"}
            or not {"time", "value"} <= set(item)
        ):
            raise ValueError("Keyframe needs time and value, optionally ease")
        t, v = item["time"], item["value"]
        if type(t) not in (int, float) or not math.isfinite(t) or t < 0:
            raise ValueError("Keyframe time must be finite nonnegative seconds")
        if type(v) not in (int, float) or not math.isfinite(v) or not minimum <= v <= maximum:
            raise ValueError(f"Keyframe value must be between {minimum:g} and {maximum:g}")
        if times and t <= times[-1]:
            raise ValueError("Keyframe times must strictly increase")
        ease = item.get("ease", "linear")
        if ease not in ("linear", "hold", "smoothstep"):
            raise ValueError("Unknown keyframe easing")
        times.append(float(t))
        result.append((float(t), float(v), ease))
    return tuple(result)


def sample_envelope(keys, seconds):
    """Clamp to endpoints; easing applies to the segment's starting key."""
    if not math.isfinite(seconds):
        raise ValueError("Nonfinite keyframe sample time")
    if seconds <= keys[0][0]:
        return keys[0][1]
    if seconds >= keys[-1][0]:
        return keys[-1][1]
    index = bisect.bisect_right([key[0] for key in keys], seconds) - 1
    a, b = keys[index], keys[index + 1]
    u = (seconds - a[0]) / (b[0] - a[0])
    if a[2] == "hold":
        u = 0
    elif a[2] == "smoothstep":
        u = u * u * (3 - 2 * u)
    return a[1] + u * (b[1] - a[1])


def exact_rational(raw,label,*,numerator_limit=10**24,denominator_limit=10**18):
    # Bound user-controlled integer lengths and reject nonfinite values.
    if type(raw) not in (int, float, str) or (type(raw) is float and not math.isfinite(raw)):
        raise ValueError(f"{label} needs a finite rational")
    text = str(raw)
    if len(text) > 64:
        raise ValueError(f"{label} exceeds rational precision budget")
    # Avoid unbounded Fraction exponent expansion. Decimal text from an editor
    # is represented exactly; fractions with bounded integral terms are valid.
    if "e" in text.lower():
        exp = re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)[eE]([+-]?[0-9]{1,2})", text)
        if exp is None or abs(int(exp.group(1))) > 18:
            raise ValueError(f"{label} exceeds rational exponent budget")
    try:
        value = Fraction(text)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"{label} needs a finite rational") from exc
    if abs(value.numerator)>numerator_limit or value.denominator>denominator_limit:
        raise ValueError(f"{label} exceeds rational precision budget")
    return value


@dataclass(frozen=True)
class ExactKey:
    time: Fraction
    value: Fraction
    ease: str
    in_tangent: Fraction | None
    out_tangent: Fraction | None


@dataclass(frozen=True)
class ExactEnvelope:
    keys: tuple[ExactKey, ...]
    times: tuple[Fraction, ...]

    @classmethod
    def from_spec(cls, spec, *, minimum, maximum):
        if not isinstance(spec, dict) or set(spec) != {"keys"}:
            raise ValueError("Exact envelope needs only keys")
        keys = spec["keys"]
        if not isinstance(keys, list) or not 1 <= len(keys) <= 128:
            raise ValueError("Exact envelope needs 1..128 points")
        result = []
        for row in keys:
            if (not isinstance(row, dict) or set(row) - {"time", "value", "ease", "in_tangent", "out_tangent"}
                    or not {"time", "value"} <= set(row)):
                raise ValueError("Exact key needs time, value and optional interpolation/tangents")
            t, v = (exact_rational(row[k], f"key {k}") for k in ("time", "value"))
            if not 0 <= t <= 86400 or not minimum <= v <= maximum:
                raise ValueError("Exact key time or value outside bounds")
            if result and t <= result[-1].time:
                raise ValueError("Exact key times must strictly increase")
            ease = row.get("ease", "linear")
            if ease not in ("linear", "hold", "smoothstep", "hermite"):
                raise ValueError("Unknown exact key interpolation")
            tangents = tuple(exact_rational(row[k], k) if k in row else None
                             for k in ("in_tangent", "out_tangent"))
            if any(x is not None and abs(x) > 10**8 for x in tangents):
                raise ValueError("Exact key tangent outside bounds")
            result.append(ExactKey(t, v, ease, *tangents))
        if result[0].in_tangent is not None or result[-1].out_tangent is not None:
            raise ValueError("Endpoint tangents outside the keyed interval are unsupported")
        # The Bezier control hull is a conservative exact bound on Hermite
        # segment values. Never silently clamp or discard an authored tangent.
        for a, b in zip(result, result[1:]):
            if a.ease == "hermite":
                if a.out_tangent is None or b.in_tangent is None:
                    raise ValueError("Hermite segment requires outgoing and incoming tangents")
                duration = b.time - a.time
                controls = (a.value + a.out_tangent * duration / 3,
                            b.value - b.in_tangent * duration / 3)
                if any(not minimum <= v <= maximum for v in controls):
                    raise ValueError("Hermite control hull exceeds property bounds")
            elif a.out_tangent is not None or b.in_tangent is not None:
                raise ValueError("Non-Hermite segment must not specify tangents")
        return cls(tuple(result), tuple(k.time for k in result))

    def sample(self,time,*,side="right"):
        if side not in ("left","right"):
            raise ValueError("Unknown exact envelope sampling side")
        if not isinstance(time, Fraction):
            raise ValueError("Exact envelope sampling requires a rational time")
        if time <= self.times[0]:
            return self.keys[0].value
        if time > self.times[-1] or (side=="right" and time==self.times[-1]):
            return self.keys[-1].value
        i=(bisect.bisect_left(self.times,time) if side=="left" else bisect.bisect_right(self.times,time))-1
        a, b = self.keys[i], self.keys[i + 1]
        width = b.time - a.time
        u = (time - a.time) / width
        if a.ease == "hold":
            return a.value
        if a.ease == "hermite":
            return hermite(a.value, b.value, a.out_tangent * width, b.in_tangent * width, u)
        if a.ease == "smoothstep":
            u = u * u * (3 - 2 * u)
        return a.value + u * (b.value - a.value)

    def integral_from_zero(self,time):
        """Exact area of the authored envelope on [0,time] with held endpoints."""
        if not isinstance(time,Fraction) or time<0:
            raise ValueError("Exact envelope integral requires nonnegative rational time")
        total=min(time,self.times[0])*self.keys[0].value
        if time<=self.times[0]:
            return total
        for a,b in zip(self.keys,self.keys[1:]):
            width=b.time-a.time
            u=min(Fraction(1),(time-a.time)/width)
            if u<=0:
                break
            if a.ease=="hold":
                area=a.value*u
            elif a.ease=="linear":
                area=a.value*u+(b.value-a.value)*u*u/2
            elif a.ease=="smoothstep":
                area=a.value*u+(b.value-a.value)*(u**3-u**4/2)
            else:
                # Integrals of the four cubic Hermite basis polynomials.
                area=(a.value*(u**4/2-u**3+u)
                      + b.value*(-u**4/2+u**3)
                      + a.out_tangent*width*(u**4/4-2*u**3/3+u**2/2)
                      + b.in_tangent*width*(u**4/4-u**3/3))
            total+=width*area
            if time<=b.time:
                return total
        return total+(time-self.times[-1])*self.keys[-1].value

    def document(self):
        return {"keys": [{"time": str(k.time), "value": str(k.value), "ease": k.ease,
                          **({"in_tangent": str(k.in_tangent)} if k.in_tangent is not None else {}),
                          **({"out_tangent": str(k.out_tangent)} if k.out_tangent is not None else {})}
                         for k in self.keys]}


CLIP_CLOCKS = ("clip", "source", "timeline", "beat")


def clip_animation_time(clock, clip_clock, source_time, ctx):
    """Shared exact time basis for native source-clip property animation."""
    if clock == "source":
        return source_time
    if clock == "clip":
        return clip_clock.clip_time_at_source(source_time)
    if clock == "timeline":
        return clip_clock.clip_time_at_source(source_time) + clip_clock.begin
    if clock == "beat":
        return exact_rational(ctx.beat, "native beat position")
    raise ValueError("Unknown native clip animation clock")

def clip_animation_side(clock,clip_clock,ctx):
    """Preserve the approaching side when traversing exact held keys."""
    side=getattr(ctx,"timeline_side","right")
    if clock=="source":
        return clip_clock.source_side(side)
    if clock in ("clip","timeline"):
        return side
    return "right"  # Programme beat remains forward through nested scenes.


@dataclass(frozen=True)
class CubicBezierEnvelope:
    """Piecewise monotone cubic time easing with rational authored controls."""
    segments: tuple
    times: tuple[Fraction,...]

    @classmethod
    def from_spec(cls,spec,*,minimum,maximum):
        if not isinstance(spec,dict) or set(spec)!={"segments"} or not isinstance(spec["segments"],list) or not 1<=len(spec["segments"])<=128:
            raise ValueError("Bezier envelope needs bounded segments")
        segments=[]
        for row in spec["segments"]:
            if not isinstance(row,dict) or set(row)!={"start","end","from","to","control"}:
                raise ValueError("Invalid Bezier envelope segment")
            a,b,v0,v1=(exact_rational(row[k],k) for k in ("start","end","from","to"))
            controls=row["control"]
            if not isinstance(controls,list) or len(controls)!=4:
                raise ValueError("Bezier envelope requires four controls")
            x1,y1,x2,y2=(exact_rational(v,"Bezier control") for v in controls)
            if not 0<=a<b<=86400 or not minimum<=v0<=maximum or not minimum<=v1<=maximum or not 0<=x1<=x2<=1 or not 0<=y1<=1 or not 0<=y2<=1:
                raise ValueError("Bezier time, value or controls outside bounds")
            if segments and (segments[-1][1]!=a or segments[-1][3]!=v0):
                raise ValueError("Bezier segments must be contiguous in time and value")
            segments.append((a,b,v0,v1,x1,y1,x2,y2))
        return cls(tuple(segments),(segments[0][0],*(seg[1] for seg in segments)))

    def sample(self,time,*,side="right"):
        if not isinstance(time,Fraction) or side not in ("left","right"):
            raise ValueError("Bezier sampling requires rational time and valid side")
        if time<=self.times[0]:
            return self.segments[0][2]
        if time>=self.times[-1]:
            return self.segments[-1][3]
        i=bisect.bisect_right(self.times,time)-1
        a,b,v0,v1,x1,y1,x2,y2=self.segments[i]
        if time==a:
            return v0
        u=(time-a)/(b-a)
        return v0+(v1-v0)*cubic_bezier_ease(u,x1,y1,x2,y2)


def cubic_bezier_ease(u,x1,y1,x2,y2):
    """Shared monotone-time Bezier inversion; y controls may overshoot.

    Callers validate their authored range and time controls. Fraction inputs
    retain the exact deterministic precision used by native envelopes.
    """
    if u<=0 or u>=1:
        return u
    def cubic(t,p,q):
        return 3*(1-t)**2*t*p+3*(1-t)*t*t*q+t**3
    low,high=Fraction(0),Fraction(1)
    for _ in range(48):
        mid=(low+high)/2
        if cubic(mid,x1,x2)<u:
            low=mid
        else:
            high=mid
    return cubic((low+high)/2,y1,y2)

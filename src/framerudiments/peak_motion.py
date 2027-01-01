"""Beat-clock peak signals over authored events or genuine DanceRudiments samples."""
from bisect import bisect_left,bisect_right
from fractions import Fraction
from functools import lru_cache
import math

from .io import fields,number
from .musical_timing import unit_value,PIPS_PER_BEAT


def _beats(value):
    unit,amount=unit_value(value)
    if unit!="beats":
        raise ValueError("Peak timing requires beats, ticks or pips")
    return amount


def _duration(config,key,default):
    result=_beats(config.get(key,default))
    if not 0<=result<=8:
        raise ValueError("Peak envelope duration must be in [0,8] beats")
    return result


def _response(age,hold,release):
    if age<0:
        return 0.
    if age<=hold:
        return 1.
    if release and age<hold+release:
        u=float((age-hold)/release)
        return 1-u*u*(3-2*u)
    return 0.


class PeakEnvelope:
    """Explicit pre-authored musical peak times, not inferred audio onset detection."""
    dimensions=("peak",)

    def __init__(self,config,clock):
        fields(config,{"kind","events","hold","release","repeat_clock"},"peak envelope")
        self.clock=clock
        self.scope=config.get("repeat_clock","continuous")
        if self.scope not in ("source","continuous"):
            raise ValueError("Peak envelope repeat_clock must be source or continuous")
        rows=config.get("events")
        if not isinstance(rows,list) or not 1<=len(rows)<=32768:
            raise ValueError("Peak envelope needs 1..32768 explicit peak events")
        events=[]
        for row in rows:
            fields(row,{"at","strength"},"peak event")
            time=_beats(row["at"])
            strength=number(row.get("strength",1),"peak strength",minimum=0,maximum=1)
            if events and time<=events[-1][0]:
                raise ValueError("Peak events must be strictly increasing")
            events.append((time,strength))
        self.events=tuple(events)
        self.times=tuple(t for t,_ in events)
        self.hold=_duration(config,"hold",{"pips":0})
        self.release=_duration(config,"release",{"beats":"1/4"})
        self.files=[]
        self.evidence={"kind":"authored-musical-peaks","clock":self.scope,"events":len(events),
                       "hold_beats":str(self.hold),"release_beats":str(self.release)}

    def values(self,source_seconds,continuous_beat=None):
        beat=(self.clock.beat_at_exact(source_seconds) if self.scope=="source" or continuous_beat is None
              else Fraction(str(continuous_beat)))
        index=bisect_right(self.times,beat)
        first=bisect_left(self.times,beat-self.hold-self.release)
        # Always include an event exactly at the selected peak when durations are zero.
        if self.hold+self.release==0:
            first=max(0,index-1)
        strength=max((v*_response(beat-t,self.hold,self.release) for t,v in self.events[first:index]),default=0.)
        return (2*strength-1,)


class MotionPeaks:
    """Causal peak detection on the existing native pip lattice, no frame-rate dependence."""
    dimensions=("peak",)

    def __init__(self,config,base,clock):
        from .motion import Motion
        fields(config,{"kind","motion","axis","polarity","threshold","hold","release"},"motion peaks")
        child=config.get("motion")
        if not isinstance(child,dict) or child.get("kind") not in ("named","table","recording"):
            raise ValueError("Motion peaks require native named, table or recording motion")
        self.motion=Motion(child,base,clock)
        dims=self.motion.value_dimensions
        axis=config.get("axis",0)
        if isinstance(axis,str):
            if axis not in dims:
                raise ValueError("Unknown native peak motion axis")
            axis=dims.index(axis)
        if type(axis) is not int or not 0<=axis<len(dims):
            raise ValueError("Unknown native peak motion axis")
        self.axis=axis
        self.polarity=config.get("polarity","positive")
        if self.polarity not in ("positive","negative","absolute"):
            raise ValueError("Unknown peak polarity")
        self.threshold=number(config.get("threshold",.1),"peak threshold",minimum=0,maximum=1)
        self.hold=_duration(config,"hold",{"pips":0})
        self.release=_duration(config,"release",{"beats":"1/4"})
        self.clock=clock
        self.files=self.motion.files
        self.evidence={"kind":"native-pip-peaks","motion":self.motion.evidence,"axis":dims[axis],
                       "polarity":self.polarity,"threshold":self.threshold,
                       "hold_beats":str(self.hold),"release_beats":str(self.release),
                       "confirmation_latency":"one native pip after peak/plateau"}

    @lru_cache(maxsize=8192)
    def _value(self,pip):
        child=self.motion
        if child.recording is not None:
            recording=child.recording
            if not recording.start_pip<=pip<recording.start_pip+recording.sample_count:
                return None
            value=recording.sample(pip)[self.axis]
        elif child.kind=="table":
            row=child.samples[pip%len(child.samples)]
            value=(tuple(row)+(0.,0.))[:3][self.axis]
        else:
            value=child._named(pip)[self.axis]
        if self.polarity=="absolute":
            return abs(value)
        return value if self.polarity=="positive" else -value

    @lru_cache(maxsize=4096)
    def _peak(self,confirm):
        # Peak must precede its confirmation pip. A flat run is accepted only
        # when a genuine preceding ascent was observed, not for a constant axis.
        p=self._value(confirm-1)
        right=self._value(confirm)
        if p is None or right is None or p<self.threshold or p<=right:
            return 0.
        for j in range(confirm-2,confirm-2-256,-1):
            left=self._value(j)
            if left is None or left>p:
                return 0.
            if left<p:
                return p
        return 0.

    def values(self,source_seconds,continuous_beat=None):
        child=self.motion
        if child.recording is not None:
            r=child.recording
            pos=(Fraction(str(source_seconds))-Fraction(str(r.beat_zero_seconds)))*Fraction(str(r.bpm))*PIPS_PER_BEAT/60
            if not r.start_pip<=pos<r.start_pip+r.sample_count:
                if child.config.get("outside","error")=="neutral":
                    return (-1.,)
                raise ValueError("Source time outside peak recording")
            pips_per_beat=Fraction(PIPS_PER_BEAT)
        else:
            beat=self.clock.beat_at_exact(source_seconds)
            if child.config.get("repeat_clock","continuous")=="continuous" and continuous_beat is not None:
                beat=Fraction(str(continuous_beat))
            rate=Fraction(str(child.rate))
            pos=((beat-Fraction(str(child.origin)))*rate+Fraction(str(child.phase)))*PIPS_PER_BEAT
            pips_per_beat=PIPS_PER_BEAT*rate
        horizon=(self.hold+self.release)*pips_per_beat
        if horizon>4096:
            raise ValueError("Native peak lookback exceeds 4096 pips")
        # The event is confirmed only on falling edge, and its envelope starts
        # at that confirmation instant. A random seek requires no prior state.
        newest=math.floor(pos)
        oldest=math.ceil(pos-horizon)
        if horizon==0:
            oldest=newest
        level=max((self._peak(p)*_response((pos-p)/pips_per_beat,self.hold,self.release)
                   for p in range(oldest,newest+1)),default=0.)
        return (2*max(0.,min(1.,level))-1,)

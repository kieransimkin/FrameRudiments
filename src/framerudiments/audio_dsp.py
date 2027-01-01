"""Stateful, bounded native audio processors for the PCM effect graph.

Canonical double-precision sample recurrence is shared by portable and NumPy
mixes; state never resets at a block boundary. Only the graph node output is
rounded to integer PCM units. Independent channels except linked dynamics.
"""
from array import array
from fractions import Fraction
import math

from .keyframes import exact_rational
from .musical_timing import unit_value

FILTERS = {"lowpass", "highpass", "bandpass", "notch", "peaking_eq", "low_shelf", "high_shelf"}
DSP_KINDS = FILTERS | {"delay", "compressor", "gain_db", "modulated_delay", "modulation", "expander", "limiter", "channel_map", "pitch_shift", "declick", "sidechain_duck"}
MAX_STATE_BYTES = 64 * 1024**2
PCM = 2**31


def _number(raw, label, lower, upper):
    v = exact_rational(raw, label, denominator_limit=1_000_000)
    if not lower <= v <= upper:
        raise ValueError(f"Audio DSP {label} outside bounds")
    return v


def _duration(spec, beat, rate, label, *, maximum):
    if isinstance(spec, dict) and set(spec) == {"samples"}:
        n = spec["samples"]
        if type(n) is not int or not 1 <= n <= maximum*rate:
            raise ValueError(f"Audio DSP {label} samples outside bounds")
        return {"samples": n}, Fraction(n, rate)
    unit, amount = unit_value(spec)
    if unit == "beats":
        if beat is None:
            raise ValueError(f"Audio DSP {label} needs explicit beat clock")
        seconds = amount * 60 / beat[0]
    elif unit == "seconds":
        seconds = amount
    else:
        raise ValueError("Audio DSP time does not use a video frame clock")
    if not Fraction(1, rate) <= seconds <= maximum:
        raise ValueError(f"Audio DSP {label} duration outside bounds")
    return {unit: str(amount)}, seconds


def _round(value, headroom):
    if not math.isfinite(value) or abs(value) > headroom:
        raise ValueError("Audio graph exceeds internal headroom")
    rounded = math.floor(abs(value)+.5)
    return -rounded if value < 0 else rounded


class Biquad:
    """Direct form II transposed, persistent per-channel state."""
    state_bytes = 32

    def __init__(self, coeff, channels):
        self.coeff = coeff
        self.z1 = [0.] * channels
        self.z2 = [0.] * channels
        self.channels = channels

    def process(self, data, headroom):
        b0, b1, b2, a1, a2 = self.coeff
        out = []
        for i, sample in enumerate(data):
            ch = i % self.channels
            y = b0*sample + self.z1[ch]
            self.z1[ch] = b1*sample - a1*y + self.z2[ch]
            self.z2[ch] = b2*sample - a2*y
            out.append(_round(y, headroom))
        return out


def _biquad(kind, freq, shape, db, rate):
    # Standard second-order digital filters, normalized a0.
    w = 2*math.pi*float(freq)/rate
    c, s = math.cos(w), math.sin(w)
    alpha = s/(2*float(shape))
    a0, a1, a2 = 1+alpha, -2*c, 1-alpha
    if kind == "lowpass":
        b0 = b2 = (1-c)/2
        b1 = 1-c
    elif kind == "highpass":
        b0 = b2 = (1+c)/2
        b1 = -(1+c)
    elif kind == "bandpass":
        b0, b1, b2 = alpha, 0, -alpha
    elif kind == "notch":
        b0, b1, b2 = 1, -2*c, 1
    elif kind == "peaking_eq":
        a = 10**(float(db)/40)
        b0, b1, b2 = 1+alpha*a, -2*c, 1-alpha*a
        a0, a1, a2 = 1+alpha/a, -2*c, 1-alpha/a
    else:
        a = 10**(float(db)/40)
        # Shelf shape is slope S, bounded to 0.1..1 (monotonic).
        alpha = s/2*math.sqrt((a+1/a)*(1/float(shape)-1)+2)
        beta = 2*math.sqrt(a)*alpha
        if kind == "low_shelf":
            b0 = a*((a+1)-(a-1)*c+beta)
            b1 = 2*a*((a-1)-(a+1)*c)
            b2 = a*((a+1)-(a-1)*c-beta)
            a0, a1, a2 = (a+1)+(a-1)*c+beta, -2*((a-1)+(a+1)*c), (a+1)+(a-1)*c-beta
        else:
            b0 = a*((a+1)+(a-1)*c+beta)
            b1 = -2*a*((a-1)+(a+1)*c)
            b2 = a*((a+1)+(a-1)*c-beta)
            a0, a1, a2 = (a+1)-(a-1)*c+beta, 2*((a-1)-(a+1)*c), (a+1)-(a-1)*c-beta
    coeff = tuple(x/a0 for x in (b0,b1,b2,a1,a2))
    # Strict Schur stability of the normalized real second-order denominator.
    _, _, _, p, q = coeff
    if not all(math.isfinite(x) for x in coeff) or not (abs(q)<1 and 1+p+q>0 and 1-p+q>0):
        raise ValueError("Audio DSP filter coefficients not strictly stable")
    return coeff


class Delay:
    def __init__(self, samples, feedback, channels, selected="all"):
        self.n = samples*channels
        self.channels = channels
        self.feedback = float(feedback)
        self.selected=selected
        self.state_bytes = self.n*8
        self.buffer = None
        self.pos = 0

    def process(self, data, headroom):
        if self.buffer is None:
            self.buffer = array("d", [0.])*self.n
        out = []
        for sample in data:
            old = self.buffer[self.pos]
            value = sample + self.feedback*old
            if not math.isfinite(value) or abs(value) > headroom:
                raise ValueError("Audio graph exceeds internal headroom")
            self.buffer[self.pos] = value
            self.pos = (self.pos+1) % self.n
            ch=(self.pos-1)%self.channels
            out.append(_round(old if self.selected=="all" or ch==("left","right").index(self.selected) else sample, headroom))
        return out
def _fractional_read(buffer,position,frames,channels,ch):
    """Read a fractional ring position without rounding the circular edge."""
    raw=math.floor(position)
    f=position-raw
    lo=raw%frames
    return buffer[lo*channels+ch]*(1-f)+buffer[((lo+1)%frames)*channels+ch]*f



class ModulatedDelay:
    """Fractional ring delay with a continuous sample-clock sinusoidal phase."""
    def __init__(self,delay,depth,period,feedback,channels,stereo_phase):
        self.delay=float(delay)
        self.depth=float(depth)
        self.period=float(period)
        self.feedback=float(feedback)
        self.channels=channels
        self.stereo_phase=stereo_phase
        self.n=math.ceil(self.delay+self.depth)+2
        self.state_bytes=self.n*channels*8
        self.buffer=None
        self.pos=0
        self.phase=0.

    def process(self,data,headroom):
        if self.buffer is None:
            self.buffer=array("d",[0.])*(self.n*self.channels)
        out=[]
        for i in range(0,len(data),self.channels):
            for ch,sample in enumerate(data[i:i+self.channels]):
                angle=math.tau*self.phase+(math.pi if ch and self.stereo_phase else 0)
                position=self.pos-self.delay-self.depth*math.sin(angle)
                prior=_fractional_read(self.buffer,position,self.n,self.channels,ch)
                value=sample+self.feedback*prior
                if not math.isfinite(value) or abs(value)>headroom:
                    raise ValueError("Audio graph exceeds internal headroom")
                self.buffer[self.pos*self.channels+ch]=value
                out.append(_round(prior,headroom))
            self.pos=(self.pos+1)%self.n
            self.phase=(self.phase+1/self.period)%1
        return out

class GranularPitchShift:
    """Causal, time-length preserving dual-window fractional pitch shifting.

    Both heads share the same phase across channels. Crossfade complementary
    Hann windows to cover each head's wrap. Zero semitones bypass exactly.
    Nonzero shifts have bounded grain delay and may colour transients.
    """
    def __init__(self,semitones,window,channels):
        self.ratio=2**(float(semitones)/12)
        self.span=math.ceil(window)
        self.channels=channels
        self.n=self.span+4
        self.state_bytes=0 if self.ratio==1 else self.n*channels*8
        self.buffer=None
        self.pos=0
        self.phase=0.
        self.step=abs(self.ratio-1)/self.span

    def process(self,data,headroom):
        if self.ratio==1:
            return list(data)
        if self.buffer is None:
            self.buffer=array("d",[0.])*(self.n*self.channels)
        out=[]
        for i in range(0,len(data),self.channels):
            frame=data[i:i+self.channels]
            u=self.phase
            v=(u+.5)%1
            weight=(1-math.cos(math.tau*u))/2
            if self.ratio>1:
                d1,d2=2+self.span*(1-u),2+self.span*(1-v)
            else:
                d1,d2=2+self.span*u,2+self.span*v
            for ch,sample in enumerate(frame):
                self.buffer[self.pos*self.channels+ch]=sample
                a=_fractional_read(self.buffer,self.pos-d1,self.n,self.channels,ch)
                b=_fractional_read(self.buffer,self.pos-d2,self.n,self.channels,ch)
                out.append(_round(a*weight+b*(1-weight),headroom))
            self.pos=(self.pos+1)%self.n
            self.phase=(self.phase+self.step)%1
        return out


class CausalDeclick:
    """Zero-lookahead prediction and adaptive isolated-spike suppression."""
    def __init__(self,mult,window,channels):
        self.mult=float(mult)
        self.coeff=1/float(window)
        self.channels=channels
        self.state_bytes=channels*5*8
        self.history=[[0.,0.,0.,0,False] for _ in range(channels)]

    def process(self,data,headroom):
        out=[]
        for i,sample in enumerate(data):
            state=self.history[i%self.channels]
            old,prior,noise,count,suppressed=state
            prediction=2*prior-old
            residual=abs(sample-prediction)
            # Warm the predictor on signal onset. A full-scale, isolated
            # acceleration spike far above recent residual is replaced by
            # the causal prediction; ordinary transients are not guaranteed
            # to be distinguished from every possible click.
            limit=max(PCM/4096,self.mult*noise)
            suppress=count>=3 and not suppressed and residual>limit
            if suppress:
                value=max(-headroom,min(headroom,prediction))
                # Do not let isolated clicks inflate the running baseline.
                noise+=(min(residual,limit)-noise)*self.coeff
            else:
                value=sample
                noise+=(residual-noise)*self.coeff
            rounded=_round(value,headroom)
            state[:]=[prior,rounded,noise,min(count+1,3),suppress]
            out.append(rounded)
        return out



class AmplitudeModulation:
    state_bytes=8

    def __init__(self,mode,period,depth,channels):
        self.mode=mode
        self.period=float(period)
        self.depth=float(depth)
        self.channels=channels
        self.phase=0.

    def process(self,data,headroom):
        out=[]
        for i in range(0,len(data),self.channels):
            wave=math.sin(math.tau*self.phase)
            if self.mode=="tremolo":
                gains=[1-self.depth*(1-wave)/2]*self.channels
            elif self.mode=="ring":
                gains=[1-self.depth+self.depth*wave]*self.channels
            else:
                pan=self.depth*wave
                gains=[1-max(pan,0),1+min(pan,0)]
            out.extend(_round(sample*gain,headroom) for sample,gain in zip(data[i:i+self.channels],gains))
            self.phase=(self.phase+1/self.period)%1
        return out


class ChannelMap:
    state_bytes=0

    def __init__(self,mode):
        self.mode=mode

    def process(self,data,headroom):
        out=[]
        for i in range(0,len(data),2):
            a,b=data[i:i+2]
            if self.mode=="swap":
                values=b,a
            elif self.mode=="left":
                values=a,a
            elif self.mode=="right":
                values=b,b
            else:
                m=_round((a+b)/2,headroom)
                values=m,m
            out.extend(values)
        return out


class DecibelGain:
    state_bytes = 0

    def __init__(self, db):
        self.factor = 10**(float(db)/20)

    def process(self, data, headroom):
        return [_round(x*self.factor,headroom) for x in data]


class Compressor:
    state_bytes = 8

    def __init__(self, threshold_db, ratio, attack, release, rate, channels, mode="compressor"):
        self.threshold = 10**(float(threshold_db)/20)*PCM
        self.mode=mode
        self.exponent = float(ratio)-1 if mode=="expander" else 1/float(ratio)-1
        self.attack = math.exp(-1/(float(attack)*rate))
        self.release = math.exp(-1/(float(release)*rate))
        self.peak = 0.
        self.channels = channels

    def process(self, data, headroom):
        out = []
        for i in range(0, len(data), self.channels):
            frame = data[i:i+self.channels]
            peak = max(abs(x) for x in frame)
            coeff = self.attack if peak > self.peak else self.release
            self.peak = peak + coeff*(self.peak-peak)
            if self.mode=="expander":
                gain=(self.peak/self.threshold)**self.exponent if self.peak<self.threshold else 1.
            elif self.mode=="limiter":
                # Instantaneous linked ceiling, with a smoothed release.
                gain=min(1.,self.threshold/max(peak,self.peak,1.))
            else:
                gain=(self.peak/self.threshold)**self.exponent if self.peak>self.threshold else 1.
            out.extend(_round(x*gain, headroom) for x in frame)
        return out

class SidechainDuck:
    """Two-branch linked dynamics; the detector is never mixed implicitly."""
    state_bytes=8

    def __init__(self,threshold_db,depth,attack,release,rate,channels):
        self.threshold=10**(float(threshold_db)/20)*PCM
        self.depth=float(depth)
        self.attack=math.exp(-1/(float(attack)*rate))
        self.release=math.exp(-1/(float(release)*rate))
        self.channels=channels
        self.gain=1.

    def process(self,data,headroom,detector):
        if len(detector)!=len(data):
            raise ValueError("Sidechain detector must share programme sample grid")
        out=[]
        for i in range(0,len(data),self.channels):
            peak=max(abs(x) for x in detector[i:i+self.channels])
            target=1-self.depth*min(1.,max(0.,(peak-self.threshold)/self.threshold))
            coefficient=self.attack if target<self.gain else self.release
            self.gain=target+coefficient*(self.gain-target)
            out.extend(_round(x*self.gain,headroom) for x in data[i:i+self.channels])
        return out


def compile_dsp(node, rate, channels, beat):
    """Validate & normalize authored static controls; allocate delay lazily."""
    if type(rate) is not int or not 1 <= rate <= 192000 or channels not in (1,2):
        raise ValueError("Audio DSP needs a validated sample rate and channel count")
    kind = node["type"]
    base = {"id", "type", "inputs"}
    if kind in FILTERS:
        shelf = kind in ("low_shelf","high_shelf")
        eq = shelf or kind == "peaking_eq"
        shape_name = "slope" if shelf else "q"
        allowed = base | {"frequency_hz", shape_name} | ({"gain_db"} if eq else set())
        if set(node)-allowed or "frequency_hz" not in node:
            raise ValueError("Unknown audio DSP filter control")
        freq = _number(node["frequency_hz"], "frequency_hz", 1, Fraction(rate,2))
        if freq >= Fraction(rate,2):
            raise ValueError("Audio DSP frequency must be below Nyquist")
        shape = _number(node.get(shape_name, 1 if shelf else "707107/1000000"), shape_name,
                        Fraction(1,10), 1 if shelf else 20)
        db = _number(node.get("gain_db",0), "gain_db", -24, 24)
        normalized = {"frequency_hz":str(freq),shape_name:str(shape)}
        if eq:
            normalized["gain_db"] = str(db)
        proc = Biquad(_biquad(kind,freq,shape,db,rate),channels)
    elif kind == "gain_db":
        if set(node)-base-{"gain_db"}:
            raise ValueError("Unknown audio DSP decibel gain control")
        db = _number(node.get("gain_db",0),"gain_db",-120,24)
        normalized = {"gain_db":str(db)}
        proc = DecibelGain(db)
    elif kind == "delay":
        if set(node)-base-{"duration","feedback","channel"} or "duration" not in node:
            raise ValueError("Unknown audio DSP delay control")
        duration, sec = _duration(node["duration"],beat,rate,"delay",maximum=10)
        samples = sec*rate
        count = (2*samples.numerator+samples.denominator)//(2*samples.denominator)
        feedback = _number(node.get("feedback",0), "feedback", 0, Fraction(19,20))
        selected=node.get("channel","all")
        if selected not in ("all","left","right") or selected!="all" and channels!=2:
            raise ValueError("Audio delay channel routing requires stereo")
        normalized = {"duration":duration,"feedback":str(feedback)}
        if "channel" in node:
            normalized["channel"]=selected
        proc = Delay(count,feedback,channels,selected)
    elif kind=="sidechain_duck":
        if set(node)-base-{"threshold_db","depth","attack","release"}:
            raise ValueError("Unknown sidechain ducking control")
        threshold=_number(node.get("threshold_db",-30),"detector threshold",-80,0)
        depth=_number(node.get("depth","1/2"),"ducking depth",0,1)
        attack,a=_duration(node.get("attack",{"seconds":"1/50"}),beat,rate,"duck attack",maximum=10)
        release,r=_duration(node.get("release",{"seconds":"1/4"}),beat,rate,"duck release",maximum=10)
        normalized={"threshold_db":str(threshold),"depth":str(depth),"attack":attack,"release":release}
        proc=SidechainDuck(threshold,depth,a,r,rate,channels)
    elif kind=="pitch_shift":
        if set(node)-base-{"semitones","window"}:
            raise ValueError("Unknown audio pitch shift controls")
        semitones=_number(node.get("semitones",0),"pitch semitones",-12,12)
        window,seconds=_duration(node.get("window",{"seconds":"1/20"}),beat,rate,"pitch grain window",maximum=Fraction(1,4))
        if seconds*rate<8:
            raise ValueError("Pitch grain window requires at least eight samples")
        normalized={"semitones":str(semitones),"window":window}
        proc=GranularPitchShift(semitones,seconds*rate,channels)
    elif kind=="declick":
        if set(node)-base-{"detection_multiplier","window_samples"}:
            raise ValueError("Unknown declick controls")
        mult=_number(node.get("detection_multiplier",8),"click detection multiplier",2,32)
        window=node.get("window_samples",10)
        if type(window) is not int or not 3<=window<=128:
            raise ValueError("Invalid declick window")
        normalized={"detection_multiplier":str(mult),"window_samples":window}
        proc=CausalDeclick(mult,window,channels)
    elif kind=="modulated_delay":
        if set(node)-base-{"duration","depth","period","feedback","stereo_phase"} or not {"duration","depth","period"}<=set(node):
            raise ValueError("Unknown modulated delay controls")
        duration,d=_duration(node["duration"],beat,rate,"base delay",maximum=1)
        depth,h=_duration(node["depth"],beat,rate,"delay depth",maximum=1)
        period,p=_duration(node["period"],beat,rate,"modulation period",maximum=60)
        if (d-h)*rate<1:
            raise ValueError("Modulated delay minimum must be one sample")
        feedback=_number(node.get("feedback",0),"feedback",0,Fraction(19,20))
        stereo=node.get("stereo_phase",False)
        if type(stereo) is not bool or stereo and channels!=2:
            raise ValueError("Modulated delay phase requires stereo")
        normalized={"duration":duration,"depth":depth,"period":period,"feedback":str(feedback),"stereo_phase":stereo}
        proc=ModulatedDelay(d*rate,h*rate,p*rate,feedback,channels,stereo)
    elif kind=="modulation":
        if set(node)-base-{"mode","period","depth"} or not {"period","mode"}<=set(node):
            raise ValueError("Unknown audio modulation controls")
        mode=node["mode"]
        if mode not in ("tremolo","ring","pan") or mode=="pan" and channels!=2:
            raise ValueError("Unknown modulation mode or stereo requirement")
        period,p=_duration(node["period"],beat,rate,"modulation period",maximum=60)
        depth=_number(node.get("depth",1),"depth",0,1)
        normalized={"mode":mode,"period":period,"depth":str(depth)}
        proc=AmplitudeModulation(mode,p*rate,depth,channels)
    elif kind=="channel_map":
        if set(node)-base-{"mode"} or node.get("mode") not in ("swap","left","right","mono") or channels!=2:
            raise ValueError("Audio channel map requires explicit stereo routing")
        normalized={"mode":node["mode"]}
        proc=ChannelMap(node["mode"])
    else:
        if set(node)-base-{"threshold_db","ratio","attack","release"}:
            raise ValueError("Unknown audio DSP compressor control")
        threshold = _number(node.get("threshold_db",-18), "threshold_db", -80, 0)
        ratio = _number(node.get("ratio",4), "ratio", 1, 20)
        attack, a = _duration(node.get("attack",{"seconds":"1/100"}),beat,rate,"attack",maximum=10)
        release, r = _duration(node.get("release",{"seconds":"1/5"}),beat,rate,"release",maximum=10)
        normalized = {"threshold_db":str(threshold),"ratio":str(ratio),"attack":attack,"release":release}
        proc = Compressor(threshold,ratio,a,r,rate,channels,kind)
    node.update(normalized)
    return proc

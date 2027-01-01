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
DSP_KINDS = FILTERS | {"delay", "compressor", "gain_db"}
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
    def __init__(self, samples, feedback, channels):
        self.n = samples*channels
        self.channels = channels
        self.feedback = float(feedback)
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
            out.append(_round(old, headroom))
        return out


class DecibelGain:
    state_bytes = 0

    def __init__(self, db):
        self.factor = 10**(float(db)/20)

    def process(self, data, headroom):
        return [_round(x*self.factor,headroom) for x in data]


class Compressor:
    state_bytes = 8

    def __init__(self, threshold_db, ratio, attack, release, rate, channels):
        self.threshold = 10**(float(threshold_db)/20)*PCM
        self.exponent = 1/float(ratio)-1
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
            gain = (self.peak/self.threshold)**self.exponent if self.peak > self.threshold else 1.
            out.extend(_round(x*gain, headroom) for x in frame)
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
        if set(node)-base-{"duration","feedback"} or "duration" not in node:
            raise ValueError("Unknown audio DSP delay control")
        duration, sec = _duration(node["duration"],beat,rate,"delay",maximum=10)
        samples = sec*rate
        count = (2*samples.numerator+samples.denominator)//(2*samples.denominator)
        feedback = _number(node.get("feedback",0), "feedback", 0, Fraction(19,20))
        normalized = {"duration":duration,"feedback":str(feedback)}
        proc = Delay(count,feedback,channels)
    else:
        if set(node)-base-{"threshold_db","ratio","attack","release"}:
            raise ValueError("Unknown audio DSP compressor control")
        threshold = _number(node.get("threshold_db",-18), "threshold_db", -80, 0)
        ratio = _number(node.get("ratio",4), "ratio", 1, 20)
        attack, a = _duration(node.get("attack",{"seconds":"1/100"}),beat,rate,"attack",maximum=10)
        release, r = _duration(node.get("release",{"seconds":"1/5"}),beat,rate,"release",maximum=10)
        normalized = {"threshold_db":str(threshold),"ratio":str(ratio),"attack":attack,"release":release}
        proc = Compressor(threshold,ratio,a,r,rate,channels)
    node.update(normalized)
    return proc

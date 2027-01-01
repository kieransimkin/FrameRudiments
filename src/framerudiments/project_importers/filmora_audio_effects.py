"""Explicit Filmora root-clip audio parameter candidate, not vendor parity."""
from fractions import Fraction

from ..audio_effect_graph import SCHEMA
from ..keyframes import exact_rational

from .filmora_audio_transitions import EDGE_PROFILE

PROFILE = "observed-volume-fade-v1"
PROFILES=(PROFILE,EDGE_PROFILE)


def authored_stage(name, params):
    allowed = {"volume":{"VolumeGain"}, "fade":{"FadeInTime","FadeOutTime"}}
    if name not in allowed or not isinstance(params,list) or not 1<=len(params)<=len(allowed[name]):
        raise ValueError("Audio effect has an active or unknown parameter")
    controls={}
    for item in params:
        if (not isinstance(item,dict) or set(item)!={"name","fxParam"}
                or not isinstance(item["name"],str) or item["name"] not in allowed[name]
                or item["name"] in controls):
            raise ValueError("Unknown authored Filmora audio parameter")
        value=item["fxParam"]
        if (not isinstance(value,dict) or set(value)!={"paramType","unValue"}
                or type(value["paramType"]) is not int or value["paramType"]!=2
                or type(value["unValue"]) not in (int,float)):
            raise ValueError("Unknown authored Filmora audio parameter encoding")
        v=exact_rational(value["unValue"],item["name"])
        if not ((-100<=v<=24) if name=="volume" else (0<=v<=120)):
            raise ValueError("Authored Filmora audio parameter outside candidate range")
        controls[item["name"]]=str(v)
    return {"effect":name,"controls":controls}


def native_effect_graph(stages, rate, length):
    """Map ordered controls to native gain dB and exact output-clock envelopes."""
    if not stages:
        return None, []
    nodes,evidence=[],[]
    previous="input"

    def add(kind, **config):
        nonlocal previous
        uid=f"audio-effect-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":[previous],**config})
        previous=uid

    for stage in stages:
        controls=stage["controls"]
        if stage["effect"]=="volume":
            db=controls["VolumeGain"]
            add("gain_db",gain_db=db)
            evidence.append({"parameter":"VolumeGain","db":db,"policy":"linear-amplitude-from-db-not-mute"})
        elif stage["effect"]=="transition-fade":
            a,b=controls["timeline_ticks"]
            pre=controls["field"]=="preTransition"
            add("gain",animation={"clock":"timeline","keys":[
                {"time":str(Fraction(a,10_000_000)),"value":0 if pre else 1},
                {"time":str(Fraction(b,10_000_000)),"value":1 if pre else 0}]})
            evidence.append({"parameter":"audioTransition","field":controls["field"],"timeline_ticks":[a,b],
                "exact_samples":[str(Fraction(t*rate,10_000_000)) for t in (a,b)],
                "payload_sha256":controls["payload_sha256"],"policy":"linear-exact-timeline-half-open"})
        elif stage["effect"]=="fade":
            for param in ("FadeInTime","FadeOutTime"):
                if param not in controls:
                    continue
                duration=Fraction(controls[param])
                samples=duration*rate
                n=(2*samples.numerator+samples.denominator)//(2*samples.denominator)
                if samples and (n<1 or n>=length):
                    raise ValueError("Authored Filmora fade does not fit exact clip sample extent")
                if n:
                    # First/last sample conventions match the native explicit fade policies.
                    points=((0,0),(n,1)) if param=="FadeInTime" else ((length-1-n,1),(length-1,0))
                    add("gain",animation={"clock":"clip","keys":[{"time":str(Fraction(t,rate)),"value":v}
                                                                   for t,v in points]})
                evidence.append({"parameter":param,"seconds":str(duration),"samples":n,
                                 "error_samples":str(Fraction(n)-samples),"policy":"linear-sample-endpoint"})
        else:
            raise ValueError("Unknown native audio effect stage")
    return ({"schema":SCHEMA,"nodes":nodes,"output":previous} if nodes else None),evidence

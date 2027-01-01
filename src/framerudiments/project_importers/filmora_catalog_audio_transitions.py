"""Installed audio joins using explicit native audio DAG branches and envelopes."""
from fractions import Fraction
from hashlib import sha256
import math
from pathlib import Path

from ..audio_effect_graph import AudioEffectGraph, SCHEMA
from ..io import parse_json
from ..keyframes import exact_rational
from .filmora_catalog_assets import _relative_file, _within, MAX_DESCRIPTOR

IDENTITIES = {
    "audio_fade": ("audio/blender/transition-fade", "fade"),
    "audio_transition_xe_constant_gain": ("audio/blender/transition-xe-constant-gain", "constant-gain"),
    "audio_transition_xe_constant_power": ("audio/blender/transition-xe-constant-power", "constant-power"),
    "audio_transition_xe_exponential_fade": ("audio/blender/transition-xe-exponential-fade", "exponential"),
    "audio_transition_xe_logarithmic_fade": ("audio/blender/transition-xe-logarithmic-fade", "logarithmic"),
    "mixer": ("audio/blender/simple-mix", "sum"),
}


def inspect_audio_transition(folder,name):
    try:
        identity,curve=IDENTITIES[name]
        path=_relative_file(Path(folder),"description.json",{".json"})
        if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=path.read_bytes()
        doc=parse_json(raw.decode("utf-8-sig"))
        if doc.get("type")!="audio_transition" or doc.get("unique_name")!=identity:
            return None
        return {"kind":"audio-transition-graph","identity":identity,
                "descriptor_sha256":sha256(raw).hexdigest(),"curve":curve}
    except (KeyError,OSError,ValueError,TypeError,AttributeError):
        return None


def transition_graph(row,*,install_root,rate,channels,bpm=None,start_beat=0,duration_beats=None,duration_seconds=None):
    recipe=row["audio_transition_recipe"]
    if inspect_audio_transition(_within(install_root,row["location"]),row["name"])!=recipe:
        raise ValueError("Installed audio transition descriptor changed since catalogue audit")
    if type(rate) is not int or not 8000<=rate<=192000 or type(channels) is not int or channels not in (1,2):
        raise ValueError("Audio transition needs mono/stereo and a bounded sample rate")
    curve=recipe["curve"]
    spec={"schema":SCHEMA,"inputs":["clip:a","clip:b"],"nodes":[],"output":"join"}
    if curve=="sum":
        spec["nodes"]=[{"id":"join","type":"sum","inputs":["clip:a","clip:b"]}]
    else:
        if duration_beats is not None and (bpm is None or duration_seconds is not None):
            raise ValueError("Audio transition beats require BPM and no seconds override")
        if bpm is not None:
            tempo=exact_rational(bpm,"audio transition BPM")
            if not 1<=tempo<=1000:
                raise ValueError("Invalid comparison BPM")
            spec["beat_clock"]={"bpm":str(tempo),"zero_sample":0}
        if bpm is not None and duration_seconds is None:
            clock="beats"
            start=exact_rational(start_beat,"audio transition start beat")
            length=exact_rational(duration_beats if duration_beats is not None else 2,"audio transition duration")
        else:
            if exact_rational(start_beat,"audio transition start beat")!=0:
                raise ValueError("Nonzero beat origin requires beat-timed duration")
            clock="timeline"
            start=Fraction(0)
            length=exact_rational(duration_seconds if duration_seconds is not None else 1,"audio transition duration")
        if start<0 or length<=0 or start+length>86400:
            raise ValueError("Invalid audio transition window")

        def fade(u):
            if curve in ("constant-gain","fade"):
                return u
            if curve=="constant-power":
                return math.sin(math.pi*u/2)
            if curve=="exponential":
                return math.expm1(4*u)/math.expm1(4)
            if curve=="logarithmic":
                return math.log1p(math.expm1(4)*u)/4
            raise ValueError("Unknown audio transition curve")

        # Exact rational endpoint gains, piecewise-linear native approximation
        # of the independent analytic curves, sampled on the existing clock.
        divisions=1 if curve in ("constant-gain","fade") else 64
        def keys(reverse=False):
            rows=[]
            for i in range(divisions+1):
                u=(divisions-i if reverse else i)/divisions
                v=Fraction(round(fade(u)*1_000_000),1_000_000)
                rows.append({"time":str(start+length*Fraction(i,divisions)),"value":str(v)})
            return rows

        if curve=="fade":
            # Independent edge fade-in; the graph exposes only the affected clip.
            spec["inputs"]=["clip:a"]
            spec["nodes"]=[{"id":"join","type":"gain","inputs":["clip:a"],"animation":{"clock":clock,"keys":keys()}}]
        elif curve=="constant-gain":
            spec["nodes"]=[{"id":"join","type":"crossfade","inputs":["clip:a","clip:b"],
                            "animation":{"clock":clock,"keys":keys()}}]
        else:
            spec["nodes"]=[
                {"id":"outgoing","type":"gain","inputs":["clip:a"],"animation":{"clock":clock,"keys":keys(True)}},
                {"id":"incoming","type":"gain","inputs":["clip:b"],"animation":{"clock":clock,"keys":keys()}},
                {"id":"join","type":"sum","inputs":["outgoing","incoming"]},
            ]
    AudioEffectGraph(spec,channels,master=True,rate=rate)
    return spec

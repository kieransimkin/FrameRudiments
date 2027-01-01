"""Bounded, causal PCM graph-output ports for visual control inputs.

Capture happens in the original continuous audio graph execution, not by
replaying stateful effects or retaining a second WAV. Values are integer PCM
units, aggregated over exact programme sample intervals.
"""
from fractions import Fraction
from math import isqrt
from .audio_effect_graph import HEADROOM
from .io import fields

PORT_RATE=120
MAX_PORT_CELLS=1_000_000
SCHEMA="framerudiments.audio-graph-visual.v1"


def declarations(plan):
    result=[]
    for clip in plan["clips"]:
        for node in clip.get("effect_graph",{}).get("visual_outputs",[]):
            result.append(("clip",clip["id"],node))
    for node in plan.get("effect_graph",{}).get("visual_outputs",[]):
        result.append(("master",None,node))
    if result and (plan["sample_rate"]<PORT_RATE or len(result)>32 or bin_count(plan)*len(result)>MAX_PORT_CELLS):
        raise ValueError("Audio graph visual output budget exceeded")
    return result


def bin_count(plan):
    return (plan["sample_count"]-1)*PORT_RATE//plan["sample_rate"]+1


def boundary(index,rate):
    return (index*rate+PORT_RATE-1)//PORT_RATE


class VisualCapture:
    def __init__(self,plan):
        self.plan=plan
        self.rate=plan["sample_rate"]
        self.count=bin_count(plan)
        self.channels=plan["channels"]
        self.data={key:([0]*self.count,[0]*self.count) for key in declarations(plan)}

    def sink(self,scope,clip=None):
        if not self.data:
            return None
        def consume(node,first,values,numpy):
            sums,peaks=self.data[(scope,clip,node)]
            samples=values.ravel().tolist() if numpy is not None else values
            frames=len(samples)//self.channels
            pos=first
            while pos<first+frames:
                i=pos*PORT_RATE//self.rate
                stop=min(first+frames,boundary(i+1,self.rate))
                chunk=samples[(pos-first)*self.channels:(stop-first)*self.channels]
                sums[i]+=sum(int(v)*int(v) for v in chunk)
                peaks[i]=max(peaks[i],max(map(abs,chunk),default=0))
                pos=stop
        return consume

    def document(self):
        rows=[]
        for (scope,clip,node),(sums,peaks) in self.data.items():
            rms=[isqrt(total//((min(boundary(i+1,self.rate),self.plan["sample_count"])-boundary(i,self.rate))*self.channels))
                 for i,total in enumerate(sums)]
            rows.append({"scope":scope,"clip":clip,"node":node,"rms":rms,"peak":peaks})
        return {"schema":SCHEMA,"bins_per_second":PORT_RATE,"ports":rows}


def validate_ports(receipt,plan):
    keys=declarations(plan)
    data=receipt.get("visual_outputs")
    if not keys and data is None:
        return {}
    if (not isinstance(data,dict) or set(data)!={"schema","bins_per_second","ports"}
            or data["schema"]!=SCHEMA or data["bins_per_second"]!=PORT_RATE
            or not isinstance(data["ports"],list) or len(data["ports"])!=len(keys)):
        raise ValueError("Audio graph visual output receipt mismatch")
    out={}
    for expected,row in zip(keys,data["ports"]):
        if (not isinstance(row,dict) or set(row)!={"scope","clip","node","rms","peak"}
                or (row["scope"],row["clip"],row["node"])!=expected):
            raise ValueError("Audio graph visual output identity mismatch")
        for axis in ("rms","peak"):
            if (not isinstance(row[axis],list) or len(row[axis])!=bin_count(plan)
                    or any(type(v) is not int or not 0<=v<=HEADROOM for v in row[axis])):
                raise ValueError("Audio graph visual output sample extent mismatch")
        if any(r>p for r,p in zip(row["rms"],row["peak"])):
            raise ValueError("Audio graph visual output RMS exceeds peak")
        out[expected]=row
    return out


def motion_key(config):
    fields(config,{"kind","scope","clip","node"},"audio graph motion")
    scope,clip,node=config.get("scope"),config.get("clip"),config.get("node")
    if (config.get("kind")!="audio-graph" or scope not in ("master","clip") or (scope=="master" and clip is not None)
            or (scope=="clip" and (not isinstance(clip,str) or not clip)) or not isinstance(node,str) or not node):
        raise ValueError("Audio graph motion needs a named master or clip node")
    return scope,clip,node


class AudioGraphMotion:
    value_dimensions=("rms","peak")
    kind="audio-graph"
    def __init__(self,config,project):
        key=motion_key(config)
        if key not in getattr(project,"audio_graph_visual_outputs",{}):
            raise ValueError("Audio graph motion names an unexposed audio output")
        self.config=config
        self.project=project
        self.row=project.audio_graph_visual_outputs[key]
        self.files=[]
        self.evidence={"config":config,"mix_manifest":project.audio_mix_ref,"bins_per_second":PORT_RATE,
                       "sampling":"most recent completed programme bin, unity PCM scale"}

    def values_at_context(self,context):
        exact=getattr(context,"programme_audio_time",None)
        if exact is not None:
            return self.values(exact)
        p=self.project
        t=min(Fraction(context.frame,p.fps),p.duration-Fraction(1,p.sample_rate))
        return self.values(Fraction(p.start_sample,p.sample_rate)+t%p.slice_duration)

    def values(self,source_seconds,*,continuous_beat=None):
        # The previous complete bin prevents looking into future audio, even
        # for random-access frames and temporal supersampling.
        i=int(Fraction(source_seconds)*PORT_RATE)-1
        if i<0 or i>=len(self.row["rms"]):
            return (-1.,-1.)
        return tuple(2*min(1.,self.row[axis][i]/2**31)-1 for axis in self.value_dimensions)


class AudioGraphBandsMotion:
    """Ordered approximate filter-band levels from explicit existing graph ports.

    These are causal RMS/peak measurements, not FFT bins or StemLab Fourier
    calibration. Keep them separate from the calibrated spectral renderers.
    """
    kind="audio-graph-bands"
    recording=None

    def __init__(self,config,project):
        fields(config,{"kind","ports"},"audio graph band motion")
        ports=config.get("ports")
        if config.get("kind")!=self.kind or not isinstance(ports,list) or not 1<=len(ports)<=30:
            raise ValueError("Audio band motion needs 1..30 explicit exposed graph ports")
        self.config=config
        self.files=[]
        self.ports=[]
        names=[]
        for port in ports:
            fields(port,{"name","motion","axis"},"audio graph band port")
            name,axis=port.get("name"),port.get("axis","rms")
            if not isinstance(name,str) or not name or name in names or axis not in ("rms","peak"):
                raise ValueError("Audio band motion needs unique named RMS/peak axes")
            names.append(name)
            self.ports.append((AudioGraphMotion(port["motion"],project),0 if axis=="rms" else 1))
        if len({motion_key(m.config) for m,_ in self.ports})!=len(ports):
            raise ValueError("Audio band motion needs distinct graph ports")
        self.value_dimensions=tuple(names)
        self.evidence={"kind":self.kind,"ports":[m.evidence for m,_ in self.ports],
                       "sampling":"causal completed programme bins; not FFT calibration"}

    def values_at_context(self,context):
        return tuple(m.values_at_context(context)[axis] for m,axis in self.ports)

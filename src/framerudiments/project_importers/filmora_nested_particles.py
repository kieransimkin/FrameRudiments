"""Reference image-fragment and path-particle effects from installed metadata."""
import math
from ..effect_graph import EffectGraph
from .filmora_nested_beams import beam_graph
from ..io import number

IDENTITIES={
    "Base Particle Dissolve":("Data/Base Particle Dissolve.conf","304A470F-3E9B-490F-8E4F-6CF9A83E2192"),
    "Particle Emit":("Data/Particle Emit.conf","1126AE85-1A80-8A95-5BBB-4B01C61B0B5A"),
    "Sandstorm Text":("Data/Sandstorm Text.conf","18BA37E8-56EC-648C-33FC-12FEEFE3A151"),
    "Beam Particle Converge":("Data/Beam Particle Converge.conf","930DB036-5B18-42CD-B8BF-FC6747C8CF40"),
    "Beam Particle Dissipate":("Data/Beam Particle Dissipate.conf","1CD27053-C217-4B49-9C64-211BF1641E0F"),
}


def particle_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    beam=name.startswith("Beam ")
    allowed={"budget","seed","fragment_size_px"}|({"path_spec","color"} if beam else {"unit_plate"})
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown particle reference control")
    budget=controls.get("budget",min(1024,int(d.get("uCount",d.get("uAmount",1024)))))
    if type(budget) is not int or not 1<=budget<=4096:
        raise ValueError("Explicit bounded particle budget must be 1..4096")
    if beam:
        if d["uReverse"]!=0:
            raise ValueError("Unverified vendor particle reverse enum")
        built=beam_graph("Beam",d,progress,canvas,{k:controls[k] for k in ("path_spec","color") if k in controls})
        nodes=built["nodes"]
        source=built["output"]
        size=controls.get("fragment_size_px",max(1,d["uRadius"]/3))
        progress=1-progress if name.endswith("Converge") else progress
        wx=0
        wy=-.12
    else:
        if name!="Base Particle Dissolve" and controls.get("unit_plate") is not True:
            raise ValueError("Explicit keyed text/subject plate required for particle emission")
        nodes=[{"id":"a","type":"source"}]
        source="a"
        size=controls.get("fragment_size_px",d["uParticleSize"])
        wx=number(d.get("uWindDirectionX",.25),"wind x",minimum=-2,maximum=2)
        wy=number(d.get("uWindDirectionY",.1),"wind y",minimum=-2,maximum=2)
    nodes.append({"id":"fragments","type":"layer_transition","inputs":[source],
                  "transition_style":"particle_drift","progress":progress,"fragment_size":size,
                  "fragment_budget":budget,"fragment_seed":controls.get("seed",41),
                  "fragment_wind_x":wx,"fragment_wind_y":wy})
    out="fragments"
    if name=="Sandstorm Text" and 0<progress<1:
        nodes.append({"id":"dust-glow","type":"layer_style","inputs":[out],"style_type":"outer_glow",
                      "style_color":"#ffffff","style_blur":d["uEclosion"]/4,
                      "style_strength":.35*math.sin(math.pi*progress)})
        out="dust-glow"
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph

"""Batched native beam/path references from installed descriptor metadata."""
from PIL import ImageColor

from ..effect_graph import EffectGraph
from ..io import number
from ..path_mattes import validate_path_spec


IDENTITIES = {
    "Beam": ("Data/Beam.conf", "4F345BBD-E420-1B6E-26D1-ADD11EF0A2E8"),
    "Beam Sin": ("Data/Beam Sin.conf", "1FA3FB64-25DD-E0CB-E4CD-F57F33EDD08C"),
    "BeamSineWave": ("Data/BeamSineWave.conf", "4C18CF6A-29D7-417B-8549-E619AB9828E6"),
    "Beam Eclosion": ("Data/Beam Eclosion.conf", "C64ECC4D-F39E-77BB-673E-F9B7387C49FD"),
    "VectorTextNeonLight": ("Data/VectorTextNeonLight.conf", "DD4FF364-5D14-404D-B633-65F97D357A4A"),
}
CONTOUR = {"Beam Eclosion", "VectorTextNeonLight"}


def beam_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    if not isinstance(controls,dict):
        raise ValueError("Beam controls must be an object")
    nodes=[{"id":"a","type":"source"}]
    def add(kind, inputs, **config):
        uid=f"beam-{len(nodes)}"
        nodes.append({"id":uid,"type":kind,"inputs":inputs,**config})
        return uid

    if name in CONTOUR:
        if set(controls)-{"color"}:
            raise ValueError("Unknown native beam contour control")
        if name=="Beam Eclosion":
            color=controls.get("color")
            if color is None:
                raise ValueError("Explicit color required for Beam Eclosion reference")
            out=add("layer_style",["a"],style_type="outer_glow",style_output="effect",
                    style_color=color,style_blur=number(d["uEclosion"],"glow",minimum=0,maximum=128),
                    style_strength=number(d["Intensity"],"strength",minimum=0,maximum=1))
        else:
            if controls:
                raise ValueError("VectorTextNeonLight uses observed palette")
            core=add("layer_style",["a"],style_type="outline",style_output="effect",
                     style_color=f'#{int(d["NeonLightForeColor"]):06x}',
                     style_width=number(d["NeonLightRadius"],"radius",minimum=0,maximum=64))
            halo=add("layer_style",["a"],style_type="outer_glow",style_output="effect",
                     style_color=f'#{int(d["NeonLightBackColor"]):06x}',
                     style_blur=number(d["NeonLightEclosion"],"glow",minimum=0,maximum=128))
            out=add("composite",[halo,core],mode="over")
    else:
        allowed={"path_spec","color","wave_cycles","wave_amplitude_px","wave_phase_turns","end"}
        if set(controls)-allowed:
            raise ValueError("Unknown beam path control")
        path=controls.get("path_spec")
        if path is None:
            raise ValueError("Explicit path_spec required for native beam reference")
        validate_path_spec(path)
        if path["closed"]:
            raise ValueError("Installed beam comparison requires an explicit open path")
        color=controls.get("color",f'#{int(d["color"]):06x}' if "color" in d else None)
        if not isinstance(color,str) or len(ImageColor.getrgb(color))!=3:
            raise ValueError("Explicit opaque color required for beam reference")
        if name=="Beam Sin" and "wave_cycles" not in controls:
            raise ValueError("Explicit wave_cycles required; vendor uSinW units are unverified")
        amplitude=controls.get("wave_amplitude_px", d["uSinRadius"]*min(canvas) if name=="Beam Sin"
                               else d.get("amplitude",0))
        cycles=controls.get("wave_cycles",d.get("frequence",3))
        phase=controls.get("wave_phase_turns",progress if name!="Beam" else 0)
        end=controls.get("end",d.get("uShowRatio",1)*d["uSectionLength"])
        field=add("procedural_field",["a"],field_type="constant",field_output="color",
                  field_alpha_source="opaque",field_palette=[
                      {"id":"a","position":0,"color":color},{"id":"b","position":1,"color":color}])
        out=add("optical",[field],optic="path_trim_stroke",optic_amount=1,optic_path_spec=path,
                optic_path_stroke_width=2*d["uRadius"],optic_path_trim_end=end,
                optic_path_taper_start=d["uZoomStartNode"],optic_path_taper_end=d["uZoomEndNode"],
                optic_path_alpha_start=d["uAlphaStartNode"],optic_path_alpha_end=d["uAlphaEndNode"],
                optic_path_wave_amplitude=amplitude,optic_path_wave_cycles=cycles,optic_path_wave_phase=phase)
    graph={"nodes":nodes,"output":out}
    EffectGraph(graph)
    return graph

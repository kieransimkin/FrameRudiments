"""Native authored paths for pose strokes and textured/noise beams."""
from ..effect_graph import EffectGraph
from ..io import number
from .filmora_nested_beams import beam_graph

IDENTITIES={
    "HumanPosGraffiti":("Data/HumanPosGraffiti.conf","264AA662-B4AA-4EC2-83CD-86902C2A113A"),
    "HumanPosTrail":("Data/HumanPosTrail.conf","DA3BB4EE-B146-413E-BD85-4531E3548F42"),
    "Beam Noise":("Data/Beam Noise.conf","00548362-3BED-739D-B780-CE3AA818DC47"),
    "Beam Texture":("Data/Beam Texture.conf","C8056D1D-4C0C-4664-9E70-3A37DD619930"),
}


def path_effect_graph(name,d,progress,canvas,controls):
    controls={} if controls is None else controls
    allowed={"path_spec","stroke_width_px"}
    if name!="Beam Texture":
        allowed.add("color")
    if name=="Beam Noise":
        allowed.add("seed")
    if not isinstance(controls,dict) or set(controls)-allowed:
        raise ValueError("Unknown native path effect control")
    if "path_spec" not in controls:
        raise ValueError("Explicit path_spec required; no pose or vector-path inference")
    if name.startswith("HumanPos"):
        if name=="HumanPosGraffiti":
            if "stroke_width_px" not in controls:
                raise ValueError("Explicit base stroke_width_px required for pose width proportion")
            width=controls["stroke_width_px"]*d["Line_Width_Prop"]
            if d["Offset_X"]!=0 or d["Offset_Y"]!=0:
                raise ValueError("Vendor pose offsets require explicit authored path")
            color=controls.get("color",f'#{int(d["Color"]):06x}')
        else:
            if "color" not in controls:
                raise ValueError("Explicit color required for selected pose history trail")
            width=controls.get("stroke_width_px",d["Line_Width"]*min(canvas))
            color=controls["color"]
            if d["Rotate_X"]!=0:
                raise ValueError("Vendor 3D pose tilt requires explicit already projected path")
        # The actual path is authored from local observed joint/track data;
        # do not interpret vendor leftOrRight or invent a pose detector.
        b={"uRadius":number(width,"stroke width",minimum=0,maximum=128)/2,
           "uZoomStartNode":1,"uZoomEndNode":1,"uAlphaStartNode":1,
           "uAlphaEndNode":1,"uShowRatio":1,"uSectionLength":1}
        return beam_graph("Beam",b,progress,canvas,{"path_spec":controls["path_spec"],"color":color})
    defaults=dict(d)
    if name=="Beam Noise":
        if "stroke_width_px" not in controls:
            raise ValueError("Explicit native stroke_width_px required; vendor radius exceeds native bound")
        defaults["uRadius"]=number(controls["stroke_width_px"],"stroke width",minimum=0,maximum=128)/2
        color=controls.get("color",f'#{int(d["color"]):06x}')
        graph=beam_graph("Beam",defaults,progress,canvas,{"path_spec":controls["path_spec"],"color":color})
        original=graph["output"]
        graph["nodes"].extend([
            {"id":"noise","type":"procedural_field","inputs":["a"],"field_type":"fbm",
             "field_scale":[max(2,min(canvas)/16)]*2,"field_octaves":3,
             "field_seed":controls.get("seed",0),"field_output":"grayscale","field_alpha_source":"opaque"},
            {"id":"noisy-beam","type":"matte","inputs":[original,"noise"],"matte_channel":"luminance"},
        ])
        graph["output"]="noisy-beam"
    else:
        if controls.get("color") is not None or "seed" in controls:
            raise ValueError("Textured beam uses the explicit texture plate, not invented colour")
        if "stroke_width_px" in controls:
            defaults["uRadius"]=number(controls["stroke_width_px"],"stroke width",minimum=0,maximum=128)/2
        graph=beam_graph("Beam",defaults,progress,canvas,{"path_spec":controls["path_spec"],"color":"white"})
        # Replace the generated colour field with a caller-supplied texture
        # plate at the same graph address. No external asset is opened.
        stroke=graph["nodes"][2]
        stroke["inputs"]=["texture"]
        graph["nodes"]=[{"id":"texture","type":"source"},stroke]
    EffectGraph(graph)
    return graph

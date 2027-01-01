import json

import numpy as np
import pytest
from PIL import Image,ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.depth_path import projected_segments
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_3d import IDENTITIES

WORLD={"points":[[-4,0,10],[4,0,-10]],"camera":{},"near":1,"far":41}
DEFAULTS={"uRadius":15,"uZoomStartNode":1,"uZoomEndNode":0,"uAlphaStartNode":.5,
          "uAlphaEndNode":1,"uSectionLength":1,"uPointCount":400,"uShowRatio":1,
          "isAdaptiveAntialiasing":0,"UseDepthTex":1}


def graph():
    return EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"depth","type":"source"},
        {"id":"beam","type":"optical","inputs":["a","depth"],"optic":"depth_path_stroke",
         "optic_world_path_spec":WORLD,"optic_amount":1,"optic_path_stroke_width":6}],"output":"beam"})


def test_perspective_correct_depth_occlusion_and_trim():
    # Camera-space depths 10 and 30: at screen midpoint the distance is
    # harmonic mean 15, not arithmetic mean 20.
    seg,pairs=projected_segments((128,96),WORLD,0,1)
    assert pairs[0]==pytest.approx((.1,1/30))
    _,half=projected_segments((128,96),WORLD,0,.5)
    assert half[0][1]==pytest.approx(1/15)
    a=Image.new("RGBA",(128,96),(20,200,255,180))
    depth=Image.new("RGBA",a.size,(102,102,102,255)) # 17 camera units
    g=graph()
    xmid=int(sum(p[0] for p in seg[0])/2)
    out=g.render({"a":a,"depth":depth})
    assert out.getpixel((xmid,48))[3]==180
    assert out.getpixel((int(seg[0][1][0]-2),48))[3]==0
    assert g.render({"a":a,"depth":Image.new("RGBA",a.size,"black")}).getchannel("A").getbbox() is None
    visible=g.render({"a":a,"depth":Image.new("RGBA",a.size,"white")})
    assert np.count_nonzero(np.asarray(visible.getchannel("A")))>np.count_nonzero(np.asarray(out.getchannel("A")))
    assert g.render({"a":a,"depth":depth},parameter_values={("beam","optic_mix"):0}).tobytes()==a.tobytes()
    for bad in ((255,0,255,255),(0,0,0,128)):
        with pytest.raises(ValueError,match="opaque grayscale"):
            g.render({"a":a,"depth":Image.new("RGBA",a.size,bad)})
    with pytest.raises(ValueError,match="calibrated"):
        projected_segments(a.size,dict(WORLD,far=25),0,1)


def test_actual_depth_beam_descriptor(tmp_path):
    rel,guid=IDENTITIES["Beam 3D"]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter/Beam 3D"/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS.items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]=="Beam 3D")
    assert row["native_status"]=="requires-local-nested-descriptor"
    with pytest.raises(ValueError,match="Explicit world_points"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    a=Image.new("RGBA",(128,96),"black")
    d=Image.new("RGBA",a.size,"white")
    ImageDraw.Draw(d).rectangle((40,0,75,95),fill="black")
    controls={"world_points":[[-4,0,0],[4,0,0]],"color":"cyan","depth_near":1,"depth_far":40}
    g=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,progress=1,visual_controls=controls))
    out=g.render({"a":a,"source-depth":d})
    assert out.getbbox() and out.getpixel((60,48))[3]==0
    assert max(out.getpixel((x,48))[3] for x in range(20,40))>0
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)


def test_depth_path_starts_new_alpha_lineage():
    a=Image.new("RGBA",(128,96),"cyan")
    depth=Image.new("RGBA",a.size,"black")
    spec={"nodes":[{"id":"a","type":"source"},{"id":"depth","type":"source"},{"id":"mask","type":"source"},
        {"id":"beam","type":"optical","inputs":["a","depth"],"optic":"depth_path_stroke",
         "optic_world_path_spec":WORLD,"optic_amount":1},
        {"id":"result","type":"matte","inputs":["beam","mask"],"alpha_source":"original"}],"output":"result"}
    g=EffectGraph(spec)
    assert g.render({"a":a,"depth":depth,"mask":Image.new("RGBA",a.size,"white")}).getchannel("A").getbbox() is None

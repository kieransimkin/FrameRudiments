from copy import deepcopy
import json

import numpy as np
from PIL import Image,ImageDraw
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_spatial import (render_spatial_warp_with_alpha,validate_spatial,
    spatial_capabilities)
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_catalog_services import CORNER_IDENTITIES


def image():
    a=Image.new("RGBA",(100,80),(0,0,255,0))
    ImageDraw.Draw(a).rectangle((15,15,84,64),fill=(255,0,0,255))
    return a


def test_corner_pin_exact_identity_and_integer_translation():
    a=image()
    alpha=a.getchannel("A")
    base={"warp_type":"corner_pin"}
    out,lineage=render_spatial_warp_with_alpha(a,base,original_alpha=alpha)
    assert out.tobytes()==a.tobytes() and lineage.tobytes()==alpha.tobytes()
    cfg=dict(base,warp_top_left=[.1,.125],warp_top_right=[1.1,.125],
             warp_bottom_left=[.1,1.125],warp_bottom_right=[1.1,1.125])
    moved,warped_alpha=render_spatial_warp_with_alpha(a,cfg,original_alpha=alpha)
    assert moved.getchannel("A").getbbox()==(25,25,95,75)
    assert warped_alpha.tobytes()==moved.getchannel("A").tobytes()
    assert not np.asarray(moved)[...,2].any()
    assert not spatial_capabilities(cfg)["gpu_native"]


def test_perspective_quad_tiling_and_mirror():
    a=Image.new("RGBA",(100,80),"red")
    cfg={"warp_type":"corner_pin","warp_top_left":[.1,.2],"warp_top_right":[.8,.1],
         "warp_bottom_right":[.9,.85],"warp_bottom_left":[.2,.9]}
    saved=deepcopy(cfg)
    outputs=[render_spatial_warp_with_alpha(a,cfg,original_alpha=a.getchannel("A"),tile_rows=rows) for rows in (1,7,48)]
    assert len({out.tobytes() for out,_ in outputs})==1
    assert len({alpha.tobytes() for _,alpha in outputs})==1
    assert outputs[0][0].getpixel((0,0))[3]==0
    assert outputs[0][0].getpixel((50,40))==(255,0,0,255)
    assert cfg==saved
    mirrored={"warp_type":"corner_pin","warp_top_left":[1,0],"warp_top_right":[0,0],
              "warp_bottom_right":[0,1],"warp_bottom_left":[1,1]}
    a=Image.new("RGBA",(100,80),"red")
    ImageDraw.Draw(a).rectangle((0,0,29,79),fill="blue")
    out,_=render_spatial_warp_with_alpha(a,mirrored)
    assert out.tobytes()==a.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes()


@pytest.mark.parametrize("controls",[
    {"warp_top_left":[1,1]},
    {"warp_top_right":[0,0]},
    {"warp_bottom_right":[.1,.1]},
    {"warp_bottom_right":[1,0]},
])
def test_bad_quad_fails_closed(controls):
    with pytest.raises(ValueError,match="convex"):
        validate_spatial({"warp_type":"corner_pin",**controls})


def test_installed_corner_pin_and_native_control_seek(tmp_path):
    kind,name=next(iter(CORNER_IDENTITIES))
    rel,identity=CORNER_IDENTITIES[(kind,name)]
    path=tmp_path/BUILTIN_GROUPS[kind]/name/rel
    path.parent.mkdir(parents=True)
    defaults={"left_upx":0,"left_upy":0,"right_upx":1,"right_upy":0,
              "left_downx":0,"left_downy":1,"right_downx":1,"right_downy":1}
    path.write_text(json.dumps({"unique_name":identity,"params":[{"name":k,"default_value":v} for k,v in defaults.items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-service-descriptor"
    assert row["service_recipe"]["comparison_scope"]=="projective-corner-pin"
    a=Image.new("RGBA",(100,80),"red")
    graph=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,
        visual_controls={"left_upx":.1,"left_upy":.1,"right_upx":.9,"right_upy":.1}))
    saved=deepcopy(graph.nodes["pin"].config)
    output=[]
    for x in (.1,.3,.1):
        with graph.render({"a":a},parameter_values={("pin","warp_top_left.x"):x}) as out:
            output.append(out.tobytes())
    assert output[0]!=output[1] and output[0]==output[2] and graph.nodes["pin"].config==saved
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)

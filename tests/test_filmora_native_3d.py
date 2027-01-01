import json

import numpy as np
import pytest
from PIL import Image,ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_spatial import render_spatial_warp_with_alpha,spatial_capabilities
from framerudiments.plane_projection import project_plane
from framerudiments.stereo_optics import stereo_render
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph,BUILTIN_GROUPS
from framerudiments.project_importers.filmora_nested_3d import IDENTITIES
from framerudiments.project_importers.filmora_catalog_services import STEREO_IDENTITIES

DEFAULTS=json.loads(r'''{"AR2D_Sticker":{"Rotate_X":0,"Rotate_Y":0,"Rotate_Z":0,"Position_X":0,"Position_Y":0,"Position_Z":0,"Scale":1,"modelType":0},"Beam 3D Logo":{"uRadius":15,"uZoomStartNode":1,"uZoomEndNode":0,"uAlphaStartNode":0.5,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":400,"uShowRatio":1,"isAdaptiveAntialiasing":0},"Nle3DTransform":{"fieldView":45,"cameraFromX":0,"cameraFromY":0,"cameraFromZ":20,"cameraToX":0,"cameraToY":0,"cameraToZ":0,"top_left_x":0,"top_left_y":0,"top_right_x":0,"top_right_y":0,"bottom_left_x":0,"bottom_left_y":0,"bottom_right_x":0,"bottom_right_y":0,"translate_x":0,"translate_y":0,"translate_z":0,"scale_x":1,"scale_y":1,"scale_z":1,"rotate_x":0,"rotate_y":0,"rotate_z":0}}''')


def plate():
    a=Image.new("RGBA",(128,96))
    ImageDraw.Draw(a).rectangle((30,20,98,76),fill="orange")
    ImageDraw.Draw(a).rectangle((40,30,70,50),fill=(0,80,255,150))
    return a


def test_calibrated_camera_projection_identity_and_depth():
    a=plate()
    assert np.allclose(project_plane(a.size,{}),[[0,0],[1,0],[1,1],[0,1]])
    cfg={"warp_type":"plane_project"}
    assert render_spatial_warp_with_alpha(a,cfg)[0].tobytes()==a.tobytes()
    o,alpha=render_spatial_warp_with_alpha(a,dict(cfg,plane_rotate_y=32,plane_translate_z=-4),
                                          original_alpha=a.getchannel("A"))
    assert o.tobytes()!=a.tobytes() and o.getbbox()
    assert np.max(np.abs(np.asarray(o.getchannel("A")).astype(int)-np.asarray(alpha).astype(int)))<=1
    assert not spatial_capabilities(cfg)["gpu_native"]
    with pytest.raises(ValueError,match="distinct"):
        render_spatial_warp_with_alpha(a,dict(cfg,plane_eye_z=0))
    with pytest.raises(ValueError,match="near plane"):
        render_spatial_warp_with_alpha(a,dict(cfg,plane_translate_z=30))


def test_stereo_alpha_and_eyes():
    a=Image.new("RGBA",(64,48),(240,120,5,255))
    b=Image.new("RGBA",a.size,(1,60,220,255))
    out=stereo_render(a,b,"stereo_anaglyph")
    assert out.getpixel((20,20))==(240,60,220,255)
    assert stereo_render(a,b,"stereo_anaglyph",swap=True).getpixel((20,20))==(1,120,5,255)
    assert stereo_render(a,b,"stereo_anaglyph",mix=0).tobytes()==a.tobytes()
    out=stereo_render(a,b,"stereo_side_by_side")
    assert out.getpixel((10,20))==a.getpixel((10,20)) and out.getpixel((50,20))==b.getpixel((50,20))
    assert stereo_render(a,b,"stereo_side_by_side",fit=True).getpixel((10,0))[3]==0
    hidden=Image.new("RGBA",a.size,(255,255,255,0))
    assert stereo_render(hidden,b,"stereo_anaglyph").getpixel((20,20))==(0,60,220,255)
    assert stereo_render(a,b,"stereo_anaglyph",shift=10).getpixel((0,20))!=(240,60,220,255)


@pytest.mark.parametrize("name",sorted(set(IDENTITIES)&set(DEFAULTS)))
def test_installed_3d_reference(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-perspective-plane-or-world-path-reference"
    controls={"plane_rotate_y":35} if name=="Nle3DTransform" else (
        {"screen_plane":True,"plane_rotate_y":25} if name=="AR2D_Sticker" else
        {"world_points":[[-3,-2,0],[0,2,2],[3,-2,0]],"color":"#44ddff"})
    a=plate()
    sources={"a":a}
    if name=="AR2D_Sticker":
        sources["a"]=Image.new("RGBA",a.size,"#111111")
        sources["sticker"]=a
    g=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    with g.render(sources) as out:
        assert out.getbbox() and out.tobytes()!=sources["a"].tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)


def test_installed_stereo_descriptor(tmp_path):
    kind,name="service-effect","Stereoscopic"
    rel,identity=STEREO_IDENTITIES[kind,name]
    file=tmp_path/BUILTIN_GROUPS[kind]/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"unique_name":identity,"params":[
        {"name":"Convergence","default_value":0},{"name":"AutoScale","default_value":0},
        {"name":"SwapEyes","default_value":0}]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(r for r in report["entries"] if r["name"]==name)
    assert row["native_status"]=="requires-local-service-descriptor"
    with pytest.raises(ValueError,match="Explicit native stereo mode"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    g=EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"mode":"side_by_side"}))
    a,b=Image.new("RGBA",(64,48),"red"),Image.new("RGBA",(64,48),"blue")
    out=g.render({"a":a,"b":b})
    assert out.getpixel((10,20))==(255,0,0,255) and out.getpixel((50,20))==(0,0,255,255)

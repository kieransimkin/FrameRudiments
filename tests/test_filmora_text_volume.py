import json

import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_text_volume import IDENTITIES

DEFAULTS={
    "LogoShadowEdgeGrid":{"AnimationType":0,"duration":1.5,"AnimationExitType":0,"duration_exit":0},
    "VectorText3DWhiteMode":{"albedo":16777215,"AnimationType":0,"AnimationExitType":0,"ShatterPieces":0,
        "enable_image_albedo":0,"enable_image_metalness":0,"enable_image_normal":0,"enable_image_roughness":0},
}


def controls(name):
    c={"unit_plate":True,"color":"#27caff","edge_width_px":3}
    if name.endswith("EdgeGrid"):
        c.update(grid_px=8,grid_line_px=2)
    if name!="TextEdgeGrid":
        c.update(extrusion_px=12,extrusion_angle=35)
    if name in ("3DTextEdgeBeam","TextVolumeShineEdgeGrid"):
        c["glow_px"]=3
    if name=="VectorText3DWhiteMode":
        c.update(bevel_px=3,vector_plate=True)
    return c


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_actual_route_and_native_relief(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    doc={"GUID":guid,"NAME":name,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS.get(name,{}).items()]}
    if name.endswith("EdgeGrid"):
        doc["OPENGL_TYPE"]="EdgeGrid"
    elif name=="VectorText3DWhiteMode":
        doc.update(OPENGL_TYPE="VectorText3D",NEED_TYPE="VectorPath")
    else:
        doc["OPENGL"]="3DTextEdgeBeam.frag"
    file.write_text(json.dumps(doc))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-explicit-raster-text-relief-component"
    with pytest.raises(ValueError,match="Explicit unit_plate"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    a=Image.new("RGBA",(128,96))
    ImageDraw.Draw(a).rectangle((35,28,75,65),fill="white")
    spec=catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls(name))
    g=EffectGraph(spec)
    out=g.render({"a":a})
    assert out.getbbox()!=a.getbbox()
    assert out.getpixel((0,0))[3]==0 and out.getpixel((55,46))[3]==255
    assert g.render({"a":Image.new("RGBA",a.size)}).getbbox() is None
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls(name))
    doc["NAME"]="Not matching"
    file.write_text(json.dumps(doc))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    assert next(x for x in r["entries"] if x["name"]==name).get("nested_recipe") is None

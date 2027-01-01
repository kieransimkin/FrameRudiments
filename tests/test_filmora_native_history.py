import json
import numpy as np
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.quality_effects import linear_shutter_composite
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_history import IDENTITIES

DEFAULTS=json.loads(r'''{"BackGround Accumulation":{"motion_x":3.5,"motion_y":1,"shadow_x":3,"shadow_y":1,"accum_ratio":0.75,"interval":1,"color":16777215,"mirror":0},"BackGround BurningBase":{"motion_x":-2.883,"motion_y":-2.242,"shadow_x":1.388,"shadow_y":1,"enhance":8.648,"alpha":50,"accum_ratio":0.75,"interval":1,"randomColor":0,"randomShadow":1,"color":16729095,"color1":16559409,"relativeVideoPath":""},"BackGround Queue Accum":{"color":7463174,"color1":255,"color2":14627821,"uEclosion":8,"relativeVideoPath":""},"Beam Accum":{"uRadius":0,"segment":4.8,"uBlend":0.75},"MotionBlur":{}}''')


def plates():
    sources={}
    for age,k in enumerate(("a","history-1","history-2")):
        a=Image.new("RGBA",(96,64))
        x=65-age*22
        ImageDraw.Draw(a).rectangle((x,15,x+10,48),fill=(255,150,40,255))
        sources[k]=a
    return sources


def test_rgba_shutter_preserves_linear_colour_and_coverage():
    red=Image.new("RGBA",(16,12),(255,0,0,255))
    transparent=Image.new("RGBA",red.size,(0,255,255,0))
    out=linear_shutter_composite([red,transparent],[1,1],1)
    assert out.getpixel((0,0))==(255,0,0,128)
    assert linear_shutter_composite([red,transparent],[1,1],0).tobytes()==transparent.tobytes()
    black,white=Image.new("RGBA",red.size,"black"),Image.new("RGBA",red.size,"white")
    out=linear_shutter_composite([black,white],[1,1],1)
    assert out.getpixel((0,0))==(188,188,188,255)
    assert out.tobytes()==linear_shutter_composite([black,white],[1,1],1).tobytes()


def test_history_shutter_native_multi_input_and_identity():
    s=plates()
    g=EffectGraph({"nodes":[*({"id":k,"type":"source"} for k in s),
       {"id":"shutter","type":"optical","optic":"history_shutter","inputs":list(s),"optic_amount":1,
        "optic_history_falloff":0}],"output":"shutter"})
    out=g.render(s)
    assert out.getpixel((70,20))[3]==85 and out.getpixel((48,20))[3]==85
    assert g.render(s,parameter_values={("shutter","optic_amount"):0}).tobytes()==s["a"].tobytes()
    a=g.render(s,parameter_values={("shutter","optic_history_falloff"):4})
    assert a.getpixel((70,20))[3]>a.getpixel((48,20))[3]
    assert np.asarray(out)[...,3].max()==85


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_installed_history_reference(tmp_path,name):
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-explicit-observed-history-reference"
    with pytest.raises(ValueError,match="Explicit history_count"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=(96,64),visual_controls={"history_count":2})
    g=EffectGraph(spec)
    s=plates()
    out=g.render(s)
    assert out.getbbox() and out.tobytes()!=s["a"].tobytes()
    assert out.tobytes()==g.render(s).tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls={"history_count":2})

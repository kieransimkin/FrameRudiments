import json
import numpy as np
import pytest
from PIL import Image,ImageDraw,ImageFilter
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_raster import render_raster_with_alpha
from framerudiments.project_importers.filmora_catalog import (
    _builtin_groups,annotate_native_comparisons,catalog_preview_graph,
)
from framerudiments.project_importers.filmora_nested_compositing import IDENTITIES,utility_graph

DEFAULTS=json.loads(r'''{"BackGround Erode":{"kernelSize":5},"BlendBase":{},"BlendBoom":{"BoomIntensity":1},"BlendLayer":{"BlendAlpha":100,"BlendType":0,"Opacity":100},"Burning_Paper":{"duration":2},"Char Scale":{"scale":1},"Logo Opening Noise":{"duration":1,"LogoAnimationDuration":1},"Logo Ray Scan":{"alpha":80,"gray":0,"duration":1.5,"startPos":0,"linewidth":0.32,"direction":3,"color":16777215}}''')
CONTROLS={"BlendLayer":{"mode":"multiply"},"Char Scale":{"unit_plate":True,"scale":1.4},
          "Logo Ray Scan":{"angle_degrees":0}}


def plate():
    a=Image.new("RGBA",(112,80))
    ImageDraw.Draw(a).rectangle((16,16,96,64),fill=(80,100,135,180))
    ImageDraw.Draw(a).rectangle((40,30,72,50),fill="white")
    return a


def test_erosion_is_exact_alpha_morphology_and_lineage():
    a=plate()
    original=Image.new("L",a.size)
    ImageDraw.Draw(original).rectangle((10,10,100,70),fill=220)
    cfg={"raster_type":"alpha_erode","erode_radius":2}
    out,alpha=render_raster_with_alpha(a,cfg,original_alpha=original)
    assert out.getchannel("A").tobytes()==a.getchannel("A").filter(ImageFilter.MinFilter(5)).tobytes()
    assert alpha.tobytes()==original.filter(ImageFilter.MinFilter(5)).tobytes()
    assert out.getpixel((25,25))==a.getpixel((25,25))
    assert out.getpixel((16,16))==(0,0,0,0)
    assert render_raster_with_alpha(a,dict(cfg,raster_mix=0))[0].tobytes()==a.tobytes()
    assert render_raster_with_alpha(a,dict(cfg,erode_radius=0))[0].tobytes()==a.tobytes()


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_installed_utility(tmp_path,name):
    rel,guid=IDENTITIES[name]
    descriptor=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    descriptor.parent.mkdir(parents=True)
    descriptor.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-matte-composite-or-reveal-reference"
    if name in CONTROLS:
        with pytest.raises(ValueError,match="Explicit"):
            catalog_preview_graph(report,row["key"],install_root=tmp_path)
    a=plate()
    sources={"a":a}
    if name in ("BlendBase","BlendLayer"):
        sources["b"]=Image.new("RGBA",a.size,(190,120,60,180))
    spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=a.size,progress=.5,
                               visual_controls=CONTROLS.get(name))
    with EffectGraph(spec).render(sources) as out:
        assert out.tobytes()!=a.tobytes() and out.size==a.size
    descriptor.write_bytes(descriptor.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=CONTROLS.get(name))


def test_noise_reveal_has_exact_endpoints_and_is_seekable():
    a=plate()
    for name in ("Logo Opening Noise","Burning_Paper"):
        frames=[]
        for p in (0,.25,.75,1,.25):
            g=EffectGraph(utility_graph(name,DEFAULTS[name],p,a.size,{"seed":33}))
            frames.append(g.render({"a":a}))
        empty,full=(frames[0],frames[3]) if name=="Logo Opening Noise" else (frames[3],frames[0])
        assert empty.getbbox() is None and full.tobytes()==a.tobytes()
        assert frames[1].tobytes()==frames[4].tobytes()
        assert frames[1].tobytes()!=frames[2].tobytes()
        assert len(np.unique(np.asarray(frames[1])[...,3]))>2


def test_ray_scan_moves_across_keyed_logo():
    a=Image.new("RGBA",(112,80),(28,28,28,255))
    outputs=[]
    for p in (0,.25,.75,1):
        g=EffectGraph(utility_graph("Logo Ray Scan",DEFAULTS["Logo Ray Scan"],p,a.size,{"angle_degrees":0}))
        outputs.append(g.render({"a":a}))
    assert outputs[0].tobytes()==outputs[3].tobytes()==a.tobytes()
    l1=np.asarray(outputs[1])[40,:,0]
    l2=np.asarray(outputs[2])[40,:,0]
    assert np.argmax(l1)<56<np.argmax(l2)

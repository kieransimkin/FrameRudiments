import json

from PIL import Image,ImageDraw,ImageChops
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_nested import FIELD_IDENTITIES

DEFAULTS = {'Beam Shape Noise': {'uRadius': 20, 'uZoomStartNode': 0, 'uZoomEndNode': 0, 'uAlphaStartNode': 0, 'uAlphaEndNode': 1, 'uEclosion': 54, 'fractalType': 0, 'noiseType': 2, 'invert': 0, 'contrast': 1, 'brightness': 0, 'overflow': 3, 'rotation': 0, 'zoomWidth': 25, 'zoomHeight': 25, 'offsetTurbulence_x': 0, 'offsetTurbulence_y': 0, 'complexity': 5, 'subInfluence': 0.7, 'subScaling': 0.57, 'subRotation': 0, 'subOffset_x': 0, 'subOffset_y': 0, 'centerSubscale': 0, 'evolution': 8, 'cycleEvolution': 0, 'cycle': 1, 'randomSeed': 0, 'roll': 0, 'yaw': 0, 'pitch': 0, 'scale': 1, 'shifting': 0, 'center_x': 0, 'center_y': 0}, 'BGColor': {'color': 0}, 'FractalNoise': {'fractalType': 0, 'noiseType': 2, 'invert': 0, 'contrast': 1, 'brightness': 0, 'overflow': 3, 'rotation': 0, 'zoomWidth': 25, 'zoomHeight': 25, 'offsetTurbulence_x': 0, 'offsetTurbulence_y': 0, 'complexity': 5, 'subInfluence': 0.7, 'subScaling': 0.57, 'subRotation': 0, 'subOffset_x': 0, 'subOffset_y': 0, 'centerSubscale': 0, 'evolution': 0, 'cycleEvolution': 0, 'cycle': 1, 'randomSeed': 0, 'uBoundLeftX': 0, 'uBoundLeftY': 0, 'uBoundRightX': 1, 'uBoundRightY': 1, 'uViewSizeWidth': 548, 'uViewSizeHeight': 308}, 'FXAA': {}, 'progressBar': {'x': 0.05, 'y': 0.85, 'width': 0.9, 'height': 0.1, 'radius': 0.025, 'splitLine': 0.008, 'drawSplitLine': 1, 'fillCol': 16711680, 'fillAlpha': 255, 'bkCol': 0, 'bkAlpha': 128, 'splitLineCol': 16776960, 'splitLineAlpha': 255, 'sectionPoints': '0.0,1.0'}, 'UFT_FractalNoise': {'fractalType': 1, 'invert': 0, 'contrast': 100, 'brightness': 0, 'turbulent_offsetx': 0.5, 'turbulent_offsety': 0.5, 'sub_offsetx': 0.5, 'sub_offsety': 0.5, 'complexity': 6, 'evolution': 0}, 'UFT_NoiseSimplex': {'type': 0, 'size': 100, 'offset_x': 0.5, 'offset_y': 0.5, 'complexity': 1, 'evolution': 0}}

@pytest.mark.parametrize("name",sorted(FIELD_IDENTITIES))
def test_field_comparison(tmp_path,name):
    rel,guid=FIELD_IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(v for v in r["entries"] if v["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-field-and-quality-reference"
    a=Image.new("RGBA",(128,96))
    ImageDraw.Draw(a).polygon([(31,19),(91,35),(76,70),(39,68)],fill="#60c0ff")
    graph=EffectGraph(catalog_preview_graph(r,row["key"],.5,install_root=tmp_path,canvas=a.size))
    with graph.render({"a":a}) as out:
        assert out.size==a.size
        assert out.tobytes()!=a.tobytes()
        if name=="BGColor":
            assert out.getpixel((0,0))==(0,0,0,255)
            assert out.getpixel((60,50))==a.getpixel((60,50))
        elif name=="FXAA":
            from framerudiments.quality_effects import edge_aware_antialias
            assert out.tobytes()==edge_aware_antialias(a,strength=1,radius=.75,threshold=.08).tobytes()
        elif name=="progressBar":
            assert out.getpixel((30,86))==(255,0,0,255)
            assert out.getpixel((100,86))==(0,0,0,128)
            assert out.getpixel((60,50))==a.getpixel((60,50))
        elif "Noise" in name and name!="Beam Shape Noise":
            assert ImageChops.difference(a.getchannel("A"),out.getchannel("A")).getbbox() is None
            assert out.getpixel((60,50))[0]==out.getpixel((60,50))[1]==out.getpixel((60,50))[2]
        with graph.render({"a":a}) as again:
            assert out.tobytes()==again.tobytes()
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)


def test_progress_geometry_and_seek():
    from framerudiments.project_importers.filmora_nested_fields import field_graph
    cfg=DEFAULTS["progressBar"]
    a=Image.new("RGBA",(128,96),"#112233")
    results=[]
    for t in (0,.5,1,.5):
        with EffectGraph(field_graph("progressBar",cfg,t,a.size)).render({"a":a}) as out:
            results.append(out.tobytes())
            assert out.getpixel((20,20))==a.getpixel((20,20))
            if t==1:
                assert out.getpixel((100,86))==(255,0,0,255)
    assert len(set(results))==3 and results[1]==results[3]


def test_4k_progress_one_pixel_is_valid():
    from framerudiments.project_importers.filmora_nested_fields import field_graph
    graph=field_graph("progressBar",DEFAULTS["progressBar"],1.1/(3840*.9),(3840,2160))
    assert EffectGraph(graph).source_ids=={"a"}

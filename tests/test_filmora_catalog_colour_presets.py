import json

import pytest
from PIL import Image,ImageDraw

from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import annotate_native_comparisons,catalog_preview_graph,_builtin_groups
from framerudiments.project_importers.filmora_catalog_colour_presets import FILES,FIXED,VIGNETTE,MAPPED,inspect_colour_preset


def build(tmp_path,name,controls):
    path=tmp_path/"configs/ColorAnd3dLutPreset/default"/name/"Data"/FILES[name]
    path.parent.mkdir(parents=True)
    values={**FIXED,**dict.fromkeys(VIGNETTE,0),**dict.fromkeys(MAPPED,0),**controls}
    def ptype(key):
        return 6 if key=="lut3dPath" else 5 if key.startswith("bEnable") or key in (
            "autoColorInterMinVal","autoColorInterMaxVal") else 3
    entries=[{"name":k,"fxParam":{"paramType":ptype(k),"unValue":v,"valid":True}} for k,v in values.items()]
    path.write_text(json.dumps({"ColorAdjust":json.dumps({"paramList":entries}),"paramValues":{}}))
    return path


@pytest.mark.parametrize("name",sorted(FILES))
def test_native_colour_preset(tmp_path,name):
    controls={"u_temperature":42,"Red_satVal":-50,"u_exposure":19}
    if "Vignette" in name:
        controls={"amount":100 if name.endswith("_7") else -60,"size":70,"feather":50}
    path=build(tmp_path,name,controls)
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=report["entries"][0]
    assert row["native_status"]=="requires-local-colour-preset-descriptor"
    a=Image.new("RGBA",(96,64),(60,70,90,255))
    ImageDraw.Draw(a).rectangle((20,12,74,54),fill=(200,60,20,150))
    with EffectGraph(catalog_preview_graph(report,row["key"],install_root=tmp_path)).render({"a":a}) as out:
        assert out.size==a.size and out.tobytes()!=a.tobytes()
        assert out.getchannel("A").tobytes()==a.getchannel("A").tobytes()
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)


@pytest.mark.parametrize("controls",[{"lut3dPath":"missing.cube"},{"u_temperature":101},{"unknown":1},
                                     {"Red_degreeMaxVal":26},{"roundness":5},{"bEnableColor":0}])
def test_unknown_preset_features_fail_closed(tmp_path,controls):
    name="60_color_Cool"
    path=build(tmp_path,name,controls)
    assert inspect_colour_preset(path.parent.parent,name) is None


def test_black_and_white_uses_full_strength(tmp_path):
    name="60_color_Black&White"
    build(tmp_path,name,{"u_saturation":-100,"u_vibrance":-100})
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    a=Image.new("RGBA",(32,32),"red")
    with EffectGraph(catalog_preview_graph(report,report["entries"][0]["key"],install_root=tmp_path)).render({"a":a}) as out:
        r,g,b,alpha=out.getpixel((0,0))
        assert r==g==b and alpha==255

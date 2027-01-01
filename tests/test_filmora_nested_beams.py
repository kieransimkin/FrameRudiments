import json
import numpy as np
import pytest
from PIL import Image,ImageDraw
from framerudiments.effect_graph import EffectGraph
from framerudiments.path_mattes import trimmed_segments
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_beams import IDENTITIES,CONTOUR

DEFAULTS=json.loads(r'''{"Beam":{"uRadius":15,"uZoomStartNode":1,"uZoomEndNode":0,"uAlphaStartNode":0.5,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":400,"uShowRatio":1,"isAdaptiveAntialiasing":0,"isPreMulAlpha":0,"isUseSubSegmentAlpha":0},"Beam Eclosion":{"uEclosion":32,"uBoundLeftX":0,"uBoundLeftY":0,"uBoundRightX":1,"uBoundRightY":1,"uViewSizeWidth":548,"uViewSizeHeight":308,"Intensity":1},"Beam Sin":{"uRadius":6.36,"uSinRadius":0.04,"uSinW":36.1,"uZoomStartNode":0,"uZoomEndNode":0,"uAlphaStartNode":0,"uAlphaEndNode":1,"uSectionLength":1,"uRatioTime":1,"uPointCount":800},"BeamSineWave":{"frequence":3,"amplitude":15,"phase":0,"range":1,"offsetX":0,"offsetY":0,"color":255,"uRadius":20,"uZoomStartNode":0,"uZoomEndNode":0,"uAlphaStartNode":0,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":1000,"uShowRatio":1,"isAdaptiveAntialiasing":0},"VectorTextNeonLight":{"NeonLightForeColor":1766398,"NeonLightBackColor":13316857,"NeonLightRadius":3,"NeonLightDuration":0.001,"NeonLightEclosion":80,"Extrude":0.1,"duration":1.5,"AnimationType":0,"duration_exit":1.5,"AnimationExitType":0,"segment":10,"threshold":20,"reverse":0,"center_x":0,"center_y":0,"Rotate_X":0,"Rotate_Y":0,"Rotate_Z":0,"Position_X":0,"Position_Y":0,"Position_Z":0,"Scale":1,"CameraPos_x":0,"CameraPos_y":0,"CameraPos_z":2.4,"CameraUp_x":0,"CameraUp_y":1,"CameraUp_z":0}}''')
PATH={"points":[[.12,.5],[.88,.5]],"closed":False}


def test_tapered_path_and_wave_graph():
    a=Image.new("RGBA",(128,96),"red")
    g=EffectGraph({"nodes":[{"id":"a","type":"source"},{"id":"stroke","type":"optical","inputs":["a"],
        "optic":"path_trim_stroke","optic_amount":1,"optic_path_spec":PATH,"optic_path_stroke_width":20,
        "optic_path_taper_start":0,"optic_path_taper_end":0,"optic_path_alpha_start":.2,
        "optic_path_alpha_end":1}],"output":"stroke"})
    base=g.render({"a":a})
    assert base.getpixel((64,48))[3]>100
    assert base.getpixel((19,48))[3]<70
    assert base.getpixel((64,40))[3]>100
    assert base.getpixel((20,40))[3]==0
    waves=[g.render({"a":a},parameter_values={("stroke","optic_path_wave_amplitude"):12,
            ("stroke","optic_path_wave_cycles"):3,("stroke","optic_path_wave_phase"):p})
           for p in (0,.25,0)]
    assert waves[0].tobytes()==waves[2].tobytes()
    assert waves[0].tobytes()!=waves[1].tobytes() and waves[0].tobytes()!=base.tobytes()
    assert g.control_descriptors("stroke")["optic_path_wave_amplitude"]["units"]=="pixels"


def test_trimmed_wave_contiguous_and_timing():
    path={"points":[[.1,.2],[.4,.7],[.8,.4]],"closed":False}
    full=trimmed_segments(path,(200,100),0,1,wave=(5,3,.2))
    assert len(full)>30 and all(a[1]==b[0] for a,b in zip(full,full[1:]))
    partial=trimmed_segments(path,(200,100),0,.5,wave=(5,3,.2))
    assert partial[:-1]==full[:len(partial)-1]
    square={"points":[[.1,.1],[.9,.1],[.9,.9],[.1,.9]],"closed":True}
    ordered=trimmed_segments(square,(100,100),.75,.25,arc_order=True)
    assert ordered[0][1]==ordered[1][0]
    with pytest.raises(ValueError,match="integer cycles"):
        trimmed_segments(square,(100,100),0,1,wave=(2,1.5,0))


@pytest.mark.parametrize("name",sorted(IDENTITIES))
def test_installed_beam_reference(tmp_path,name):
    rel,guid=IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in r["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    assert row["nested_recipe"]["comparison_scope"]=="native-explicit-beam-path-or-alpha-glow-reference"
    a=Image.new("RGBA",(128,96))
    ImageDraw.Draw(a).rectangle((40,30,88,66),fill="white")
    controls=({"color":"#43dcff"} if name=="Beam Eclosion" else {} if name in CONTOUR
              else {"path_spec":PATH,"color":"#43dcff","wave_cycles":3})
    if name not in CONTOUR:
        with pytest.raises(ValueError,match="Explicit path_spec"):
            catalog_preview_graph(r,row["key"],install_root=tmp_path)
    g=EffectGraph(catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=a.size,visual_controls=controls))
    with g.render({"a":a}) as out:
        assert out.getbbox() is not None and out.tobytes()!=a.tobytes()
        assert np.asarray(out)[...,3].max()>0
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,visual_controls=controls)

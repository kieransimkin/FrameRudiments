import json
import math
from fractions import Fraction
from types import SimpleNamespace

import pytest
from PIL import Image,ImageDraw
from framerudiments.audio_effect_graph import AudioEffectGraph
from framerudiments.audio_graph_visual import VisualCapture,validate_ports
from framerudiments.compositor import FrameContext
from framerudiments.rudiment_renderers import RudimentLayer,default_renderers
from framerudiments.effect_graph import EffectGraph
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_audio_visuals import EXPLICIT_GEOMETRY_IDENTITIES
from framerudiments.project_importers.filmora_nested_paths import IDENTITIES

DEFAULTS=json.loads(r'''{"Audio Visualization 26":{"intensity":1,"alpha":50,"scale":1.1,"width":2,"inclination_degree_x":-15,"inclination_degree_z":3,"single_color":1,"color":5614335,"audio_min":0,"audio_max":0.6,"frequency_min":0,"frequency_max":10000,"compress_ratio":0.15,"audio_type":0},"Audio Visualization 29":{"intensity":1.05,"alpha":100,"width":1,"offset_y":-0.5,"single_color":0,"color":255,"dark_enabled":1,"audio_min":0,"audio_max":0.6,"frequency_min":0,"frequency_max":10000,"compress_ratio":0.15,"audio_type":0},"Audio Visualizer Color3":{"color1":16777215,"color2":16777215,"intensity":1.05,"alpha":100,"width":0.005,"offset_y":0,"single_color":1,"color":255,"dark_enabled":1,"audio_min":0,"audio_max":0.6,"frequency_min":0,"frequency_max":10000,"compress_ratio":0.15,"audio_type":0},"Beam Noise":{"uRadius":82,"uZoomStartNode":0,"uZoomEndNode":0,"uAlphaStartNode":0,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":400,"color":5446161},"Beam Texture":{"uRadius":15,"uZoomStartNode":0,"uZoomEndNode":0,"uAlphaStartNode":0,"uAlphaEndNode":1,"uSectionLength":1,"uPointCount":30,"uShowRatio":1,"isAdaptiveAntialiasing":0},"HumanPosGraffiti":{"Line_Width_Prop":1,"Color":16774324,"Offset_X":0,"Offset_Y":0},"HumanPosTrail":{"Rotate_X":0,"Line_Width":0.03,"leftOrRight":0}}''')
PATH={"points":[[.12,.5],[.5,.25],[.88,.5]],"closed":False}


def descriptor(tmp_path,name,identities):
    rel,guid=identities[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    return file,report,next(x for x in report["entries"] if x["name"]==name)


@pytest.mark.parametrize("name",sorted(EXPLICIT_GEOMETRY_IDENTITIES))
def test_explicit_audio_geometry_is_measured(tmp_path,name):
    file,report,row=descriptor(tmp_path,name,EXPLICIT_GEOMETRY_IDENTITIES)
    assert row["native_status"]=="requires-local-audio-visual-descriptor"
    assert row["audio_visual_recipe"]["requested_band_count"] is None
    with pytest.raises(ValueError,match="Explicit layout"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    controls={"layout":"line","display_count":32,"line_width_px":2}
    plan=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=(128,96),
                              sample_rate=8000,audio_channels=1,visual_controls=controls)
    assert plan["requested_band_count"]==32 and len(plan["band_layout"])==plan["rendered_band_count"]<32
    graph=plan["audio_effect_graph"]
    cfg={"clips":[],"channels":1,"sample_count":800,"sample_rate":8000,"effect_graph":graph}
    capture=VisualCapture(cfg)
    g=AudioEffectGraph(graph,1,rate=8000,master=True)
    f=plan["band_layout"][0]["centre_hz"]
    # Synthetic isolated analysis tone, not music.
    samples=[round(.5*2**31*math.sin(2*math.pi*f*j/8000)) for j in range(800)]
    assert g.process(samples,first=0,offset=0,rate=8000,visual_sink=capture.sink("master"))==samples
    outputs=validate_ports({"visual_outputs":capture.document()},cfg)
    project=SimpleNamespace(width=128,height=96,base=tmp_path,clock=None,inputs=[],ref=lambda x:x,
                            audio_graph_visual_outputs=outputs,audio_mix_ref=None)
    def context(n):
        t=Fraction(n,60)
        return FrameContext(n,float(t),float(t),0,None,None,programme_audio_time=str(t))
    layer=RudimentLayer(project,plan["rudiment_layer"],default_renderers(),context)
    with layer.renderer.render(layer.data(context(0))) as silent,layer.renderer.render(layer.data(context(5))) as audible:
        assert silent.getbbox() is None and audible.getbbox() is not None
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)


@pytest.mark.parametrize("name",sorted(set(IDENTITIES) & set(DEFAULTS)))
def test_explicit_pose_and_beam_path(tmp_path,name):
    file,report,row=descriptor(tmp_path,name,IDENTITIES)
    assert row["native_status"]=="requires-local-nested-descriptor"
    with pytest.raises(ValueError,match="Explicit path_spec"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    controls={"path_spec":PATH,"stroke_width_px":12}
    if name=="HumanPosTrail":
        controls["color"]="#24bbdd"
    spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=(128,96),visual_controls=controls)
    g=EffectGraph(spec)
    a=Image.new("RGBA",(128,96),"white")
    if name=="Beam Texture":
        assert g.source_ids=={"texture"}
        ImageDraw.Draw(a).rectangle((0,0,64,95),fill="red")
        sources={"texture":a}
    else:
        sources={"a":a}
    with g.render(sources) as out:
        assert out.getbbox() and out.getpixel((0,0))[3]==0
        assert out.tobytes()!=a.tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)

"""Native subject-matte audio visual comparisons with real graph capture."""
import math
import json
from fractions import Fraction
from types import SimpleNamespace

from PIL import Image,ImageDraw,ImageChops
import pytest
from framerudiments.audio_effect_graph import AudioEffectGraph
from framerudiments.audio_graph_visual import VisualCapture,validate_ports
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_modulation import EffectGraphControls
from framerudiments.compositor import FrameContext
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_catalog_audio_visuals import SUBJECT_IDENTITIES

DEFAULTS = {'Audio Visualization Human Segment Curve 3d': {'alpha': 100, 'scale': 1, 'width': 2, 'intensity': 1, 'inclination_degree_x': -15, 'inclination_degree_z': 20, 'single_color': 0, 'color': 255, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}, 'Audio Visualization Human Segment Halo 2d': {'gap_degree': 2, 'step_num': 60, 'alpha': 100, 'intensity': 1, 'scale': 1, 'offset_x': 0, 'offset_y': 0, 'single_color': 0, 'color': 255, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}, 'Audio Visualization Human Segment Halo 3d': {'alpha': 100, 'gap_degree': 2, 'step_num': 60, 'inclination_degree_x': -10, 'inclination_degree_z': -20, 'scale': 1, 'intensity': 1, 'single_color': 0, 'color': 255, 'direction': 0, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}, 'Audio Visualization Human Segment Pub Style': {'alpha': 100, 'width': 2, 'intensity': 1, 'offset_y': 0, 'single_color': 0, 'color': 255, 'dark_enabled': 1, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}, 'Audio Visualization Human Segment Spectrum 3d': {'alpha': 100, 'gap_degree': 5, 'step_num': 25, 'inclination_degree_x': 0, 'inclination_degree_z': 0, 'scale': 1, 'intensity': 1, 'single_color': 0, 'color': 255, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}, 'Audio Visualization Mask Spectrum': {'alpha': 100, 'step_num': 50, 'use_gradient_color': 0, 'gradient_color': '4,255,10;65280,50;131029,70;16711680,90', 'gradient_color_direction': 0, 'intensity': 1, 'audio_min': 0, 'audio_max': 0.6, 'frequency_min': 0, 'frequency_max': 10000, 'compress_ratio': 0.15, 'audio_type': 0}}

@pytest.mark.parametrize("name",sorted(SUBJECT_IDENTITIES))
def test_subject_graph(tmp_path,name):
    rel,guid=SUBJECT_IDENTITIES[name]
    path=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS[name].items()]}))
    r=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(v for v in r["entries"] if v["name"]==name)
    assert row["native_status"]=="requires-local-audio-visual-descriptor"
    with pytest.raises(ValueError,match="Explicit source matte"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path)
    canvas=(128,96)
    plan=catalog_preview_graph(r,row["key"],install_root=tmp_path,canvas=canvas,source_matte=True,
                               sample_rate=8000,audio_channels=1)
    audio=plan["audio_effect_graph"]
    graph=EffectGraph(plan["effect_graph"])
    assert graph.source_ids=={"a","source-matte"}
    rate=8000
    frames=800
    cfg={"clips":[],"channels":1,"sample_count":frames,"sample_rate":rate,"effect_graph":audio}
    capture=VisualCapture(cfg)
    signal=AudioEffectGraph(audio,1,rate=rate,master=True)
    f=plan["band_layout"][0]["centre_hz"]
    samples=[round(.8*2**31*math.sin(2*math.pi*f*j/rate)) for j in range(frames)]
    assert signal.process(samples,first=0,offset=0,rate=rate,visual_sink=capture.sink("master"))==samples
    project=SimpleNamespace(base=tmp_path,clock=None,inputs=[],audio_mix_ref=None,audio_graph_visual_outputs=validate_ports({"visual_outputs":capture.document()},cfg))
    def context(n):
        t=Fraction(n,60)
        return FrameContext(n,float(t),float(t),0,None,None,programme_audio_time=str(t))
    controls=EffectGraphControls(project,graph,plan["effect_graph_controls"],context)
    start=controls.values(context(0),graph)
    active=controls.values(context(5),graph)
    assert all(v==0 for v in start.values()) and max(active.values())>0
    a=Image.new("RGBA",canvas,"#304050")
    matte=Image.new("RGBA",canvas,"black")
    ImageDraw.Draw(matte).ellipse((35,26,95,70),fill="white")
    src={"a":a,"source-matte":matte}
    with graph.render(src,parameter_values=start) as silent,graph.render(src,parameter_values=active) as audible:
        assert silent.tobytes()==a.tobytes()
        assert ImageChops.difference(audible.convert("RGB"),a.convert("RGB")).getbbox() is not None
        assert audible.getpixel((65,48))==a.getpixel((65,48))
        assert audible.getpixel((0,0))==a.getpixel((0,0))
    moved=Image.new("RGBA",canvas,"black")
    ImageDraw.Draw(moved).ellipse((20,16,80,60),fill="white")
    with graph.render({"a":a,"source-matte":moved},parameter_values=active) as changed,graph.render(src,parameter_values=active) as original:
        assert changed.tobytes()!=original.tobytes()
    with graph.render({"a":a,"source-matte":Image.new("RGBA",canvas,"black")},parameter_values=active) as blank:
        assert blank.tobytes()==a.tobytes()
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(r,row["key"],install_root=tmp_path,source_matte=True)


def test_same_subject_dag_accepts_musical_peak_envelope(tmp_path):
    pytest.importorskip("dancerudiments")
    from framerudiments.timeline import BeatClock
    from framerudiments.project_importers.filmora_subject_audio_graph import subject_contour_graph
    recipe={"defaults":{"audio_max":.6,"intensity":1},"requested_band_count":2}
    plan=subject_contour_graph(recipe,{},[{"port":"lo"},{"port":"hi"}],["#ff0000","#00ff00"],(96,96))
    graph=EffectGraph(plan["effect_graph"])
    project=SimpleNamespace(base=tmp_path,clock=BeatClock(bpm=120),inputs=[])
    peaks={"kind":"peak-envelope","events":[{"at":{"beats":1}}],"release":{"beats":"1/4"}}
    bindings=[dict(row,motion=peaks,axis="peak") for row in plan["effect_graph_controls"]]
    def context(n):
        return FrameContext(n,n/60,n/60,Fraction(n,30),None,None)
    controls=EffectGraphControls(project,graph,bindings,context)
    a=Image.new("RGBA",(96,96),"black")
    matte=Image.new("RGBA",a.size,"black")
    ImageDraw.Draw(matte).ellipse((32,32,64,64),fill="white")
    src={"a":a,"source-matte":matte}
    with graph.render(src,parameter_values=controls.values(context(0),graph)) as initial, \
            graph.render(src,parameter_values=controls.values(context(30),graph)) as peak, \
            graph.render(src,parameter_values=controls.values(context(45),graph)) as after:
        assert initial.tobytes()==after.tobytes()==a.tobytes()
        assert peak.tobytes()!=a.tobytes()

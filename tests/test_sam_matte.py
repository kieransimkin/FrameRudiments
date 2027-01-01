"""SAM routing and lifecycle without optional model downloads or accelerator imports."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import sam_matte
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from framerudiments.tracking_models import verified_model


def graph(**options):
    return dict(nodes=[dict(id="shot", type="source"), dict(id="fx", type="copy", inputs=["shot"]),
                       dict(id="pick", type="sam_matte", inputs=["fx"], **options)], output="pick")


@pytest.fixture
def log(monkeypatch):
    events = []

    class Backend:
        def __init__(self, root, config):
            events.append("init")

        def detect(self, image, text, threshold):
            events.append(("find", text, threshold))
            if text == "missing":
                return None
            return [0., 0., 4., 8.], .9

        def segment(self, image, prompt, last):
            events.append(("step", prompt, last is not None))
            out = Image.new("L", image.size)
            out.paste(255, (0, 0, 4, 8))
            return out

        def close(self):
            events.append("close")

    monkeypatch.setattr(sam_matte, "LocalTracker", Backend)
    return events


def draw(g, index, value=80, **kwargs):
    im = Image.new("RGBA", (8, 8), (value, 80, 80))
    return g.render({"shot": im}, context=SimpleNamespace(frame=index, source_seconds=index / 60), **kwargs)


@pytest.mark.parametrize("settings", [
    {}, {"sam_target": " "}, {"sam_target": False}, {"sam_points": [[.2, .4, 0]]},
    {"sam_points": [[0, 1, True]]}, {"sam_points": [[2, .5, 1]]}, {"sam_points": [1]},
    {"sam_device": "custom"}, {"sam_region": "borders"}, {"sam_reset_frames": [-1]},
    {"sam_threshold": float("nan")}, {"sam_target": "cat", "sam_missing": "ignore"},
])
def test_validation(settings):
    with pytest.raises(ValueError):
        EffectGraph(graph(**settings))


def test_scope_and_lazy_unreachable_nodes(log):
    data = graph(sam_target="dancer")
    data["output"] = "shot"
    with closing(EffectGraph(data)) as g:
        draw(g, 0)
        assert not log
    data["nodes"][1]["sam_target"] = "cat"
    with pytest.raises(ValueError, match="SAM"):
        EffectGraph(data)
    del data["nodes"][1]["sam_target"]
    data["nodes"][2]["inputs"].append("shot")
    with pytest.raises(ValueError, match="one image"):
        EffectGraph(data)


def test_fork_from_intermediate_one_track_any_layer_and_background(log):
    spec = graph(sam_target="red guitar", sam_threshold=.36)
    spec["nodes"] += [
        dict(id="titles", type="source"),
        dict(id="cut", type="matte", inputs=["titles", "pick"]),
        dict(id="elsewhere", type="matte", inputs=["fx", "pick"], invert=True),
        dict(id="result", type="composite", inputs=["cut", "elsewhere"], mode="over"),
    ]
    spec["output"] = "result"
    saved = deepcopy(spec)
    with closing(EffectGraph(spec)) as g:
        a = Image.new("RGBA", (8, 8), "red")
        b = Image.new("RGBA", (8, 8), "blue")
        image = g.render({"shot": a, "titles": b}, context=SimpleNamespace(frame=0))
        assert image.getpixel((2, 3)) == b.getpixel((2, 3))
        assert image.getpixel((6, 3)) == a.getpixel((6, 3))
        assert log == ["init", ("find", "red guitar", .36),
                       ("step", {"input_boxes": [[[0., 0., 4., 8.]]]}, False)]
        assert g.sam_assets["pick"].report()["segmentations"] == 1
        assert saved == spec
    assert log[-1] == "close" and not g.sam_assets


def test_holds_seeks_resets_cuts_and_repeat_frame_edits(log):
    with closing(EffectGraph(graph(sam_target="violin", sam_reset_frames=[3]))) as g:
        for i, value, mode in [(0, 80, "acquired"), (1, 81, "tracked"), (2, 81, "held"),
                               (3, 81, "acquired"), (3, 82, "acquired"), (6, 83, "acquired"),
                               (5, 84, "acquired"), (6, 255, "acquired")]:
            draw(g, i, value)
            assert g.sam_assets["pick"].report()["history"] == mode
        assert g.sam_assets["pick"].report()["detections"] == 6
        assert log.count("init") == 1


def test_point_only_no_detector_and_background_selection(log):
    with closing(EffectGraph(graph(sam_points=[[0, 1, 1], [1, 0, 0]], sam_region="background"))) as g:
        alpha = draw(g, 7).getchannel("A")
        assert alpha.getpixel((1, 3)) == 0 and alpha.getpixel((7, 3)) == 255
        assert log[1][1] == {"input_points": [[[[0, 7], [7, 0]]]], "input_labels": [[[1, 0]]]}
        assert g.sam_assets["pick"].report()["detections"] == 0


def test_absent_targets_do_not_turn_into_full_background(log):
    with closing(EffectGraph(graph(sam_target="missing", sam_region="background"))) as g:
        with pytest.raises(ValueError, match="target missing"):
            draw(g, 0)
    with closing(EffectGraph(graph(sam_target="missing", sam_missing="empty", sam_region="background"))) as g:
        for i in range(2):
            assert not draw(g, i).getbbox()
        assert g.sam_assets["pick"].report()["detections"] == 2


def test_strict_gpu_does_not_load_models(log):
    with closing(EffectGraph(graph(sam_target="face"))) as g:
        with pytest.raises(GPUUnsupported):
            draw(g, 0, gpu_backend=SimpleNamespace(last_dispatch={}), gpu_strict=True)
        assert not log


def test_no_implicit_download_or_unverified_models(tmp_path):
    with pytest.raises(ValueError, match="Missing"):
        verified_model(tmp_path, "sam2.1-hiera-tiny")
    path = tmp_path / "sam2.1-hiera-tiny"
    path.mkdir()
    (path / "config.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Checksum"):
        verified_model(tmp_path, "sam2.1-hiera-tiny")


def test_source_segmentation_uses_original_alpha_and_background(log,tmp_path):
    from framerudiments.source_matte import source_matte
    from framerudiments.video_clip import prepare_source_color
    project=SimpleNamespace(base=tmp_path)
    with Image.new("RGBA",(8,8),(200,50,30,128)) as image:
        for region,sample,absent in (("subject",(2,2),(6,2)),("background",(6,2),(2,2))):
            matte=source_matte(project,{"encoding":"sam","sam_target":"person","sam_region":region},image.size)
            try:
                with prepare_source_color(image,None,None,None,matte=matte) as result:
                    assert result.getpixel(sample)==(200,50,30,128)
                    assert result.getpixel(absent)[3]==0
                    assert matte.report()["history"]=="acquired"
                with prepare_source_color(image,None,None,None,matte=matte) as result:
                    assert result.getpixel(sample)[3]==128
                    assert matte.report()["history"]=="held"
            finally:
                matte.close()
        missing=source_matte(project,{"encoding":"sam","sam_target":"missing","sam_region":"background","sam_missing":"empty"},image.size)
        try:
            with prepare_source_color(image,None,None,None,matte=missing) as result:
                assert not result.getbbox()
        finally:
            missing.close()
        with pytest.raises(ValueError,match="sam_region=background"):
            source_matte(project,{"encoding":"sam","sam_target":"person","invert":True},image.size)


@pytest.mark.parametrize("kind",["image-clip","video-clip","timeline-group"])
def test_native_segmentation_matte_is_chroma_key_like_in_source_chain(log,tmp_path,kind):
    import subprocess
    from framerudiments.encoding import binaries
    from framerudiments.project import Project
    from framerudiments.compositor import Compositor
    from test_native_timeline_group import native_document,still,asset,group
    doc=native_document(tmp_path)
    doc["background"]["colour"]="#0000ff"
    if kind=="image-clip":
        layer=still(tmp_path,"subject",(255,0,0,255),0,80)
    elif kind=="timeline-group":
        layer=group([still(tmp_path,"inside",(255,0,0,255),0,80)],
                    id="subject",timeline_start=0,timeline_end=80,source_in=0,source_out=80)
    else:
        ffmpeg,_=binaries()
        path=tmp_path/"subject.mkv"
        with Image.new("RGB",(32,32),(255,0,0)) as a,Image.new("RGB",(32,32),(240,0,0)) as b:
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s","32x32",
                           "-r","25","-i","pipe:0","-c:v","ffv1","-threads","1",str(path)],
                           input=a.tobytes()+b.tobytes(),check=True,timeout=30)
        layer={"id":"subject","type":"video-clip","asset":asset(path),"ticks_per_second":1000,
               "timeline_start":0,"timeline_end":80,"source_in":0,"source_out":80}
    layer.update(source_matte={"encoding":"sam","sam_target":"person","sam_device":"cpu"},
                 source_style={"style_type":"outline","style_width":1,"style_color":"#00ff00"},
                 source_effect_order=["source_matte","source_style"])
    doc["layers"]=[layer]
    comp=Compositor(Project(doc,tmp_path))
    try:
        assert not log  # model load occurs only when rendering the selected source
        for n in (0,1,0):
            with comp.frame(n)[0] as image:
                assert image.getpixel((2,2))[:3]==((240,0,0) if kind=="video-clip" and n else (255,0,0))
                assert image.getpixel((16,16))[:3]==(0,0,255)
                assert image.getpixel((4,2))[1]>0
            report=comp.frame_reports()["subject"]
            assert report["source_effect_order"]==["source_matte","source_style"]
            if kind=="video-clip":
                assert report["source_matte_tracking"]["history"]==("tracked" if n==1 else "acquired")
        if kind=="video-clip":
            assert len([e for e in log if isinstance(e,tuple) and e[0]=="find"])==2
    finally:
        comp.close()
    assert log[-1]=="close"

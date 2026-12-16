from contextlib import closing
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import validate_detail
from framerudiments.raster_pan import PanCanvas, crop_box, main_footprints, plan_pan, view_origin


def test_retargeted_depths_are_nested_and_view_stops_on_each_target():
    zooms = [1,2,4,8]
    main = main_footprints(zooms, (.5,.5), {"2":[0,1], "3":[1,0], "4":[0,1]})
    assert [(r.x,r.y,r.side) for r in main] == [(0,0,1),(0,.5,.5),(.25,.5,.25),(.25,.625,.125)]
    assert crop_box(main[2],main[1]) == (.5,0,1,.5)
    for z, r in zip(zooms, main):
        assert view_origin(zooms,main,z) == (r.x,r.y)


def test_pan_chooses_nearest_ancestor_and_reuses_same_shifted_intermediate():
    main = main_footprints([1,2,4,8,16,32], (.3763671875,.3078125), {})
    plan = plan_pan(main, (-1,0,0,0))
    assert plan.ancestor == 3  # 8x, not the 16x parent or full image
    assert plan.offsets == ((0,0),(-1,0),(-.5,0))
    assert plan.paths[0][1] == plan.paths[1][1]
    assert plan.paths[0][1] != main[4]
    for path, (x,y) in zip(plan.paths, plan.offsets[1:]):
        assert path[0] == main[3]
        assert (path[-1].x,path[-1].y) == (main[-1].x+x/32,main[-1].y+y/32)
        assert [r.side for r in path] == [1/8,1/16,1/32]
        assert all(a.contains(b) for a,b in zip(path,path[1:]))


def test_diagonal_paths_cover_the_pan_window_and_preserve_real_alpha():
    main = main_footprints([1,2,4,8,16], (.5,.5), {})
    plan = plan_pan(main, (-1.,-.55,.7,.75), overlap=.25)
    assert plan.ancestor < 3
    im = Image.new("RGBA",(16,12),(60,80,96,128))
    canvas = PanCanvas([im]*len(plan.offsets),plan.offsets,.25)
    for x in np.linspace(-1,.7,9):
        for y in np.linspace(-.55,.75,9):
            out = np.asarray(canvas.render((17,13),(x,y))).astype(int)
            assert np.max(abs(out-np.array([60,80,96,128]))) <= 2


def test_pan_overlaps_are_smooth_not_a_cut():
    sizes = (32,32)
    a = Image.new("RGBA",sizes,(240,0,0,255))
    b = Image.new("RGBA",sizes,(0,0,240,255))
    canvas = PanCanvas([a,b],[(0,0),(-.5,0)],.25)
    arr = np.asarray(canvas.render((128,64),(-.5,0)))
    assert 110 < arr[32,96,0] < 135 and 110 < arr[32,96,2] < 135
    assert np.max(np.abs(np.diff(arr[32,:,0].astype(int)))) < 15
    assert np.all(arr[...,3] == 255)


@pytest.mark.parametrize("cfg", [
    {"lod_pan_window":{"bounds":[-1,0,0,0]}},
    {"lod_pan_window":{"bounds":[1,0,2,0]},"lod_target_zoom":32},
    {"lod_pan_window":{"bounds":[0,0,1,0],"overlap":0},"lod_target_zoom":32},
    {"lod_depth_targets":{"1":[.5,.5]}},
    {"lod_depth_targets":{"2":[1.1,0]}},
    {"lod_depth_targets":{"2":[0,0]},"strategy":"tiled"},
    {"lod_target_zoom":8,"lod_depth_count":4},
])
def test_malformed_pan_options(cfg):
    with pytest.raises(ValueError):
        validate_detail(cfg)


def test_source_edge_and_tile_budget_are_explicit():
    with pytest.raises(ValueError, match="beyond the source"):
        plan_pan(main_footprints([1,2,4], (0,.5), {}),(-1,0,0,0))
    with pytest.raises(ValueError, match="256"):
        plan_pan(main_footprints([1,2,4,8,16,32,64], (.5,.5), {}),(-15,-15,15,15),max_tiles=256)


def _spec(detail):
    return {"nodes":[{"id":"src","type":"source"},
                     {"id":"zoom","type":"viewport_camera","inputs":["src"],"rastermoves_zoom":detail,
                      "field_camera_timeline":{"clock":"output_seconds","keyframes":[
                          {"at":0,"zoom":1}, {"at":2,"zoom":32},
                          {"at":3,"zoom":32}, {"at":5,"zoom":32,"pan":[-1/32,0]}]}}],
            "output":"zoom"}


def test_graph_descends_then_branches_and_seeks_without_model_calls(monkeypatch):
    colors = []
    frame = Image.new("RGBA",(32,24),(11,22,33,255))

    def stage(_engine, parent, _cfg, settings, _mask, coords, *, gain):
        colors.append((parent.getpixel((0,0))[0], settings, coords, parent.size))
        return Image.new("RGBA",(64,48),(20*len(colors),2,6,255))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth",stage)
    detail = {"lod_target_zoom":32,"lod_pan_window":{"bounds":[-1,0,0,0]},
              "lod_depth_targets":{"6":[.5,.25]}, "seed_scope":"spatial"}
    with closing(EffectGraph(_spec(detail))) as graph:
        def render(t):
            return graph.render({"src":frame},context=SimpleNamespace(output_seconds=t))
        left = render(5)
        info = graph.rastermoves_reports()["zoom"]
        assert len(colors) == 9  # six originals, one 16x fork, two 32x tiles
        assert [row[0] for row in colors] == [11,20,40,60,80,100,80,140,100]
        assert [row[1]["structure_strength"] for row in colors[-3:]] == [.50,.625,.625]
        assert colors[7][2] != colors[8][2] and colors[7][2][1] < colors[8][2][1]
        assert info["pan_target_zoom"] == 32 and info["pan_ancestor_zoom"] == 8
        assert info["pan_offset"] == [-1,0]
        assert left.getpixel((1,12))[0] == 160
        mid = render(4)
        assert mid.getpixel((16,12)) != left.getpixel((16,12))
        assert render(5).tobytes() == left.tobytes()
        assert render(4).tobytes() == mid.tobytes()
        assert len(colors) == 9 and graph.rastermoves_reports()["zoom"]["new_tiles"] == 0


def test_off_depth_pan_does_not_fall_back_to_unrelated_tiles():
    spec = _spec({"lod_target_zoom":32,"lod_pan_window":{"bounds":[-1,0,0,0]}})
    spec["nodes"][1]["field_camera_timeline"]["keyframes"][0]["pan"] = [-1/64,0]
    with closing(EffectGraph(spec)) as graph, pytest.raises(ValueError, match="only at lod_target_zoom"):
        graph.render({"src":Image.new("RGBA",(12,12))},context=SimpleNamespace(output_seconds=0))


@pytest.mark.live_raster_weights
def test_real_onnx_pans_at_fixed_density_when_weights_are_supplied(monkeypatch):
    import os

    model = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not model:
        pytest.skip("optional pinned SPAN weights")
    pytest.importorskip("onnxruntime")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    detail = {
        "lod_target_zoom":32,
        "lod_pan_window":{"bounds":[-1,0,0,0]},
        "session":{"model":"4x-SPANkendata","model_file":model,"backend":"onnx",
                   "device":"cpu","strict_checksums":True},
        "upscale":{"tile":0,"force_tiling":False},
    }
    rng = np.random.default_rng(173)
    frame = Image.fromarray(rng.integers(0,256,(32,32,3),dtype=np.uint8)).convert("RGBA")
    with closing(EffectGraph(_spec(detail))) as graph:
        def at(seconds):
            return graph.render({"src":frame},context=SimpleNamespace(output_seconds=seconds))

        center = at(3)
        report = graph.rastermoves_reports()["zoom"]
        assert report["model_calls"] == 9 and report["pan_ancestor_zoom"] == 8
        assert report["upscale"]["publisher_verified"]
        left = at(5)
        assert left.tobytes() != center.tobytes()
        assert left.getchannel("A").getextrema() == (255,255)
        assert at(3).tobytes() == center.tobytes()
        assert graph.rastermoves_reports()["zoom"]["model_calls"] == 0


def test_retargeted_graph_crops_original_mask_in_the_same_world_rectangle(monkeypatch):
    image = Image.fromarray(np.tile(np.arange(32,dtype=np.uint8)*8,(32,1))).convert("RGBA")
    mask = image.convert("L")
    samples = []

    def stage(_engine, parent, _config, _settings, mask_source, _coords, *, gain):
        m = mask_source(parent.size, mask)
        samples.append((parent.getpixel((16,16))[0], m.getpixel((16,16))))
        return parent.resize((64,64),Image.Resampling.BICUBIC)

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", stage)
    detail = {"lod_target_zoom":4,"lod_depth_targets":{"2":[0,.5],"3":[1,.5]}}
    spec = _spec(detail)
    spec["nodes"][1].pop("field_camera_timeline")
    spec["nodes"][1]["field_camera_zoom"]=4
    with closing(EffectGraph(spec)) as graph:
        image_at_depth = graph.render({"src":image})
        assert graph.rastermoves_reports()["zoom"]["depth_footprints"][-1] == [.25,.375,.25]
        assert image_at_depth.getpixel((16,16))[0] == pytest.approx(96,abs=4)
    assert np.max(np.abs(np.diff(np.array(samples),axis=1))) <= 3

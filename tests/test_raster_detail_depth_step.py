"""Independent model output sizing and spatial/timed depth intervals."""
from collections import OrderedDict
from contextlib import closing
from math import nextafter
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_integration import evaluate_effect_graph
from framerudiments.raster_detail import DetailPyramid, RasterMovesSession, _stack_identity, validate_detail
from framerudiments.raster_lod_fade import RegionalDepthHistory, depth_for_zoom
from test_raster_detail_frame_fade import at_frame
from test_raster_detail_motion import graph


def test_exact_boundaries_and_regional_onsets():
    for step in (1.25, 1.5, 2, 3, 4):
        for level in (1, 2, 6, 12):
            edge = step ** level
            assert depth_for_zoom(edge, 1, step) == level
            assert depth_for_zoom(nextafter(edge, float("inf")), 1, step) == level + 1
    region = RegionalDepthHistory(1, 4, 64, 64, depth_step=1.5)
    assert region.depth_for(1) == 0
    assert region.depth_for(1.4) == 2
    assert region.depth_for(1.45) == 3


@pytest.mark.parametrize("step", [1, 1.2, 4.5, True, float("nan")])
def test_invalid_geometry(step):
    with pytest.raises(ValueError, match="depth_step"):
        validate_detail({"depth_step": step})


def test_smaller_output_than_geometry_is_rejected():
    with pytest.raises(ValueError):
        validate_detail({"depth_step": 4, "upscale": {"scale": 2}})
    validate_detail({"depth_step": 1.5, "upscale": {"scale": 1.5}})
    assert _stack_identity({}) == _stack_identity({"depth_step": 2})
    assert _stack_identity({"upscale": {"scale": 4}}) != _stack_identity(
        {"depth_step": 4, "upscale": {"scale": 4}})
    assert _stack_identity({}) != _stack_identity({"lod_feedback_mode": "full"})


@pytest.mark.parametrize("native,step", [(2, 2), (4, 2), (4, 1.5), (4, 4)])
def test_backend_scale_and_requested_output_are_independent(monkeypatch, native, step):
    pipeline = pytest.importorskip("rastermoves.pipeline")
    seen = []
    class Upscaler:
        last_report = None
        def __init__(self, **opts):
            assert opts["native_scale"] == native
        def load(self):
            return SimpleNamespace(scale=native)
        def upscale_image(self, image, *, scale, **opts):
            seen.append(scale)
            return image.resize(tuple(round(n * scale) for n in image.size))
        def close(self):
            pass
    monkeypatch.setattr(pipeline, "Upscaler", Upscaler)
    with closing(RasterMovesSession({"depth_step": step, "session": {"native_scale": native}}, None)) as engine:
        assert engine.tile(Image.new("RGB", (17, 23))).size == (round(17 * step), round(23 * step))
    assert seen == [step]


def test_fractional_grid_has_no_opaque_seam_or_lost_edge_pixels(monkeypatch):
    def model(self, parent, source_mask):
        self.generated_tiles += 1
        return parent.resize(tuple(round(n * 1.5) for n in parent.size))

    monkeypatch.setattr(RasterMovesSession, "tile", model)
    config = dict(depth_step=1.5, tile_size=32, context_pad=4, seam_blend=5)
    source = Image.new("RGBA", (37, 47), (12, 126, 92, 255))
    with closing(RasterMovesSession(config, None)) as eng:
        eng.depth_step = 1.5
        stack = DetailPyramid(source, config, eng, OrderedDict(), "step")
        assert stack.level_size(2) == (84, 106)
        # A view entirely inside the source includes several tile boundaries.
        inside = stack.read_region(2, (0, 0, 83, 105))
        assert inside.getextrema() == ((12, 12), (126, 126), (92, 92), (255, 255))
        graph_config = graph(config, zoom=1)
        g = EffectGraph(graph_config)
        rendered = g.render({"frame": source}, parameter_values={("cam", "field_camera_zoom"): 2.1})
        assert rendered.getchannel("A").getextrema() == (255, 255)
        g.close()


@pytest.mark.parametrize("mode", ["visible", "full"])
def test_fractional_frame_fade_coverage_and_model_feedback(monkeypatch, mode):
    native_inputs = []
    def model(self, parent, source_mask, *, coordinates):
        depth, _, _ = coordinates
        native_inputs.append((depth, parent.getpixel((parent.width//2, parent.height//2))[0]))
        self.generated_tiles += 1
        return Image.new("RGBA", tuple(round(n*1.5) for n in parent.size), (depth*80,0,0,255))
    monkeypatch.setattr(RasterMovesSession, "tile", model)
    cfg = graph(dict(depth_step=1.5, seed_scope="spatial", lod_blend_frames=4, lod_feedback_mode=mode), zoom=1)
    cfg["nodes"][1]["field_camera_timeline"] = dict(clock="output_seconds", keyframes=[
        dict(at=i/60, zoom=z) for i,z in enumerate((1,1.4,1.8,1.8,1.8))])
    canvas = Image.new("RGBA", (32,32), "black")
    def at(g, n):
        return evaluate_effect_graph(g, None, at_frame(n), canvas, {}, context_at=at_frame)
    with closing(EffectGraph(cfg)) as g, closing(EffectGraph(cfg)) as cold:
        descriptor = g.control_descriptors("cam")["rastermoves_zoom.upscale.scale"]
        assert descriptor["range"][0] == descriptor["default"] == 1.5
        assert at(g,0).tobytes() == canvas.tobytes() and not native_inputs
        at(g,1)
        at2 = at(g,2)
        report = g.rastermoves_reports()["cam"]
        assert report["visible_depth_weights"] == {0:.5,1:.34375,2:.15625}
        assert {v for depth,v in native_inputs if depth==2} == ({80} if mode=="full" else {12})
        assert at(cold,2).tobytes() == at2.tobytes()


@pytest.mark.live_raster_weights
def test_real_span_native_4x_then_rastermoves_resizes_to_2x_or_finer():
    import os
    path = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not path:
        pytest.skip("no SPANkendata weights configured")
    pytest.importorskip("onnxruntime")
    source = Image.new("RGB", (20, 16), "#a27341")
    for step in (1.5, 2):
        cfg = dict(depth_step=step, session=dict(model="4x-SPANkendata", model_file=path,
                   backend="onnx", device="cpu", strict_checksums=True), upscale=dict(tile=0))
        with closing(RasterMovesSession(cfg, None)) as up:
            assert up.tile(source).size == (int(20*step), int(16*step))
            r = up.last_report["upscale"]
            assert r["native_scale"] == 4 and r["output_size"] == [int(20*step), int(16*step)]


@pytest.mark.live_raster_weights
def test_real_graph_builds_more_depths_with_finer_geometry(monkeypatch):
    import os

    path = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not path:
        pytest.skip("no SPANkendata weights configured")
    pytest.importorskip("onnxruntime")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    canvas = Image.new("RGBA", (32, 32), "#8f385e")
    for step, expected in [(4, 2), (2, 3), (1.5, 6)]:
        cfg = graph(dict(depth_step=step, tile_size=64, context_pad=0, seam_blend=0,
                         lod_feedback_mode="full", session=dict(model="4x-SPANkendata", model_file=path,
                         backend="onnx", device="cpu", strict_checksums=True), upscale=dict(tile=0)), zoom=1)
        with closing(EffectGraph(cfg)) as effect:
            assert effect.render({"frame": canvas}).tobytes() == canvas.tobytes()
            assert effect.rastermoves_reports() == {}
            out = effect.render({"frame": canvas}, parameter_values={("cam", "field_camera_zoom"): 8})
            assert out.size == canvas.size
            report = effect.rastermoves_reports()["cam"]
            assert report["depth_step"] == step
            assert report["upscale"]["native_scale"] == 4
            assert list(report["new_tiles_by_depth"]) == list(range(1, expected + 1))

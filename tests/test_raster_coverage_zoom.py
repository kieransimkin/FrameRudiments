from contextlib import closing

import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_coverage import RasterCoverage, coverage_opacity, pixel_coverage, projected_rect
from framerudiments.raster_depth_generation import depth_settings, retain_sample_limit_detail
from framerudiments.raster_detail import validate_detail


def test_opacity_is_clipped_area_not_time_and_reaches_one_at_fit():
    extent = (160, 100)
    anchor = (.3763671875, .3078125)
    assert coverage_opacity(projected_rect(extent, anchor, .5), extent) == pytest.approx(.25)
    assert coverage_opacity(projected_rect(extent, anchor, .9), extent) == pytest.approx(.81)
    assert coverage_opacity(projected_rect(extent, anchor, 1), extent) == 1
    assert coverage_opacity(projected_rect(extent, anchor, 1.1), extent) == 1
    assert 0 < coverage_opacity(projected_rect(extent, anchor, 2**-15), extent) < 1e-8


def test_subpixel_coverage_and_opaque_colour_mixing():
    np.testing.assert_allclose(pixel_coverage(0, 4, 1.9, .2), [0, .1, .1, 0], atol=1e-7)
    images = [Image.new("RGB", (16,12), k) for k in ((0,0,0),(200,0,0),(0,200,0))]
    renderer = RasterCoverage(images, (1,2,4), (16,12), (.5,.5))
    im, levels = renderer.render(1)
    assert levels == {0:1.,1:.25,2:.0625}
    assert im.getpixel((4,4)) == (50,0,0,255)
    assert im.getpixel((7,5)) == (47,12,0,255)
    at_fit, levels = renderer.render(2)
    assert levels == {0:1.,1:1.,2:.25}
    assert at_fit.getpixel((0,0)) == (200,0,0,255)
    assert at_fit.getpixel((7,5)) == (150,50,0,255)
    assert renderer.render(1)[0].tobytes() == im.tobytes()


def test_alpha_stays_real_at_full_and_partial_coverage():
    layers = [Image.new("RGBA",(12,12),(0,0,240,128)), Image.new("RGBA",(12,12),(0,200,0,0))]
    r = RasterCoverage(layers, (1,2), (12,12), (.5,.5))
    im, _ = r.render(1)
    assert im.getpixel((0,0)) == (0,0,239,128) or im.getpixel((0,0)) == (0,0,240,128)
    assert im.getpixel((5,5))[3] == 96
    assert r.render(2)[0].getchannel("A").getextrema() == (0,0)


def test_graph_prepares_entire_authored_stack_and_uses_unblended_crops(monkeypatch):
    frame = Image.new("RGBA",(16,16),(12,12,12,255))
    calls = []

    def stage(_engine, parent, config, opts, _mask, coords, *, gain):
        calls.append((parent.copy(),opts,coords,config["upscale"]["scale"]))
        return Image.new("RGBA",(32,32),(20*len(calls),0,0,255))

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", stage)
    spec = {"nodes":[{"id":"src","type":"source"},
             {"id":"zoom","type":"viewport_camera","inputs":["src"],
              "rastermoves_zoom":{"lod_reveal":"coverage",
                                  "lod_depth_settings":{"1":{"structure_prompt":"whole cover","seed":17},
                                                      "3":{"detail_strength":.73}}},
              "field_camera_timeline":{"clock":"output_seconds","keyframes":[{"at":0,"zoom":1},{"at":1,"zoom":8}]}}],
            "output":"zoom"}
    with closing(EffectGraph(spec)) as graph:
        a = graph.render({"src":frame})
        receipt = graph.rastermoves_reports()["zoom"]
        assert receipt["lod_reveal"] == "coverage"
        assert receipt["visible_depth_opacity"] == {0:1,1:.25,2:.0625,3:.015625}
        assert receipt["lod_blend_frames"] is None
        assert len(calls) == 4
        assert [c[0].getpixel((0,0))[0] for c in calls] == [12,20,40,60]
        assert all(c[0].size == (16,16) and c[3] == 2 for c in calls)
        assert [c[1]["structure_strength"] for c in calls] == [.05,.15,.25,.375]
        assert calls[0][1]["structure_prompt"] == "whole cover" and calls[0][1]["seed"] == 17
        assert calls[2][1]["detail_strength"] == .73
        assert graph.render({"src":frame}).tobytes() == a.tobytes()
        assert len(calls) == 4


def test_cutoff_refinement_keeps_flat_shape_and_preserves_source_alpha():
    p = Image.new("RGBA",(32,32),(100,100,100,178))
    base = p.resize((64,64))
    flat = Image.new("RGBA",base.size,(180,180,180,255))
    fine = np.full((64,64,4),100,np.uint8)
    fine[...,3] = 255
    fine[:,:,0] = np.uint8(np.rint(100+20*np.sin(2*np.pi*np.arange(64)*.32)))[None,:]
    assert retain_sample_limit_detail(p,base,flat).tobytes() == base.tobytes()
    result = retain_sample_limit_detail(p,base,Image.fromarray(fine))
    assert result.tobytes() != base.tobytes()
    assert result.getchannel("A").getextrema() == (178,178)


def test_schedule_overrides_are_checked():
    assert [depth_settings({}, d)["structure_strength"] for d in (0,4,5,6,11)] == [.05,.50,.625,.75,.75]
    for cfg in ({"lod_reveal":"invalid"},{"lod_first_zoom":1},{"lod_depth_count":0},
                {"lod_depth_settings":{"0":{"seed":2}}},{"lod_depth_settings":{"1":{"detail_strength":-1}}}):
        with pytest.raises(ValueError):
            validate_detail(cfg)


def test_two_model_stages_have_distinct_prompts_and_limits(monkeypatch):
    from framerudiments.raster_depth_generation import make_zoom_depth

    calls = []

    class Engine:
        def configure(self, config):
            self.config = config

        def tile(self, parent, **opts):
            calls.append(("upscale", parent.size, opts["refine"], opts["full_frame"]))
            return parent.resize(tuple(n*2 for n in parent.size))

        def refine_stage(self, image, mask, *, coordinates):
            opts = self.config["refinement"]["options"]
            calls.append(("refine", image.size, opts["prompt"], opts["strength"], opts["seed"]))
            return Image.new("RGBA", image.size, (90,130,80,222))

    monkeypatch.setattr("framerudiments.raster_depth_generation._preserve_structure_texture",
                        lambda base, changed: changed)
    parent = Image.new("RGBA",(32,32),(100,100,100,222))
    config = {"refinement":{"refiner":"fake","options":{"prompt":"both"}}}
    opts = depth_settings({"lod_depth_settings":{"1":{"structure_prompt":"shape","detail_prompt":"fibres"}},
                           **config}, 0)
    out = make_zoom_depth(Engine(),parent,config,opts,lambda _size,_mask: None,None,gain=1.35)
    assert calls == [
        ("upscale",(32,32),False,True), ("refine",(32,32),"shape",.20,2028),
        ("refine",(64,64),"fibres",.50,2028),
    ]
    assert out.size == (64,64)
    assert out.getchannel("A").getextrema() == (222,222)
    assert out.getpixel((0,0)) != (100,100,100,222)

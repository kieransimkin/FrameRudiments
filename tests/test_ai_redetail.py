"""No-zoom reconstruction, native graph routing and adjacent-frame behaviour."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.ai_redetail import _align, _working_geometry
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from framerudiments.raster_detail import RasterMovesSession
from test_effect_graph_fields_project import project

__all__ = ["project"]


def spec(**settings):
    return dict(nodes=[dict(id="frame", type="source"),
                       {"id": "art", "type": "ai_redetail", "inputs": ["frame"], **settings}],
                output="art")


def draw(graph, image, frame=0, *, seconds=None, **values):
    return graph.render({"frame": image}, context=SimpleNamespace(frame=frame, source_seconds=seconds),
                        parameter_values={("art", k): v for k, v in values.items()})


@pytest.fixture
def calls(monkeypatch):
    """Synthetic model boundary. The optional real-model example tests the actual runtime."""
    log = []

    def generate(self, parent, *, refine, full_frame, coordinates=None):
        assert full_frame and not refine
        log.append(parent.copy())
        self.generated_tiles += 1
        scale = self.config.get("depth_step", 2)
        image = parent.resize(tuple(scale*n for n in parent.size), Image.Resampling.BICUBIC)
        return image.point(lambda v: min(255, v + 10))

    monkeypatch.setattr(RasterMovesSession, "tile", generate)
    return log


@pytest.mark.parametrize("settings", [
    {"ai_supersample": 0}, {"ai_supersample": 3}, {"ai_supersample": True}, {"ai_supersample": 1.5},
    {"ai_passes": 0}, {"ai_passes": True}, {"ai_stability": -1}, {"ai_detail": float("nan")},
    {"ai_structure": 1.1}, {"ai_promote": -1}, {"ai_mix": 3}, {"ai_reset_frames": [1, -1]},
    {"ai_reset_frames": "3"}, {"ai_passes": 4, "rastermoves": {"depth_step": 4}},
    {"rastermoves": {"depth_step": 2.5}}, {"rastermoves": {"upscale": {"scale": 4}}},
    {"rastermoves": {"lod_depth_settings": {"3": {"detail_strength": .5}}}},
    {"rastermoves": {"model_sha256": "bad"}}, {"rastermoves": {"lod_blend": .2}},
    {"field_camera_zoom": 2}, {"inputs": []}, {"inputs": ["frame"] * 10},
    {"invert": True}, {"ai_ramps": []}, {"ai_ramps": {"ai_passes": {"keys": []}}},
    {"ai_ramps": {"ai_detail": {"keys": [{"time": 0, "value": 1.1}]}}},
    {"ai_ramps": {"ai_mix": {"keys": [{"time": 0, "value": 1}, {"time": 0, "value": 0}]}}},
])
def test_rejects_ambiguous_or_invalid_settings(settings):
    node = spec()
    node["nodes"][1].update(settings)
    with pytest.raises(ValueError):
        EffectGraph(node)


def test_reduces_whole_frame_and_promotes_each_pass_without_moving_corners(calls):
    image = Image.new("RGBA", (101, 63), (60, 65, 80, 255))
    image.paste((140, 65, 80, 255), (0, 0, 20, 20))
    image.paste((20, 110, 80, 255), (80, 43, 101, 63))
    saved = image.tobytes()
    g = EffectGraph(spec(ai_promote=0, ai_structure=1, ai_supersample=1))
    out = draw(g, image)
    assert image.tobytes() == saved and image.size == out.size
    assert [x.size for x in calls] == [(26, 16), (52, 32)]
    assert calls[1].getpixel((0, 0))[0] == 150
    assert out.getpixel((0, 0)) == (160, 85, 100, 255)
    assert out.getpixel((100, 62)) == (40, 130, 100, 255)
    report = g.rastermoves_reports()["art"]
    assert report["model_calls"] == report["total_model_calls"] == 2
    report["reduced_size"][0] = 0
    assert g.rastermoves_reports()["art"]["reduced_size"] == [26, 16]
    g.close()
    assert not g.rastermoves_reports()


def test_hidden_colour_never_spills_and_current_coverage_is_exact(calls):
    image = Image.new("RGBA", (40, 32), (200, 0, 0, 0))
    image.paste((60, 75, 50, 96), (8, 0, 22, 32))
    other = image.copy()
    other.paste((0, 200, 99, 0), (0, 0, 8, 32))
    g = EffectGraph(spec())
    first, second = (g.render({"frame": src}) for src in (image, other))
    assert first.getchannel("A").tobytes() == image.getchannel("A").tobytes()
    assert first.crop((8, 0, 22, 32)).tobytes() == second.crop((8, 0, 22, 32)).tobytes()
    assert first.getpixel((0, 0)) == image.getpixel((0, 0))
    assert draw(g, image, opacity=.5).getpixel((15, 4))[3] == 48


def test_graph_bypass_controls_and_missing_inputs(calls):
    image = Image.new("RGBA", (11, 5), "navy")
    g = EffectGraph(spec())
    for settings in [dict(ai_mix=0), dict(ai_structure=0, ai_detail=0)]:
        assert draw(g, image, **settings).tobytes() == image.tobytes()
    draw(g, Image.new("RGBA", image.size))
    assert not calls
    with pytest.raises(GPUUnsupported, match="ai_redetail"):
        g.render({"frame": image}, gpu_strict=True)
    with pytest.raises(ValueError):
        draw(g, image, ai_passes=3)
    with pytest.raises(ValueError):
        draw(g, image, ai_detail=2.1)
    with pytest.raises(ValueError):
        EffectGraph(spec(type="copy", ai_mix=0))
    assert draw(g, image, ai_structure=1, ai_mix=.5).getpixel((4, 2)) == (10, 10, 138, 255)


def test_hold_reuse_reset_seek_repeat_and_beat_changes(calls):
    g = EffectGraph(spec(ai_reset_frames=[2]))
    image = Image.new("RGBA", (41, 35), (40, 50, 60))
    first = draw(g, image)
    for i in (0, 1):
        assert draw(g, image, i).tobytes() == first.tobytes()
    assert len(calls) == 2
    assert draw(g, image, 1, ai_mix=.25).tobytes() != first.tobytes()
    assert len(calls) == 2
    for index, seconds in [(2, 1), (3, 0), (5, 1), (1, .1)]:
        draw(g, image, index, seconds=seconds)
        assert g.rastermoves_reports()["art"]["history"] == "fresh"
    assert len(calls) == 10
    draw(g, image.resize((40, 35)), 2)
    assert len(calls) == 12
    draw(g, image, 3, ai_mix=0)
    draw(g, image, 4)
    assert g.rastermoves_reports()["art"]["history"] == "fresh"


def test_prompted_passes_keep_seeds_and_prompts_at_the_same_scale(calls, monkeypatch):
    options = []
    def refine(self, image, mask, *, coordinates):
        assert coordinates is None
        options.append(self.config["refinement"]["options"])
        return image
    monkeypatch.setattr(RasterMovesSession, "refine_stage", refine)
    cfg = dict(refinement=dict(refiner="sd15-tile", options=dict(prompt="carving")),
               lod_depth_settings={"1": {"structure_prompt": "leaf", "detail_prompt": "veins", "seed": 9}},
               lod_detail_strength=0, lod_structure_strength=.5)
    cfg["lod_depth_settings"]["1"]["detail_strength"] = .35
    g = EffectGraph(spec(rastermoves=cfg, ai_stability=0))
    for i in range(2):
        draw(g, Image.new("RGBA", (16, 16), (50+i, 80, 90)), i)
    assert [x["seed"] for x in options] == [9, 9, 2029]*2
    assert [x["prompt"] for x in options] == ["leaf", "veins", "carving"]*2
    assert options[0]["strength"] == .5 and options[1]["strength"] == .35


def test_tracked_residual_follows_translation_and_rejects_reveals():
    pytest.importorskip("cv2")
    rng = np.random.default_rng(4)
    prev = rng.integers(25, 220, (90, 128, 4), dtype=np.uint8)
    prev[..., 3] = 255
    cur = np.roll(prev, 3, axis=1)
    cur[30:45, 80:96, 3] = 0
    correction = np.zeros((90, 128, 3), np.float32)
    correction[30:55, 35:50] = 40
    correction[30:45, 77:93] = 50
    fresh = np.zeros_like(correction)
    result, mode, fraction = _align(prev, cur, correction, fresh, .8)
    assert mode == "tracked" and fraction > .35
    assert result[41, 51, 0] > 22 and result[41, 36, 0] < 4
    assert not result[30:45, 80:96].any()


def test_revealed_edge_drops_model_outline_outside_the_occluder(monkeypatch):
    pytest.importorskip("cv2")
    # Isolate the rejection policy from any particular optical flow estimator.
    def stationary(cv2, a, b):
        return np.zeros((*a.shape, 2), np.float32), np.ones(a.shape, bool)
    monkeypatch.setattr("framerudiments.sonic_motion_flow.checked_flow", stationary)
    cur = np.full((145, 120, 4), 255, np.uint8)
    prev = cur.copy()
    prev[:, 45:64, :3] = 20
    prev[44, 92, :3] = 0
    correction = np.full((145, 120, 3), 30, np.float32)
    result, mode, _ = _align(prev, cur, correction, np.zeros_like(correction), .8)
    assert mode == "tracked"
    assert not result[:, 40:69].any()
    assert result[44, 92, 0] == 0
    assert result[44, 93, 0] == pytest.approx(24)
    assert result[128, 10, 0] == pytest.approx(24)


@pytest.mark.parametrize("width", [1, 96, 820])
def test_history_suppresses_model_variation_without_crossing_a_cut(width, monkeypatch):
    pytest.importorskip("cv2")
    def unstable(self, parent, **kwargs):
        self.generated_tiles += 1
        return Image.new("RGB", tuple(2*n for n in parent.size),
                         (140, 140, 140) if self.generated_tiles % 2 else (70, 70, 70))
    monkeypatch.setattr(RasterMovesSession, "tile", unstable)
    g = EffectGraph(spec(ai_passes=1, ai_promote=0, ai_structure=1))
    def sample(i, v):
        return draw(g, Image.new("RGBA", (width, 48), (v, v, v)), i).getpixel((width//2, 24))[0]
    assert sample(0, 100) == 140
    assert 120 < sample(1, 101) < 140
    assert sample(2, 225) == 140
    assert g.rastermoves_reports()["art"]["history"] == "cut"
    assert sample(3, 226) < 140
    assert sample(6, 227) == 140


def test_real_project_and_native_controls_use_one_node_history(project, calls):
    data = deepcopy(project.data)
    data["effect_graph"] = spec(ai_stability=0)
    data["effect_graph_controls"] = [
        dict(id="accent", node="art", property="ai_mix",
             motion={"kind": "named", "pattern": "circle"}, axis="x", range=[.1, .9])]
    with closing(Compositor(Project(data, project.base))) as comp:
        comp.frame(0, apply_quality=False)
        first = comp.evidence()["ai_redetail"]["art"]
        comp.frame(11, apply_quality=False)
        second = comp.evidence()["ai_redetail"]["art"]
        assert first["ai_mix"] != second["ai_mix"]
        assert second["total_model_calls"] == 4
        assert second["input_size"] == [180, 320]


def masked_graph(count=1, **settings):
    data = spec(ai_structure=1, ai_promote=0, **settings)
    node = data["nodes"].pop()
    for index in range(count):
        name = f"mask{index}"
        node["inputs"].append(name)
        data["nodes"].append(dict(id=name, type="source"))
    data["nodes"].append(node)
    return EffectGraph(data)


def masked_draw(graph, image, *masks, frame=0, time=0., **changes):
    return graph.render({"frame": image, **{f"mask{i}": m for i, m in enumerate(masks)}},
                        context=SimpleNamespace(frame=frame, output_seconds=time),
                        parameter_values={("art", k): v for k, v in changes.items()})


def test_background_only_keeps_rgba_and_reuses_inference_when_matte_moves(calls):
    im = Image.new("RGBA", (32, 20), (50, 80, 100, 255))
    im.putpixel((12, 10), (16, 20, 35, 0))
    im.putpixel((15, 10), (5, 10, 18, 140))
    mask = Image.new("RGBA", im.size, "black")
    mask.paste("white", (10, 0, 22, 20))
    with closing(masked_graph(matte_channel="luminance", invert=True)) as g:
        a = masked_draw(g, im, mask)
        assert a.crop((10, 0, 22, 20)).tobytes() == im.crop((10, 0, 22, 20)).tobytes()
        assert a.getchannel("A").tobytes() == im.getchannel("A").tobytes()
        assert a.getpixel((0, 0))[0] == 70
        mask.paste("black", (0, 0, *mask.size))
        mask.paste("white", (0, 0, 8, 20))
        b = masked_draw(g, im, mask, frame=1, ai_mix=.5, expand=1., feather=1.5)
        assert b.getpixel((1, 5)) == im.getpixel((1, 5))
        assert b.getpixel((29, 5))[0] == 60
        assert 50 < b.getpixel((9, 5))[0] < 60
        assert len(calls) == 2
        assert g.rastermoves_reports()["art"]["history"] == "held"


def test_mask_combine_and_dynamic_parameters_do_not_multiply_alpha_twice(calls):
    im = Image.new("RGBA", (32, 32), (40, 40, 40, 128))
    half = Image.new("RGBA", im.size, (0, 0, 0, 128))
    white = Image.new("RGBA", im.size, "white")
    with closing(masked_graph(count=2)) as g:
        def red(**values):
            return masked_draw(g, im, half, white, **values).getpixel((15, 15))
        assert red() == (45, 45, 45, 128)
        assert red(mask_combine="max") == (50, 50, 50, 128)
        assert red(matte_channel="luminance") == (40, 40, 40, 128)
        assert red(matte_channel="luminance", invert=True) == (50, 50, 50, 128)
        assert red(matte_channel="luminance", mask_opacity=.5) == (45, 45, 45, 128)
        with pytest.raises(ValueError):
            red(feather=129.)
        with pytest.raises(ValueError):
            red(invert=1)


def test_empty_mask_bypasses_and_clears_history(calls):
    im = Image.new("RGBA", (32, 16), "black")
    with closing(masked_graph()) as g:
        assert masked_draw(g, im, Image.new("RGBA", im.size)).tobytes() == im.tobytes()
        assert not calls
        assert g.rastermoves_reports()["art"]["mask_coverage"] == 0
        masked_draw(g, im, im, frame=1)
        masked_draw(g, im, im, frame=2, invert=True)
        masked_draw(g, im, im, frame=3)
        assert len(calls) == 4
        assert g.rastermoves_reports()["art"]["history"] == "fresh"
    with closing(EffectGraph(spec())) as g, pytest.raises(ValueError, match="mask"):
        g.validate_control_target("art", "feather")


def test_independent_ramps_multiply_current_controls_on_holds_and_seeks(calls):
    ramps = dict(ai_structure={"keys": [dict(time=0, value=.2, ease="smoothstep"), dict(time=1, value=1)]},
                 ai_detail={"keys": [dict(time=0, value=.4), dict(time=2, value=1)]})
    im = Image.new("RGBA", (48, 32), (20, 20, 20))
    with closing(masked_graph(ai_ramps=ramps)) as g:
        for frame, t, expected in [(0, 0., .1), (1, .25, .1625), (2, 1., .5), (0, 0., .1)]:
            out = masked_draw(g, im, im, frame=frame, time=t, ai_structure=.5, ai_detail=1.5)
            meta = g.rastermoves_reports()["art"]
            assert meta["ai_structure"] == pytest.approx(expected)
            assert meta["ai_detail"] == pytest.approx(1.5 * (.4 + .3*t))
            assert out.getpixel((0, 0))[0] == round(20+20*expected)
        assert len(calls) == 4


def test_protected_subject_cannot_seed_history_after_reveal():
    pytest.importorskip("cv2")
    pixels = np.full((48, 64, 4), 255, dtype=np.uint8)
    correction = np.full((48, 64, 3), 40., dtype=np.float32)
    mask = np.full((48, 64), 255, np.uint8)
    mask[:, :32] = 0
    delta, mode, _ = _align(pixels, pixels, correction, np.zeros_like(correction), .8, mask)
    assert mode == "tracked" and not delta[:, :32].any()
    assert np.allclose(delta[:, 33:], 32.)


@pytest.mark.parametrize("settings", [{"invert": 1}, {"mask_opacity": -1}, {"feather": 129},
                                      {"matte_channel": "rgb"}, {"expand": 65}, {"mask_combine": "bad"}])
def test_rejects_bad_mask_parameters(settings):
    with pytest.raises(ValueError):
        masked_graph(**settings)


@pytest.mark.parametrize("settings", [
    dict(ai_reference="unknown"), dict(ai_mode="reimagine"), dict(ai_mode="rename"),
    dict(ai_ramps=dict(ai_detail=dict(timing=dict(duration_beats=0)))),
    dict(ai_ramps=dict(ai_structure=dict(timing={}, keys=[]))),
])
def test_rejects_ambiguous_generation_and_beat_settings(settings):
    with pytest.raises(ValueError):
        EffectGraph(spec(**settings))


def test_plate_reuses_the_image_not_a_frozen_difference_and_resets(calls):
    first = Image.new("RGBA", (32, 24), (40, 40, 40))
    other = Image.new("RGBA", (32, 24), (120, 120, 120))
    with closing(EffectGraph(spec(ai_reference="plate", ai_structure=1, ai_promote=0,
                                  ai_reset_frames=[4]))) as g:
        assert draw(g, first, 0, ai_mix=0).tobytes() == first.tobytes() and not calls
        plate = draw(g, first, 1)
        assert draw(g, other, 2, ai_mix=0).tobytes() == other.tobytes()
        assert draw(g, other, 3).tobytes() == plate.tobytes()
        assert g.rastermoves_reports()["art"]["history"] == "plate"
        assert len(calls) == 2
        for index, time in [(4, 1.), (5, 0.), (9, 2.), (0, 0.)]:
            assert draw(g, other, index, seconds=time).getpixel((5, 5))[0] == 140
            assert g.rastermoves_reports()["art"]["history"] == "fresh"
        draw(g, first.resize((30, 30)), 1)
        assert len(calls) == 12


def test_plate_excludes_protected_actor_and_tracks_new_mask_on_every_frame(calls):
    pytest.importorskip("cv2")
    src = Image.new("RGBA", (64, 48), (10, 40, 50))
    src.paste("red", (20, 0, 36, 48))
    mask = Image.new("RGBA", src.size, "white")
    mask.paste((0, 0, 0, 0), (20, 0, 36, 48))
    with closing(masked_graph(ai_reference="plate")) as g:
        out = masked_draw(g, src, mask)
        assert out.getpixel((27, 18)) == (255, 0, 0, 255)
        assert np.asarray(calls[0])[..., 0].max() < 30
        src.paste("blue", (36, 0, 52, 48))
        mask.paste("white", (20, 0, 36, 48))
        mask.paste((0, 0, 0, 0), (36, 0, 52, 48))
        out = masked_draw(g, src, mask, frame=1)
        assert out.getpixel((27, 18))[0] < 55
        assert out.getpixel((44, 18)) == (0, 0, 255, 255)
        assert len(calls) == 2


@pytest.mark.parametrize("supersample, expected_scale", [(None, 2), (1, 1)])
def test_reimagine_renders_full_resolution_shapes_and_keeps_depth_prompts(calls, monkeypatch, supersample, expected_scale):
    stages = []

    def paint(self, image, mask, *, coordinates):
        options = self.config["refinement"]["options"]
        stages.append((image.size, options["prompt"], options["strength"]))
        return Image.new("RGB", image.size, "cyan")

    monkeypatch.setattr(RasterMovesSession, "refine_stage", paint)
    cfg = dict(refinement=dict(refiner="sd15-tile", options=dict(prompt="woodland")),
               lod_depth_settings={"1": dict(structure_strength=.25, detail_strength=0),
                                   "2": dict(structure_strength=.87, structure_prompt="glass",
                                             detail_strength=.45, detail_prompt="leading")})
    override = {} if supersample is None else {"ai_supersample": supersample}
    with closing(EffectGraph(spec(ai_mode="reimagine", rastermoves=cfg, ai_structure=1, ai_promote=0, **override))) as g:
        out = draw(g, Image.new("RGBA", (64, 48), "red"))
        assert out.getpixel((1, 1)) == (0, 255, 255, 255)
        half = (32*expected_scale, 24*expected_scale)
        full = (64*expected_scale, 48*expected_scale)
        assert stages == [(half, "woodland", .25), (full, "glass", .87), (full, "leading", .45)]


def test_three_clocks_and_live_motion_modulation_are_independent(calls):
    ramp = dict(ai_mix=dict(timing=dict(duration_beats=4, preset="smoothstep")),
                ai_structure=dict(timing=dict(clock="source", duration_beats=2, repeat="pingpong")),
                ai_detail=dict(keys=[dict(time=0, value=0), dict(time=1, value=1)]))
    with closing(EffectGraph(spec(ai_ramps=ramp, ai_structure=1))) as g:
        image = Image.new("RGBA", (32, 32), "black")
        ctx = SimpleNamespace(frame=1, beat=2., source_beat=3.5, output_seconds=.75)
        g.render({"frame": image}, context=ctx, parameter_values={("art", "ai_mix"): .8})
        info = g.rastermoves_reports()["art"]
        assert (info["ai_mix"], info["ai_structure"], info["ai_detail"]) == pytest.approx((.4, .25, .75))
        with pytest.raises(ValueError, match="beat"):
            g.render({"frame": image})


def test_crossfade_is_a_reusable_mask_with_exact_endpoints_and_motion_override(calls):
    ramp = dict(keys=[dict(time=1, value=0, ease="smoothstep"), dict(time=3, value=1)])
    nodes = [dict(id=k, type="source") for k in ("frame", "left", "right")]
    nodes += [dict(id="fade", type="transition", inputs=["left", "right"], progress_ramp=ramp),
              dict(id="art", type="ai_redetail", inputs=["frame", "fade"], ai_structure=1, ai_promote=0)]
    left = Image.new("RGBA", (32, 24), (255, 0, 0, 0))
    left.paste("white", (0, 0, 16, 24))
    right = left.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    sources = dict(frame=Image.new("RGBA", left.size, "black"), left=left, right=right)
    with closing(EffectGraph(dict(nodes=nodes, output="art"))) as g:
        for i, (t, direct, expected) in enumerate([(1., None, (20, 0)), (2., None, (10, 10)),
                                                    (3., None, (0, 20)), (0., .75, (5, 15))]):
            out = g.render(sources, context=SimpleNamespace(frame=i, output_seconds=t),
                           parameter_values={} if direct is None else {("fade", "progress"): direct})
            assert tuple(out.getpixel((x, 3))[0] for x in (5, 22)) == expected
        assert len(calls) == 2
    with closing(EffectGraph(dict(nodes=nodes, output="fade"))) as g:
        assert g.render(sources, context=SimpleNamespace(output_seconds=2.)).getpixel((5, 3)) == (255, 255, 255, 128)
    nodes[-2]["timing"] = dict(duration_beats=2)
    with pytest.raises(ValueError, match="progress_ramp"):
        EffectGraph(dict(nodes=nodes, output="art"))
    with pytest.raises(ValueError, match="progress_ramp"):
        EffectGraph(spec(progress_ramp=ramp))


def test_real_motion_drives_crossfade_from_clear_to_opaque_mask(project, calls):
    data = deepcopy(project.data)
    data["effect_graph"] = dict(nodes=[
        dict(id="frame", type="source"),
        dict(id="clear", type="opacity", inputs=["frame"], opacity=0),
        dict(id="fade", type="transition", inputs=["clear", "frame"]),
        dict(id="art", type="ai_redetail", inputs=["frame", "fade"], ai_stability=0),
    ], output="art")
    data["effect_graph_controls"] = [
        dict(id="swing", node="fade", property="progress", motion={"kind": "named", "pattern": "circle"},
             axis="x", range=[.1, .9])]
    with closing(Compositor(Project(data, project.base))) as comp:
        coverage = []
        for i in (0, 11):
            comp.frame(i, apply_quality=False)
            coverage.append(comp.evidence()["ai_redetail"]["art"]["mask_coverage"])
        assert abs(coverage[0] - coverage[1]) > .01



@pytest.mark.parametrize("reference", ["frame", "plate"])
@pytest.mark.parametrize("scale", [None, 1, 2])
def test_reimagine_supersamples_before_compositing(monkeypatch, reference, scale):
    pytest.importorskip("cv2")
    sizes = []
    def generate(self, reduced, size, *, seed):
        sizes.append((reduced.size, size))
        # Planar ramps makes it possible to exercise real downsampling and
        # catch accidental changes to protected pixels independently.
        result = Image.new("RGB", size, (189, 127, 91))
        result.paste((180, 240, 94), (size[0]//2, 0, size[0], size[1]))
        self.engine.generated_tiles += 1
        return result
    monkeypatch.setattr("framerudiments.ai_redetail.Redetail._generate", generate)
    model = {"refinement": {"refiner": "sd15-tile", "options": {"prompt": "forest"}}}
    opts = dict(ai_passes=2, ai_stability=0, ai_reference=reference, ai_mode="reimagine", rastermoves=model)
    if scale is not None:
        opts["ai_supersample"] = scale
    want = scale or 2
    im = Image.new("RGBA", (101, 63), (56, 80, 123, 255))
    im.putpixel((1, 1), (33, 44, 55, 0))
    im.putpixel((2, 1), (33, 44, 55, 115))
    matte = Image.new("RGBA", im.size, "white")
    matte.paste("black", (8, 0, 13, 63))
    with closing(masked_graph(matte_channel="luminance", **opts)) as graph:
        a = masked_draw(graph, im, matte, frame=0)
        b = masked_draw(graph, im, matte, frame=1)
        report = graph.rastermoves_reports()["art"]
        working = (101*want, 63*want)
        assert sizes == [((51,32) if want == 2 else (26,16), working)]
        assert tuple(report["working_size"]) == working
        assert report["ai_supersample"] == report["ai_supersample_requested"] == want
        assert a.tobytes() == b.tobytes()
        assert a.size == im.size and a.getchannel("A").tobytes() == im.getchannel("A").tobytes()
        assert a.crop((8,0,13,63)).tobytes() == im.crop((8,0,13,63)).tobytes()
        assert a.getpixel((1,1)) == im.getpixel((1,1))
        assert a.getpixel((30,20)) != im.getpixel((30,20))
        if reference == "plate":
            assert graph.redetail_assets["art"].plate[-1].size == im.size


def test_2x_budget_accounts_for_padding_and_keeps_output_geometry():
    assert _working_geometry((3840,2160), 4, 2) == ((7680,4320),(1920,1080),2)
    assert _working_geometry((3840,2160), 64, 2) == ((3840,2160),(60,34),1)
    assert _working_geometry((7680,4320), 2, 2) == ((7680,4320),(3840,2160),1)



@pytest.mark.parametrize("sampling", [None, 1])
def test_enhance_still_defaults_to_2x_and_keeps_output_canvas(calls, sampling):
    still = Image.new("RGBA", (101, 63), (60, 65, 80, 255))
    still.paste((17, 43, 75, 0), (9, 9, 16, 16))
    still.paste((32, 64, 82, 120), (41, 29, 45, 35))
    override = {} if sampling is None else dict(ai_supersample=sampling)
    fx = spec(ai_mode="enhance", ai_passes=1, ai_promote=0, ai_structure=1, **override)
    with closing(EffectGraph(fx)) as graph:
        out = graph.render({"frame": still})  # Still image: no temporal context.
        scale = sampling or 2
        info = graph.rastermoves_reports()["art"]
        assert info["ai_supersample"] == info["ai_supersample_requested"] == scale
        assert info["working_size"] == [101 * scale, 63 * scale]
        assert [x.size for x in calls] == [(101,63) if scale == 2 else (51,32)]
        assert out.size == still.size
        assert out.getchannel("A").tobytes() == still.getchannel("A").tobytes()
        assert out.getpixel((11,11)) == still.getpixel((11,11))
        assert out.getpixel((60,60)) != still.getpixel((60,60))

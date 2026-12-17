"""No-zoom reconstruction, native graph routing and adjacent-frame behaviour."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.ai_redetail import _align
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
    {"ai_passes": 0}, {"ai_passes": True}, {"ai_stability": -1}, {"ai_detail": float("nan")},
    {"ai_structure": 1.1}, {"ai_promote": -1}, {"ai_mix": 3}, {"ai_reset_frames": [1, -1]},
    {"ai_reset_frames": "3"}, {"ai_passes": 4, "rastermoves": {"depth_step": 4}},
    {"rastermoves": {"depth_step": 2.5}}, {"rastermoves": {"upscale": {"scale": 4}}},
    {"rastermoves": {"lod_depth_settings": {"3": {"detail_strength": .5}}}},
    {"rastermoves": {"model_sha256": "bad"}}, {"rastermoves": {"lod_blend": .2}},
    {"field_camera_zoom": 2}, {"inputs": []}, {"inputs": ["frame", "frame"]},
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
    g = EffectGraph(spec(ai_promote=0, ai_structure=1))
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

"""Changing a diffusion seed must not accidentally redraw a locked scene."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments import Project, Compositor
from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import RasterMovesSession
from framerudiments.raster_detail_controls import MAX_SEED
from test_effect_graph_fields_project import project

__all__ = ["project"]


def graph(**cfg):
    model = dict(refinement=dict(refiner="sd15-tile", options=dict(prompt="forest", seed=488)),
                 lod_structure_strength=.8, lod_detail_strength=.54,
                 lod_depth_settings={"1": dict(seed=100), "2": dict(seed=101)})
    params = dict(ai_mode="reimagine", ai_reference="plate", ai_passes=2, ai_stability=0,
                  ai_promote=0, ai_structure=1, rastermoves=model)
    params.update(cfg)
    return dict(nodes=[dict(id="frame", type="source"), dict(id="paint", type="ai_redetail",
                                                              inputs=["frame"], **params)], output="paint")


@pytest.fixture
def passes(monkeypatch):
    log = []

    def upscale(engine, parent, **kwargs):
        engine.generated_tiles += 1
        return parent.resize(tuple(n * 2 for n in parent.size))

    def paint(engine, image, mask, **kwargs):
        options = engine.config["refinement"]["options"]
        seed = options["seed"]
        log.append((image.size, options["strength"], seed, options.get("prompt_mix", 0), image.tobytes()))
        if options["strength"] == .8:
            return Image.new("RGB", image.size, (int(seed % 200), round(180 * options.get("prompt_mix", 0)), 100))
        noise = np.random.default_rng(int(seed)).integers(0, 255, (*image.size[::-1], 3), dtype=np.uint8)
        return Image.fromarray(noise)

    monkeypatch.setattr(RasterMovesSession, "tile", upscale)
    monkeypatch.setattr(RasterMovesSession, "refine_stage", paint)
    return log


def draw(g, i, seed=None, *, beat=0, value=36, mix=1.):
    ctx = SimpleNamespace(frame=i, beat=beat, output_seconds=i/60, source_seconds=i/60)
    v = {("paint", "ai_mix"): mix}
    if seed is not None:
        v["paint", "ai_seed"] = seed
    return g.render({"frame": Image.new("RGBA", (48, 32), (value, 70, 80))}, context=ctx, parameter_values=v)


def test_detail_only_runs_one_new_texture_pass_and_preserves_earlier_depths(passes):
    with closing(EffectGraph(graph(ai_seed_target="detail", ai_seed=1000, ai_seed_sequence={"every_frames": 1}))) as g:
        a = draw(g, 0)
        assert [row[2] for row in passes] == [100, 100, 101, 1000]
        b = draw(g, 1, value=165)
        assert passes[-1][2] == 1001 and passes[-2][-1] == passes[-1][-1] and len(passes) == 5
        assert a.tobytes() != b.tobytes()
        assert g.rastermoves_reports()["paint"]["detail_refresh"]
        assert draw(g, 1).tobytes() == b.tobytes() and len(passes) == 5
        assert draw(g, 2, 1000).tobytes() == a.tobytes()
        assert len(passes) == 6
        draw(g, 6)
        assert len(passes) == 10 and passes[-1][2] == 1006
        assert not g.rastermoves_reports()["paint"]["reused_structure"]


def test_new_seed_breaks_same_frame_hold_without_mutating_authored_depth_settings(passes):
    d = graph(ai_reference="frame")
    before = deepcopy(d)
    with closing(EffectGraph(d)) as g:
        assert g.base_control_value("paint", "ai_seed") == 101
        draw(g, 0)
        draw(g, 1)
        assert [x[2] for x in passes] == [100, 100, 101, 101]
        draw(g, 2, 24.9)
        assert [x[2] for x in passes[4:]] == [24.9]*4
        draw(g, 3, 25)
        assert len(passes) == 12
        draw(g, 4, 26)
        assert len(passes) == 16
        assert d == before


def test_exact_seed_keys_and_motion_override_across_bypass_and_seek(passes):
    seq = {"keys": [dict(frame=2, seed=MAX_SEED), dict(frame=6, seed=0)], "interpolation": "hold"}
    with closing(EffectGraph(graph(ai_seed_target="structure", ai_seed_sequence=seq))) as g:
        draw(g, 0)
        assert [x[2] for x in passes] == [101, 100, 101, 101]
        draw(g, 1, mix=0)
        draw(g, 2, mix=0)
        assert len(passes) == 4
        draw(g, 3)
        assert [x[2] for x in passes[-4:]] == [MAX_SEED, 100, MAX_SEED, 101]
        draw(g, 6, 39)
        assert g.rastermoves_reports()["paint"]["ai_seed"] == 39
        draw(g, 7)
        assert passes[-2][2] == 0
        draw(g, 4)
        assert passes[-2][2] == MAX_SEED
        with pytest.raises(ValueError):
            draw(g, 5, MAX_SEED + 1)


def test_beat_boundary_floor_wrap_and_exact_plate_crossfade(passes):
    seq = {"every_beats": .5, "step": 1, "interpolation": "hold"}
    with closing(EffectGraph(graph(ai_seed=MAX_SEED, ai_seed_sequence=seq, ai_seed_fade_frames=2))) as g:
        a = draw(g, 0, beat=-1)
        draw(g, 1, beat=.499)
        assert len(passes) == 4
        mid = draw(g, 2, beat=.5, value=160)
        again = draw(g, 2, beat=.5)
        assert mid.tobytes() == again.tobytes() and len(passes) == 8
        b = draw(g, 3, beat=.75)
        assert passes[-1][2] == 0 and passes[0][-1] == passes[4][-1]
        assert mid.tobytes() == Image.blend(a, b, .5).tobytes()
        assert a.tobytes() != b.tobytes()
        assert draw(g, 4, beat=.8).tobytes() == b.tobytes()


def test_reset_clears_structure_and_seed_fade(passes):
    with closing(EffectGraph(graph(ai_seed_target="detail", ai_reset_frames=[2], ai_seed_fade_frames=8))) as g:
        draw(g, 0, 9)
        draw(g, 1, 10)
        assert len(passes) == 5
        draw(g, 2, 11, value=150)
        state = g.rastermoves_reports()["paint"]
        assert len(passes) == 9 and state["history"] == "fresh" and state["seed_fade_progress"] == 1


def test_native_motion_rounds_only_after_remapping_large_seed_values(project, passes):
    data = deepcopy(project.data)
    data["effect_graph"] = graph(ai_seed_target="detail", ai_seed_sequence={"every_frames": 1})
    data["effect_graph_controls"] = [
        dict(id="seed", node="paint", property="ai_seed", motion=dict(kind="named", pattern="circle",
             interpolate=True), axis="x", range=[MAX_SEED-128, MAX_SEED])]
    with closing(Compositor(Project(data, project.base))) as c:
        seeds = []
        for j in [0, 1, 2, 3]:
            c.frame(j, apply_quality=False)
            seeds.append(c.evidence()["ai_redetail"]["paint"]["ai_seed"])
        assert len(set(seeds)) > 1 and all(type(v) is int and MAX_SEED - 128 <= v <= MAX_SEED for v in seeds)
        assert len(passes) <= 7


@pytest.mark.parametrize("cfg", [
    dict(ai_seed=-1), dict(ai_seed=True), dict(ai_seed=float("nan")), dict(ai_seed=MAX_SEED+1),
    dict(ai_seed_target="palette"), dict(ai_seed_fade_frames=-1),
    dict(ai_seed_fade_frames=2, ai_reference="frame"), dict(ai_seed=1, ai_mode="enhance", rastermoves={}),
    *(dict(ai_seed_sequence=row) for row in [
        {"every_frames": 0}, {"every_beats": float("nan")}, {"every_frames": 1, "every_beats": 1},
        {"every_frames": 2, "step": True}, {"keys": []}, {"keys": [{"frame": 0}]},
        {"every_frames": 1, "interpolation": "unsupported"},
        {"keys": [{"frame": 2, "seed": 8}, {"frame": 2, "seed": 2}]},
        {"keys": [{"frame": 2, "seed": 8}], "step": 9}, {"unknown": 1}, None,
    ]),
])
def test_invalid_seed_configuration(cfg):
    with pytest.raises(ValueError):
        EffectGraph(graph(**cfg))


def test_independent_structure_and_detail_clocks_and_live_override(passes):
    spec = graph(ai_structure_seed=10, ai_structure_seed_sequence={"every_beats": 2, "interpolation": "hold"},
                 ai_detail_seed=99, ai_detail_seed_sequence={"every_frames": 1, "step": -1})
    with closing(EffectGraph(spec)) as g:
        draw(g, 0)
        assert [p[2] for p in passes] == [10, 100, 10, 99]
        draw(g, 1, beat=1.95)
        assert len(passes) == 5 and passes[-1][2] == 98
        assert passes[-1][-1] == passes[-2][-1]
        draw(g, 2, beat=2.)
        assert len(passes) == 9 and [p[2] for p in passes[-4:]] == [11, 100, 11, 97]
        assert passes[-1][-1] != passes[-5][-1]
        params = {("paint", "ai_detail_seed"): 0}
        g.render({"frame": Image.new("RGBA", (48, 32), "red")}, context=SimpleNamespace(frame=3, beat=2.2),
                 parameter_values=params)
        assert len(passes) == 10 and passes[-1][2] == 0
        assert g.rastermoves_reports()["paint"]["ai_structure_seed"] == 11


def test_prompt_mix_regenerates_both_stages_with_constant_input_and_no_pixel_dissolve(passes):
    ramp = dict(keys=[dict(time=0, value=0), dict(time=2/60, value=1)])
    spec = graph(ai_structure_seed=13, ai_detail_seed=15, ai_seed_fade_frames=12,
                 ai_ramps=dict(ai_prompt_mix=ramp))
    spec["nodes"][1]["rastermoves"]["refinement"]["options"]["prompt_to"] = "stained glass"
    before = deepcopy(spec)
    with closing(EffectGraph(spec)) as g:
        for i in range(3):
            draw(g, i, value=100 + i)
            assert len(passes) == (i + 1) * 4
            assert [row[3] for row in passes[-4:]] == [i/2] * 4
            assert [row[2] for row in passes[-4:]] == [13, 100, 13, 15]
            assert passes[-4][-1] == passes[0][-1]
            row = g.rastermoves_reports()["paint"]
            assert row["seed_fade_progress"] == 1 and not row["reused_structure"]
            assert row["history"] == ("fresh" if i == 0 else "reprompted")
        draw(g, 3)
        assert len(passes) == 12
        assert spec == before


def test_prompt_motion_replaces_frame_hold_and_recovers_authored_mix(passes):
    spec = graph(ai_reference="frame")
    spec["nodes"][1]["rastermoves"]["refinement"]["options"].update(prompt_to="glass", prompt_mix=.25)
    with closing(EffectGraph(spec)) as g:
        draw(g, 0)
        for i in (1, 2):
            g.render({"frame": Image.new("RGBA", (48, 32), (36, 70, 80))}, context=SimpleNamespace(frame=i),
                     parameter_values={("paint", "ai_prompt_mix"): .7})
        draw(g, 3)
        assert [p[3] for p in passes] == [.25]*4 + [.7]*4 + [.25]*4


def test_reject_unavailable_stages_weights_and_ambiguous_prompt_mix():
    for config in (dict(ai_prompt_mix=.5), dict(ai_detail_seed=-1), dict(ai_structure_seed=float("inf")),
                   dict(ai_detail_seed_sequence={"every_beats": 0})):
        with pytest.raises(ValueError):
            EffectGraph(graph(**config))
    spec = graph(ai_prompt_mix=1)
    opts = spec["nodes"][1]["rastermoves"]["refinement"]["options"]
    opts.update(prompt_to="glass", prompt_strength=.3)
    with pytest.raises(ValueError, match="strengths"):
        EffectGraph(spec)
    spec = graph(ai_detail_seed=1)
    spec["nodes"][1]["rastermoves"]["lod_depth_settings"]["2"]["detail_strength"] = 0
    with pytest.raises(ValueError, match="final detail"):
        EffectGraph(spec)


def test_continuous_positions_reach_both_refinements_without_a_pixel_fade(passes):
    spec = graph(ai_structure_seed=4.25, ai_detail_seed=6.75,
                 ai_structure_seed_sequence={"every_frames": 4}, ai_detail_seed_sequence={"every_beats": 1})
    with closing(EffectGraph(spec)) as g:
        for i in range(4):
            draw(g, i, beat=i / 8)
            pos = 4.25 + i / 4
            assert [row[2] for row in passes[-4:]] == [pos, 100, pos, 6.75 + i / 8]
            assert g.rastermoves_reports()["paint"]["seed_fade_progress"] == 1
        draw(g, 1, beat=1 / 8)
        assert [row[2] for row in passes[-4:]] == [4.5, 100, 4.5, 6.875]


def test_detail_keyframes_interpolate_by_default_and_refresh_only_texture(passes):
    seq = dict(keys=[dict(frame=0, seed=1842), dict(frame=4, seed=1843)])
    with closing(EffectGraph(graph(ai_detail_seed_sequence=seq))) as g:
        for i in range(5):
            draw(g, i)
        assert len(passes) == 8
        assert [row[2] for row in passes[-5:]] == [1842, 1842.25, 1842.5, 1842.75, 1843]
        assert len(set(row[-1] for row in passes[-5:])) == 1
        draw(g, 5, 17.75)
        assert [row[2] for row in passes[-4:]] == [17.75, 17.75, 17.75, 1843]


def test_live_motion_does_not_snap_to_integer_seeds(project, passes):
    data = deepcopy(project.data)
    data["effect_graph"] = graph()
    data["effect_graph_controls"] = [
        dict(id="seed", node="paint", property="ai_detail_seed", motion=dict(kind="named", pattern="circle",
             interpolate=True), axis="x", range=[1842, 1843])]
    with closing(Compositor(Project(data, project.base))) as c:
        for j in range(4):
            c.frame(j, apply_quality=False)
        assert any(1842 < row[2] < 1843 for row in passes)


def test_fractional_step_and_easing_preserve_endpoint_anchors(passes):
    with closing(EffectGraph(graph(ai_seed=2, ai_seed_sequence=dict(every_frames=4, step=-.5,
                                                                   interpolation="smoothstep")))) as g:
        for i in (0, 1, 4):
            draw(g, i)
        assert [row[2] for row in passes[::4]] == [2, 1.921875, 1.5]

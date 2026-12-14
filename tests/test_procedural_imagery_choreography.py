"""Beat-clock acceptance for field tracks, lattice clocks and timed native inputs."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.cellular_automata import ca_surface
from framerudiments.effect_graph import EffectGraph
from framerudiments.timeline import BeatClock
from test_effect_graph_fields_project import configured, project
from test_music_motion import record

# Re-export the shared pytest fixture without redefining its file checks.
__all__ = ["project"]


def ctx(beat, source=None):
    return SimpleNamespace(beat=beat, source_beat=beat if source is None else source)


def graph(kind="ca_life", routine=None, **params):
    node = dict(id="f", type="procedural_field", inputs=["background"], field_type=kind, **params)
    if routine is not None:
        node["field_choreography"] = routine
    return EffectGraph({"nodes": [dict(id="background", type="source"), node], "output": "f"})


def test_closed_fractal_track_follows_variable_source_beat_not_seconds():
    g = graph("julia", dict(clock="source", tracks=[
        dict(property="field_julia_phase", origin_beat=1, period_beats=2,
             keyframes=[[0, -1], [1, 1]]),
        dict(property="field_julia_zoom", period_beats=2,
             keyframes=[[0, 1], [.5, 1.5], [1, 1]]),
    ]), field_julia_orbit_radius=.2)
    clock = BeatClock(beats=[0, .25, .85, 1.05, 2.0, 2.4, 2.75])
    source = {"background": Image.new("RGBA", (80, 64))}
    a = ctx(73, clock.beat_at(.25))
    b = ctx(74, clock.beat_at(1.05))
    c = ctx(89, clock.beat_at(2.4))
    assert g._resolved_configs(context=a)["f"]["field_julia_phase"] == -1
    assert g.render(source, context=a).tobytes() == g.render(source, context=b).tobytes()
    assert g.render(source, context=a).tobytes() == g.render(source, context=c).tobytes()
    mid = ctx(0, clock.beat_at(.85))
    assert g._resolved_configs(context=mid)["f"]["field_julia_phase"] == 0
    assert g.render(source, context=a).tobytes() != g.render(source, context=mid).tobytes()
    assert g._resolved_configs({("f", "field_julia_zoom"): 2}, a)["f"]["field_julia_zoom"] == 2


@pytest.mark.parametrize("mode,final", [("loop", 0), ("hold", 4)])
def test_generation_clock_holds_subframes_and_wraps_or_finishes(mode, final):
    g = graph(routine=dict(automaton=dict(origin_beat=1, step_beats=.25, steps=4, mode=mode)))
    samples = [-.5, 1, 1.24, 1.25, 1.51, 1.999, 2, 20]
    expected = [0, 0, 0, 1, 2, 3, final, final]
    assert [g._resolved_configs(context=ctx(v))["f"]["field_ca_generation"] for v in samples] == expected
    with pytest.raises(ValueError, match="owns field_ca_generation"):
        g.validate_control_target("f", "field_ca_generation")


@pytest.mark.parametrize("family,stamp,coordinate", [
    ("ca_elementary", [[2, 1]], (7, 2)),
    ("ca_life", [[2, 3, 1]], (3, 2)),
    ("ca_life_3d", [[2, 3, 4, 1]], (3, 2)),
    ("ca_reaction_diffusion_1d", [[2, 1]], (7, 2)),
    ("ca_reaction_diffusion", [[2, 3, 1]], (3, 2)),
    ("ca_reaction_diffusion_3d", [[2, 3, 4, 1]], (3, 2)),
    ("ca_langton_ant", [[2, 3, 1]], (3, 2)),
])
def test_injection_appears_on_next_generation_in_every_engine(family, stamp, coordinate):
    g = graph(family, dict(automaton=dict(step_beats=.25, steps=8, inputs=[
        dict(beats=[.31], cells=stamp)])), field_ca_initial=[], field_ca_width=8,
        field_ca_height=8, field_ca_depth=9, field_ca_view="slice", field_ca_slice=.5)
    before = g._resolved_configs(context=ctx(.499))["f"]
    on = g._resolved_configs(context=ctx(.5))["f"]
    after = g._resolved_configs(context=ctx(.75))["f"]
    assert "_field_ca_injections" not in before
    assert ca_surface(before)[coordinate] == 0
    assert ca_surface(on)[coordinate] > 0
    assert ca_surface(g._resolved_configs(context=ctx(2))["f"])[coordinate] == 0
    assert np.array_equal(ca_surface(on), ca_surface(g._resolved_configs(context=ctx(.5))["f"]))
    assert after["field_ca_generation"] == 3


def test_stamps_propagate_and_last_write_wins_in_chronological_order():
    g = graph("ca_life", dict(automaton=dict(step_beats=.25, inputs=[
        dict(beats=[.49], cells=[[2, 3, 0]]),
        dict(beats=[.26], cells=[[2, 3, 1], [3, 3, 1], [4, 3, 1], [5, 3, 1]]),
    ])), field_ca_initial=[])
    at = ca_surface(g._resolved_configs(context=ctx(.5))["f"])
    assert not at[3, 2] and at.sum() == 3
    later = ca_surface(g._resolved_configs(context=ctx(.75))["f"])
    assert set(map(tuple, np.argwhere(later))) == {(2, 4), (3, 4), (4, 4)}


def test_pinned_native_peak_and_named_motion_inject_in_real_compositor(project):
    ref = record(project.base)
    routine = dict(automaton=dict(step_beats=.25, steps=16, mode="hold", inputs=[
        dict(signal=dict(motion=dict(kind="analysis", file=ref, axes=["peak"], interpolate=False),
                         axis="level", threshold=.6, release=-.5), cells=[[3, 4, 1]]),
        dict(signal=dict(motion=dict(kind="named", pattern="circle"), axis="x",
                         threshold=.7, release=-.5, fire_at_start=True), cells=[[9, 8, 1]]),
    ]))
    p = configured(project, dict(field_type="ca_life", field_ca_initial=[], field_choreography=routine), [])
    initial = deepcopy(p.data)
    with closing(Compositor(p)) as comp:
        cfgs = [comp.effect_graph._resolved_configs(context=comp.context(n))["f"] for n in (0, 29, 30, 37, 40)]
        events = lambda row: row.get("_field_ca_injections", ())  # noqa: E731
        assert all(not any((3, 4, 1) in cells for _, cells in events(cfg)) for cfg in cfgs[:2])
        assert any((3, 4, 1) in cells for _, cells in events(cfgs[-1]))
        assert any((9, 8, 1) in cells for _, cells in events(cfgs[-1]))
        assert any(pin["sha256"] == ref["sha256"] for pin in p.inputs)
        images = {n: comp.frame(n, apply_quality=False)[0].tobytes() for n in (0, 29, 30, 37, 40)}
        assert len(set(images.values())) > 1
    with closing(Compositor(Project(initial, project.base))) as cold:
        for n in reversed(images):
            assert cold.frame(n, apply_quality=False)[0].tobytes() == images[n]
    assert p.data == initial


def test_native_property_modulation_combines_with_the_beat_track(project):
    routine = dict(tracks=[dict(property="field_value", period_beats=2,
                                keyframes=[[0, .2], [.5, .6], [1, .2]])])
    p = configured(project, dict(field_type="constant", field_choreography=routine), [
        dict(node="f", property="field_value", motion=dict(kind="beat-envelope"),
             axis="pulse", range=[0, .25], combine="add")])
    with closing(Compositor(p)) as comp:
        f = p.fps // 2  # one beat at the demo's 120 BPM
        context = comp.context(f)
        values = comp.effect_graph_controls.values(context, comp.effect_graph)
        assert values[("f", "field_value")] == pytest.approx(.85)
        assert comp.frame(f, apply_quality=False)[0].getpixel((0, 0))[:3] == (217, 217, 217)


def test_source_vs_continuous_repeat_semantics(project):
    p = configured(project, dict(field_type="ca_elementary", field_ca_initial=[],
                                 field_choreography=dict(clock="source", automaton=dict(
                                     step_beats=.25, mode="hold", steps=30, inputs=[
                                         dict(beats=[0], cells=[[2, 1]])]))), [])
    p.data["audio"].update(repeats=2, end_sample=p.sample_rate)
    p = Project(p.data, p.base)
    with closing(Compositor(p)) as comp:
        graph = comp.effect_graph
        first = graph._resolved_configs(context=comp.context(0))["f"]
        second = graph._resolved_configs(context=comp.context(p.fps))["f"]
        assert first == second
    p.data["effect_graph"]["nodes"][1]["field_choreography"]["clock"] = "continuous"
    p = Project(p.data, p.base)
    with closing(Compositor(p)) as comp:
        second = comp.effect_graph._resolved_configs(context=comp.context(p.fps))["f"]
        assert second["field_ca_generation"] == 8


@pytest.mark.parametrize("routine,message", [
    (dict(clock="free", automaton={}), "clock"),
    (dict(automaton=dict(step_beats=0)), "step"),
    (dict(automaton=dict(steps=513)), "steps"),
    (dict(automaton=dict(inputs=[dict(beats=[0], signal={}, cells=[[2, 2, 1]])])), "exactly one"),
    (dict(automaton=dict(inputs=[dict(beats=[0], cells=[[999, 2, 1]])])), "outside the lattice"),
    (dict(automaton=dict(inputs=[dict(beats=[0], cells=[[2, 2, 2]])])), "state"),
    (dict(tracks=[dict(property="field_type", keyframes=[[0, 1], [1, 2]])]), "numeric"),
    (dict(tracks=[dict(property="field_phase", keyframes=[[0, 1], [0, 2]])]), "increase"),
])
def test_reject_malformed_choreography_at_admission(routine, message):
    with pytest.raises(ValueError, match=message):
        graph(routine=routine)

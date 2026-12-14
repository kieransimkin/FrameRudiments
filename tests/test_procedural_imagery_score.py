"""Swung subdivisions, recurring accents and fixture-pinned section restarts."""
from contextlib import closing

import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.cellular_automata import ca_surface
from framerudiments.field_choreography import Lattice
from framerudiments.timeline import BeatClock
from test_effect_graph_fields_project import configured, project
from test_procedural_imagery_choreography import ctx, graph

__all__ = ["project"]


@pytest.mark.parametrize("steps", [3, 4, 5, 8])
@pytest.mark.parametrize("mode", [False, True])
def test_swing_is_invertible_at_boundaries_and_does_not_move_cycle_starts(steps, mode):
    lattice = Lattice(.25, .5, steps, mode, 1/3)
    for i in range(22 if mode else steps + 1):
        cycle, step = divmod(i, steps) if mode else (0, i)
        boundary = lattice.boundary(cycle, step)
        if step == 0:
            assert boundary == .25 + cycle * steps * .5
        assert lattice.position(boundary) == (cycle, step)
        assert lattice.position(boundary, snap=True) == (cycle, step)
        if i:
            assert lattice.position(boundary - 1e-6, snap=True) == (cycle, step)
            assert lattice.position(boundary - 1e-6) != (cycle, step)


def test_swung_input_and_generation_share_variable_tempo_boundary():
    clock = BeatClock(beats=[0, .3, .6, 1.2, 1.5])
    # beat 2 + 2/3 lies 0.4 seconds after the third measured anchor.
    lattice = graph(routine=dict(automaton=dict(step_beats=.5, swing=1/3, steps=8, inputs=[
        dict(beats=[2.5], cells=[[2, 3, 1]])])), field_ca_initial=[])
    before = lattice._resolved_configs(context=ctx(clock.beat_at(.99)))["f"]
    hit = lattice._resolved_configs(context=ctx(clock.beat_at(1.0)))["f"]
    assert before["field_ca_generation"] == 4 and ca_surface(before)[3, 2] == 0
    assert hit["field_ca_generation"] == 5 and ca_surface(hit)[3, 2] == 1


def test_track_accents_stretch_the_midpoint_and_ping_pong_returns():
    score = graph("constant", dict(tracks=[dict(property="field_value", period_beats=1,
        playback="ping_pong", swing=1/3, accents=[1, .5, 0],
        keyframes=[[0, .2], [1, 1]])]))
    actual = [score._resolved_configs(context=ctx(beat))["f"]["field_value"]
              for beat in (0, .5, 2/3, 1, 1 + 2/3, 2.5, 3)]
    assert actual == pytest.approx([.2, .5, .6, .6, .4, .2, 1.])
    muted = graph("constant", dict(tracks=[dict(property="field_value",
        interpolation="smoothstep", keyframes=[[0, 0], [1, 1]])]))
    assert muted._resolved_configs(context=ctx(.25))["f"]["field_value"] == pytest.approx(.15625)


def test_beat_restart_rephases_tracks_and_drops_stamp_pending_across_boundary():
    score = graph(routine=dict(restart=dict(beats=[1.1]), tracks=[
        dict(property="field_gamma", period_beats=4, keyframes=[[0, 1], [1, 2]])],
        automaton=dict(step_beats=.5, steps=8, mode="hold", inputs=[
            dict(beats=[1.05], cells=[[2, 3, 1]]),
            dict(beats=[1.1], cells=[[4, 3, 1]]),
        ])), field_ca_initial=[])
    before = score._resolved_configs(context=ctx(1.09))["f"]
    restart = score._resolved_configs(context=ctx(1.1))["f"]
    later = score._resolved_configs(context=ctx(1.6))["f"]
    assert before["field_ca_generation"] == 2 and before["field_gamma"] > 1
    assert restart["field_ca_generation"] == 0 and restart["field_gamma"] == 1
    assert ca_surface(restart)[3, 4] == 1
    assert all((2, 3, 1) not in stamp for _, stamp in later["_field_ca_injections"])


def test_measured_cue_resolves_restoring_seed_and_native_modulation_base(project):
    p = configured(project, dict(field_type="ca_elementary", field_ca_initial=[],
        field_choreography=dict(restart=dict(cue_labels=["clos*"]),
            tracks=[dict(property="field_gamma", period_beats=8, keyframes=[[0, 1], [1, 2]])],
            automaton=dict(step_beats=.25, steps=24, inputs=[
                dict(cue_labels=["closing"], cells=[[22, 1]]),
                dict(cue_labels=["closing"], offset_beats=.5, cells=[[28, 1]]),
            ]))), [dict(node="f", property="field_gamma", axis="pulse", range=[0, .5],
                         motion=dict(kind="beat-envelope"), combine="add")])
    assert p.cues
    with closing(Compositor(p)) as comp:
        sample = lambda f: comp.effect_graph._resolved_configs(context=comp.context(f))["f"]  # noqa: E731
        a, b, c = sample(119), sample(120), sample(135)
        assert a["field_ca_generation"] == 15
        assert b["field_ca_generation"] == 0
        assert b["_field_ca_injections"] == ((0, ((22, 1),)),)
        assert c["_field_ca_injections"] == ((0, ((22, 1),)), (2, ((28, 1),)))
        controls = comp.effect_graph_controls.values(comp.context(120), comp.effect_graph)
        assert controls[("f", "field_gamma")] == pytest.approx(1.5)
        expected = {f: comp.frame(f, apply_quality=False)[0].tobytes() for f in (119, 120, 135)}
    with closing(Compositor(Project(p.data, p.base))) as other:
        for f in (135, 119, 120):
            assert other.frame(f, apply_quality=False)[0].tobytes() == expected[f]


@pytest.mark.parametrize("scope,count", [("source", 8), ("continuous", 16)])
def test_periodic_grid_repeats_in_selected_scope_and_respects_rests(project, scope, count):
    p = configured(project, dict(field_type="ca_elementary", field_ca_initial=[],
        field_choreography=dict(clock=scope, automaton=dict(step_beats=.5, swing=1/3, steps=32, inputs=[
            dict(grid=dict(every_beats=.5, swing=1/3, accents=[1, 0]), cells=[[2, 1]]),
        ]))), [])
    p.data["audio"]["repeats"] = 2
    p = Project(p.data, p.base)
    with closing(Compositor(p)) as comp:
        program = comp.effect_graph.field_choreography['f']
        assert sum(len(stamps) for stamps in program.cycles.values()) == count
        assert list(program.cycles.values())[0][:2] == ((0, ((2, 1),)), (2, ((2, 1),)))


def test_project_cue_is_required_not_replaced_by_context_text():
    score = graph("constant", dict(restart=dict(cue_labels=["drop*"]), tracks=[
        dict(property="field_value", keyframes=[[0, 0], [1, 1]])]))
    with pytest.raises(ValueError, match="bound project"):
        score.render({"background": Image.new("RGBA", (32, 32))}, context=ctx(4))


@pytest.mark.parametrize("routine", [
    dict(automaton=dict(swing=.9)),
    dict(automaton=dict(inputs=[dict(grid=dict(accents=[]), cells=[[1, 1, 1]])])),
    dict(automaton=dict(inputs=[dict(cue_labels=[""], cells=[[1, 1, 1]])])),
    dict(automaton=dict(inputs=[dict(beats=[0], offset_beats=33, cells=[[1, 1, 1]])])),
    dict(tracks=[dict(property="field_gamma", accents=[2], keyframes=[[0, 1], [1, 2]])]),
])
def test_new_score_options_are_validated(routine):
    with pytest.raises(ValueError):
        graph(routine=routine)

"""Quantized transition edits keep CA state, seeded randomness and exact seeks."""
from contextlib import closing

import numpy as np
import pytest

from framerudiments import Compositor, Project
from framerudiments.cellular_automata import (
    ca_surface, elementary_step, forest_step, reaction_step, reversible_step,
)
from test_effect_graph_fields_project import configured, project
from test_procedural_imagery_choreography import ctx, graph
from test_music_motion import record

__all__ = ["project"]


def state(render_graph, beat):
    return render_graph._resolved_configs(context=ctx(beat))["f"]


def test_one_dimensional_rules_change_only_the_next_row_and_can_restore():
    g = graph("ca_elementary", dict(automaton=dict(step_beats=.25, steps=16, inputs=[
        dict(beats=[1.25], cells=[[6, 1]])],
        rule_changes=[
            dict(beats=[.51], values=dict(field_ca_elementary_rule=0)),
            dict(beats=[1.25], values=dict(field_ca_elementary_rule=None)),
        ])), field_ca_elementary_rule=90, field_ca_width=13, field_ca_height=10, field_ca_initial=[[6, 1]])
    history = ca_surface(state(g, 1.5))
    controls = ca_surface(state(g, .75))
    assert controls[-1].sum() > 0
    np.testing.assert_array_equal(history[-7:-3], controls[-4:])
    assert history[-3].sum() == 0
    seeded = np.zeros(13, dtype=np.uint8)
    seeded[6] = 1
    np.testing.assert_array_equal(history[-2:], [seeded, elementary_step(seeded, 90, False)])


def test_reversible_rule_switch_keeps_both_history_rows():
    g = graph("ca_reversible", dict(automaton=dict(step_beats=1, rule_changes=[
        dict(beats=[1], values=dict(field_ca_elementary_rule=90))
    ])), field_ca_elementary_rule=30, field_ca_width=11, field_ca_height=8, field_ca_initial=[[5, 1]])
    previous = np.zeros(11, dtype=np.uint8)
    initial = previous.copy()
    initial[5] = 1
    n1 = reversible_step(previous, initial, 30, False)
    n2 = reversible_step(initial, n1, 90, False)
    n3 = reversible_step(n1, n2, 90, False)
    np.testing.assert_array_equal(ca_surface(state(g, 3))[-4:], [initial, n1, n2, n3])


def test_life_rule_freezes_existing_oscillator_then_resumes_without_reseeding():
    g = graph("ca_life", dict(automaton=dict(step_beats=.5, steps=8, rule_changes=[
        dict(beats=[.36], values=dict(field_ca_birth_mask=0, field_ca_survival_mask=511)),
        dict(beats=[1.5], values=dict(field_ca_birth_mask=None, field_ca_survival_mask=None)),
    ])), field_ca_width=10, field_ca_height=10, field_ca_initial=[[3, 4, 1], [4, 4, 1], [5, 4, 1]])
    horizontal, vertical = ca_surface(state(g, 0)), ca_surface(state(g, .5))
    assert not np.array_equal(horizontal, vertical)
    for beat in (1.49, .5, 1, 1.5):
        np.testing.assert_array_equal(ca_surface(state(g, beat)), vertical)
    np.testing.assert_array_equal(ca_surface(state(g, 2)), horizontal)
    np.testing.assert_array_equal(ca_surface(state(g, 4)), horizontal)
    assert "_field_ca_rule_changes" not in state(g, 4)


def test_three_dimensional_reaction_changes_parameters_on_existing_concentrations():
    g = graph("ca_reaction_diffusion_3d", dict(automaton=dict(step_beats=.5, rule_changes=[
        dict(beats=[.5], values=dict(field_ca_feed=.09, field_ca_kill=.03, field_ca_diffusion_u=0))
    ])), field_ca_initial=[[2, 3, 3, 1]], field_ca_width=7, field_ca_height=8, field_ca_depth=7,
        field_ca_view="slice", field_ca_slice=.5)
    seed = np.zeros((7, 8, 7))
    seed[3, 3, 2] = 1.
    u, v = reaction_step(1-.5*seed, .25*seed, feed=.035, kill=.059, diffusion_u=.16, diffusion_v=.08, wrap=False)
    np.testing.assert_allclose(ca_surface(state(g, .5)), np.clip(3*v[3], 0, 1), atol=0, rtol=0)
    _, v = reaction_step(u, v, feed=.09, kill=.03, diffusion_u=0, diffusion_v=.08, wrap=False)
    np.testing.assert_allclose(ca_surface(state(g, 1)), np.clip(3*v[3], 0, 1), atol=0, rtol=0)


def test_stochastic_rule_edits_do_not_restart_the_prng():
    cells = [[x, y, 1] for y in range(7) for x in range(7)]
    cells[-1][-1] = 2
    g = graph("ca_forest_fire", dict(automaton=dict(step_beats=.25, rule_changes=[
        dict(beats=[.5], values=dict(field_ca_fire_lightning=.18, field_ca_fire_growth=.51)),
    ])), field_seed=43, field_ca_initial=cells, field_ca_width=7, field_ca_height=7)
    rng = np.random.Generator(np.random.PCG64(43 ^ 0x9E3779B9))
    grid = np.ones((7, 7), dtype=np.uint8)
    grid[-1, -1] = 2
    for i in range(5):
        grid = forest_step(grid, .016 if i < 2 else .51, .001 if i < 2 else .18,
                           rng, wrap=False, neighborhood="moore")
    np.testing.assert_array_equal(ca_surface(state(g, 1.25)), np.array([0., .46, 1.])[grid])


def test_cue_and_native_peak_rule_changes_render_identically_on_cold_seek(project):
    ref = record(project.base)
    p = configured(project, dict(field_type="ca_elementary", field_ca_initial=[[21, 1]],
        field_choreography=dict(clock="source", automaton=dict(step_beats=.125, mode="hold", steps=64,
            rule_changes=[
                dict(signal=dict(motion=dict(kind="analysis", file=ref, axes=["peak"], interpolate=False),
                                 axis="level", threshold=.7, release=-.5),
                     values=dict(field_ca_elementary_rule=90)),
                dict(cue_labels=["closing"], values=dict(field_ca_elementary_rule=220)),
            ]))), [])
    with closing(Compositor(p)) as comp:
        program = comp.effect_graph.field_choreography["f"]
        assert program.rule_cycles[(0, 0)] == (
            (8, (("field_ca_elementary_rule", 90),)), (32, (("field_ca_elementary_rule", 220),)))
        assert any(pin["sha256"] == ref["sha256"] for pin in p.inputs)
        hashes = {n: comp.frame(n, apply_quality=False)[0].tobytes() for n in (20, 33, 120, 137)}
        assert len(set(hashes.values())) == len(hashes)
    with closing(Compositor(Project(p.data, p.base))) as other:
        for n in reversed(hashes):
            assert other.frame(n, apply_quality=False)[0].tobytes() == hashes[n]


def test_events_at_same_tick_compose_then_validate_the_new_rule():
    g = graph("ca_life", dict(automaton=dict(step_beats=.5, rule_changes=[
        dict(beats=[.1], values=dict(field_ca_neighborhood="orthogonal", field_ca_survival_mask=0)),
        dict(beats=[.2], values=dict(field_ca_birth_mask=4)),
    ])), field_ca_birth_mask=64)
    assert ca_surface(state(g, 1)).shape == (64, 64)
    bad = graph("ca_life", dict(automaton=dict(step_beats=.5, rule_changes=[
        dict(beats=[.1], values=dict(field_ca_neighborhood="orthogonal")),
    ])), field_ca_birth_mask=64)
    with pytest.raises(ValueError, match="impossible neighbor"):
        state(bad, 1)


def test_pending_rule_drops_at_cue_restart_and_swing_moves_the_transition_boundary():
    g = graph("ca_life", dict(restart=dict(beats=[1.4]), automaton=dict(step_beats=.5, swing=1/3, steps=10,
        rule_changes=[
            dict(beats=[.5], values=dict(field_ca_birth_mask=0)),
            dict(beats=[1.39], values=dict(field_ca_survival_mask=0)),
        ])))
    assert "_field_ca_rule_changes" not in state(g, .65)
    assert state(g, 2/3)["_field_ca_rule_changes"] == ((1, (("field_ca_birth_mask", 0),)),)
    assert "_field_ca_rule_changes" not in state(g, 2)


@pytest.mark.parametrize("mask", [
    {"field_ca_width": 64}, {"field_ca_initial": []}, {"field_ca_states": 12}, {"field_type": "ca_highlife"},
])
def test_rule_changes_cannot_replace_lattice_identity(mask):
    with pytest.raises(ValueError, match="transition properties"):
        graph("ca_life", dict(automaton=dict(rule_changes=[dict(beats=[1], values=mask)])))

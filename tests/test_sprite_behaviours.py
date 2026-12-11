"""Behaviour laws, typed recipe generation, and the native compositor contract."""

from dataclasses import replace
import json
import math

import pytest

from framerudiments.cli import main
from framerudiments.sprite_behaviours import (
    MODES, FORMATIONS, FIELDS, Neighborhood, Obstacle, Route, avoidance_force, field_force,
    formation_offset, mix_forces, phase_step, social_force, vicsek_noise,
)
from framerudiments.sprite_group_controls import PREY, behaviour_catalogue, defaults
from framerudiments.sprite_groups import Body
import test_sprite_groups as shared
from test_sprite_groups import binding, compositor

fixture = shared.fixture


def test_neighbour_selection_metric_topological_view_cohort_and_wrap():
    a, b, c, d = Body(.08, .5, 1., 0.), Body(.24, .5, 0., 1.), Body(.62, .5, 1., 0.), Body(.98,.5,1.,0.)
    graph = Neighborhood(tuple(enumerate((a,b,c,d))), .25, (1,1))
    groups = [1,1,2,2]
    st = dict(defaults(PREY), perception_radius=.25)
    def seen(**options):
        return [p[0] for p in graph.near(0, a, {**st, **options}, groups)]
    assert seen() == [1]
    assert seen(neighbour_mode="topological", neighbours=2) == [1,2]
    assert seen(neighbour_mode="hybrid", boundary="wrap", neighbours=2) == [3,1]
    assert seen(neighbour_mode="hybrid", boundary="wrap", field_of_view=70) == [1]
    assert seen(boundary="wrap", social_scope="other") == [3]
    assert {i for i, *_ in graph.collisions(0, a, True)} == {1,2,3}


def test_zonal_repulsion_morse_and_heading_are_separate():
    self = Body(.2,.5,0.,0.)
    neighbour = Body(.23,.5,0.,1.)
    close = [(1, neighbour, .03, 0., .03**2)]
    st = dict(defaults(PREY), separation_radius=.07, cohesion=3, alignment=4, separation=1)
    x,y = social_force(self, close, dict(st, zone_weight=1), 0)
    assert x < 0 and y == 0
    clean = dict(st, cohesion=0, alignment=0, separation=0, morse_strength=2)
    assert social_force(self, close, clean, 0)[0] < 0
    far = [(1, replace(neighbour, x=.5), .3, 0., .09)]
    assert social_force(self, far, clean, 0)[0] > 0
    x,y = social_force(self, far, dict(clean, morse_strength=0, vicsek_strength=3), 0)
    assert x == 0 and y > 0
    assert vicsek_noise(21,4,31) == vicsek_noise(21,4,31) != vicsek_noise(21,4,32)


def test_phase_coupling_and_beat_lock():
    a, b = Body(.2,.3,.1,0,oscillator=.1), Body(.3,.3,.1,0,oscillator=1.)
    near = [(1,b,.1,0,.01)]
    st = dict(defaults(PREY), phase_rate=0, phase_sync=4)
    phase = phase_step(a, near, st, 0, 1/60)
    assert a.oscillator < phase < b.oscillator
    phase = phase_step(a, near, dict(st, phase_sync=0, beat_lock=5), .25, 1/60)
    assert phase > a.oscillator


def test_route_contour_formations_and_field_samples():
    route = Route([(0,0),(1,0),(1,1)], (2,1))
    st = dict(defaults(PREY), route_loop=False, route_speed=1)
    subject = Body(1,.1,.1,0.)
    assert route.target(subject, st, .5) == pytest.approx((1.5,0))
    assert route.target(subject, dict(st,route_mode="ribbon",route_lookahead=.5), 0) == pytest.approx((1.5,0))
    assert route.target(subject, dict(st,route_mode="ribbon",route_lookahead=-.5), 0) == pytest.approx((.5,0))
    assert len({tuple(formation_offset(mode, i, 11) for i in range(11)) for mode in FORMATIONS}) == len(FORMATIONS)
    assert len({field_force(subject, dict(st, field_mode=m, field_strength=1, field_rate=.6), 3.2, (2,1))
                for m in FIELDS}) == len(FIELDS)
    with pytest.raises(ValueError, match="nonzero"):
        Route([(0,0),(0,0)], (1,1))


def test_predictive_avoidance_and_priority_budget():
    agent = Body(0,.5,1,0)
    other = Body(.7,.5,-1,0)
    pair = [(1,other,.7,0,.49)]
    st = dict(defaults(PREY), collision_horizon=.6, collision_strength=3,
              obstacle_strength=4, obstacle_horizon=.8)
    assert avoidance_force(agent, pair, st, (), 0)[1] != 0
    fx, fy = avoidance_force(agent, (), st, [Obstacle(.55,.5,.15)], 0)
    assert fy != 0 and math.hypot(fx,fy) > 0
    assert mix_forces((-8,1), (3,0), 5, "priority") == pytest.approx((3,1))
    assert mix_forces((-8,1), (3,0), 5, "weighted")[0] < 0


def test_all_presets_integrate_distinct_finite_states_from_same_seed(fixture):
    trajectories = set()
    for mode in MODES:
        comp = compositor(fixture, dict(mode=mode, count=8))
        try:
            layer = comp.layers[0]
            state = layer._state(56)
            snapshot = tuple((round(b.x, 7), round(b.y, 7), round(b.vx, 7), round(b.vy, 7)) for b in state.bodies)
            assert all(math.isfinite(value) for body in snapshot for value in body), mode
            assert snapshot not in trajectories, mode
            trajectories.add(snapshot)
            image = comp.frame(28)[0]
            assert comp.frame_reports()["group"]["bounds"] and image.getbbox()
            layer._state(5)
            assert layer._state(56) == state
        finally:
            comp.close()


def test_research_controls_bind_per_individual_and_replay_across_substeps(fixture):
    cfg = dict(mode="morse-mill", obstacles=[dict(center=[.5,.5],radius=.08)],
               controls=dict(obstacle_strength=4,rule_mix="priority",acceleration_limit=4),
               modulations=[binding("style.mode", choices=["morse-mill","murmuration"])],
               individuals=[dict(index=2, controls=dict(cohort=1, social_scope="other"),
                   modulations=[binding("style.formation_strength", range=[.15,3]),
                                binding("style.formation", choices=["ring","vee"]),
                                binding("style.phase_sync", range=[1,4])])])
    a = compositor(fixture, cfg, render_quality=dict(temporal_samples=4))
    b = compositor(fixture, cfg, render_quality=dict(temporal_samples=4))
    try:
        for f in range(27):
            expected = a.frame(f)[0]
        assert b.frame(26)[0].tobytes() == expected.tobytes()
        row = b.frame_reports()["group"]["individuals"]["style.2"]
        assert row["controls"]["cohort"] == 1
        assert "style.formation" in row["modulations"]
        group = a.layers[0]
        # When a native driver changes the profile, a previous preset's
        # extra rules must not leak into the new one.
        alternate = next(group._style(t)[0] for t in range(90) if group._style(t)[0]["mode"] == "murmuration")
        assert not alternate["morse_strength"] and alternate["neighbours"] == 7
        assert alternate["obstacle_strength"] == 4
    finally:
        a.close()
        b.close()


def test_cli_generates_repeatable_native_recipe_objects(fixture, tmp_path):
    path = tmp_path / "recipes.json"
    assert main(["sprite-behaviours","--generate","128","--seed","42","--output",str(path)]) == 0
    output = json.loads(path.read_text(encoding="utf8"))
    assert len(output["presets"]) == 32 and len(output["generated"]) == 128
    assert output == behaviour_catalogue(128,42) != behaviour_catalogue(128,43)
    all_recipes = behaviour_catalogue(256,42)["generated"]
    assert len({tuple(obj["parents"]) for obj in all_recipes}) == 256
    for obj in all_recipes:
        assert obj["controls"]["separation_radius"] <= obj["controls"]["perception_radius"]
        assert all(k in PREY for k in obj["controls"])
    for obj in output["generated"][:6]:
        scene = compositor(fixture, dict(mode=obj["mode"],controls=obj["controls"]))
        try:
            assert scene.frame(9)[0].getbbox()
        finally:
            scene.close()

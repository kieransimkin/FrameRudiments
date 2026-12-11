"""Particle graphs use exact clock events, replayable paths and bounded work."""
from contextlib import closing
from copy import deepcopy
from fractions import Fraction

from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.io import sha256
from test_sprite_groups import fixture  # noqa: F401 - fixture


def node(**kwargs):
    return dict(style=dict(burst_count=1, opacity=1, lifetime=1.4, size=5, fade_in=0,
                           fade_out=0, emitter_x=.5, emitter_y=.76, spread=0, direction=-90,
                           gravity=0, drag=0, speed=.8, speed_variance=0, turbulence=0,
                           size_growth=0, colour="white", secondary_colour="white"), **kwargs)


def layer(nodes, schedule=None):
    return dict(id="fx", type="emitter", kind="particles", bounds=[0,0,240,150],
                style=dict(seed=8), program=dict(root="root", schedule=schedule or dict(beats=[1]), nodes=nodes))


def make(fixture, settings, **overrides):  # noqa: F811
    data, _, _, root = fixture
    return Project(dict(data, layers=[settings], **overrides), root)


def test_downbeat_apex_reports_once_and_mesh_replays_after_seek(fixture):  # noqa: F811
    ascent = node(trail=dict(seconds=.3, samples=8), children=[dict(event="apex", node="stars")])
    ascent["style"].update(gravity=1.6)
    burst = node(region=dict(shape="ring", radius=.08))
    burst["style"].update(burst_count=6, speed=.18, spread=360)
    shot = make(fixture, layer(dict(root=ascent, stars=burst)))
    with closing(Compositor(shot)) as timeline, closing(Compositor(shot, layer_cache=False)) as cold:
        for frame in range(30):
            timeline.frame(frame)
        assert not timeline.frame_reports()["fx"]["events"]
        expected = timeline.frame(30)[0].tobytes()
        report = timeline.frame_reports()["fx"]
        assert report["events"] == {"apex":1}
        assert report["active"] == 7
        assert report["births"] == 0
        assert cold.frame(30)[0].tobytes() == expected
        cold.frame(64)
        cold.frame(19)
        assert cold.frame(30)[0].tobytes() == expected
        timeline.frame(31)
        assert timeline.frame_reports()["fx"]["events"] == {}


def test_impact_truncates_parent_and_children_inherit_contact(fixture):  # noqa: F811
    strike = node(impact_y=.8, children=[dict(event="impact", node="splash", inherit_velocity=.5),
                                        dict(event="death", node="splash")])
    strike["style"].update(emitter_y=.3, direction=90, speed=1.)
    splash = node(region=dict(shape="point"))
    splash["style"].update(burst_count=2, speed=0)
    with closing(Compositor(make(fixture, layer(dict(root=strike, splash=splash))))) as owner:
        engine = owner.layers[0].program
        particles, events, count = engine._tree(0, engine.roots[0])
        parent, *kids = particles
        assert count == 1
        assert parent.end == pytest.approx(.5, abs=1e-7)
        assert [(t, tag) for t,tag in events] == [(pytest.approx(1., abs=1e-7), "impact")]
        assert all(child.position[1] == pytest.approx(.8, abs=1e-7) for child in kids)
        assert all(child.velocity[1] == pytest.approx(.5, abs=1e-6) for child in kids)
        owner.frame(30)
        assert owner.frame_reports()["fx"]["active"] == 2


def test_death_children_start_at_endpoint_and_birth_children_are_not_root_counts(fixture):  # noqa: F811
    carrier = node(children=[dict(event="death", node="flash"), dict(event="birth", node="flash")])
    carrier["style"].update(lifetime=.5)
    flash = node()
    flash["style"].update(burst_count=3, speed=0, lifetime=.25)
    with closing(Compositor(make(fixture, layer(dict(root=carrier, flash=flash))))) as owner:
        owner.frame(15)
        assert owner.frame_reports()["fx"]["births"] == 1
        assert owner.frame_reports()["fx"]["events"] == {"birth":1}
        owner.frame(30)
        assert owner.frame_reports()["fx"]["events"] == {"death":1}
        populated, _, _ = owner.layers[0].program._tree(0, .5)
        end_children = [p for p in populated if p.birth == pytest.approx(1.)]
        assert len(end_children) == 3
        assert all(p.position == pytest.approx((.5,.36)) for p in end_children)


@pytest.mark.parametrize("scope,expected", [("source", (.35, 1.35, 2.35)), ("continuous", (.35, 1.35))])
def test_variable_beat_grid_and_nonzero_excerpt_repeats(fixture, scope, expected):  # noqa: F811
    data, _, _, root = fixture
    grid = root/"grid.json"
    grid.write_text('{"beats":[0,0.15,0.45,0.95,1.45,2.0]}', encoding="utf-8")
    # Excerpt 0.1..1.1 gives a noninteger beat duration. The second continuous target
    # is offset by exactly one excerpt's beat length from the first.
    beats = [2.0] if scope == "source" else [2.0, 2.0+3.3-2/3]
    cfg = layer(dict(root=node()), dict(beats=beats, clock=scope))
    p = make(fixture, cfg, clock=dict(beat_grid=dict(path=grid.name, sha256=sha256(grid)),
                                      authority="synthetic", status="synthetic"),
             audio=dict(data["audio"], start_sample=800, end_sample=8800, repeats=3))
    with closing(Compositor(p)) as owner:
        assert p.slice_duration == Fraction(1)
        assert owner.layers[0].program.roots == pytest.approx(expected)


def test_lead_from_timed_cue_and_child_at_apex(fixture):  # noqa: F811
    _, _, _, root = fixture
    lrc = root/"cues.lrc"
    lrc.write_text("[00:01.00][SECTION: DROP]\n[00:03.95][SECTION: BRIDGE]\n",encoding="utf-8")
    charge = node(children=[dict(event="apex", node="flare")])
    charge["style"].update(gravity=1.6)
    p = make(fixture, layer(dict(root=charge, flare=node()), dict(cue_labels=["DROP"], lead_seconds=.5)),
             cues=dict(path=lrc.name, sha256=sha256(lrc)))
    with closing(Compositor(p)) as owner:
        owner.frame(29)
        assert not owner.frame_reports()["fx"]["events"]
        owner.frame(30)
        assert owner.frame_reports()["fx"]["events"] == {"apex":1}


def test_target_pose_preserves_glyph_points_and_path_trails_are_pixel_active(fixture):  # noqa: F811
    points = [[.65,.45],[.75,.55]]
    current = node(motion=dict(kind="target", points=points, arrival=.25))
    current["style"].update(burst_count=2, lifetime=1)
    ordinary = layer(dict(root=current))
    with_trail = deepcopy(ordinary)
    with_trail["program"]["nodes"]["root"]["trail"] = dict(seconds=.45,samples=12,width=.55)
    with closing(Compositor(make(fixture, ordinary))) as base, closing(
        Compositor(make(fixture, with_trail))
    ) as trails:
        actors, _, _ = base.layers[0].program._tree(0, .5)
        for actor, point in zip(actors, points, strict=True):
            assert actor.at(.25, .5) == pytest.approx(point)
        assert base.frame(24)[0].tobytes() != trails.frame(24)[0].tobytes()


def test_node_sprite_samples_song_beat_and_keeps_legacy_sprite_ownership(fixture):  # noqa: F811
    _, _, _, root = fixture
    path = root/"runes.png"
    sheet = Image.new("RGBA", (20,10), "red")
    sheet.paste("cyan", (10,0,20,10))
    sheet.save(path)
    star = node(particle_sprite=dict(path=path.name, sha256=sha256(path)),
                sprite_animation=dict(columns=2, rows=1, cycle_beats=1))
    star["style"].update(speed=0, rotation_randomness=0)
    with closing(Compositor(make(fixture, layer(dict(root=star))))) as owner:
        owner.frame(15)
        assert owner.frame_reports()["fx"]["animation_cells"] == {"0":1}
        owner.frame(23)
        assert owner.frame_reports()["fx"]["animation_cells"] == {"1":1}
        assert str(path) in [pin["path"] for pin in owner.project.inputs]


@pytest.mark.parametrize("bad", ["cycle", "missing", "huge", "empty_targets", "unused", "unbounded_work",
                                 "invalid_link_type", "legacy_emission"])
def test_invalid_particle_graphs_are_rejected(fixture, bad):  # noqa: F811
    nodes = dict(root=node(), child=node())
    nodes["root"]["children"] = [dict(event="birth", node="child")]
    settings = layer(nodes)
    if bad == "cycle":
        nodes["child"]["children"] = [dict(event="death", node="root")]
    elif bad == "missing":
        nodes["root"]["children"][0]["node"] = "ghost"
    elif bad == "huge":
        nodes["child"]["style"]["burst_count"] = nodes["root"]["style"]["burst_count"] = 500
    elif bad == "empty_targets":
        nodes["child"]["motion"] = dict(kind="target", points=[])
    elif bad == "unused":
        nodes["root"]["children"] = []
    elif bad == "unbounded_work":
        nodes["child"]["style"]["burst_count"] = 55
        settings["program"]["schedule"] = {"rate":240}
    elif bad == "invalid_link_type":
        nodes["root"]["children"][0]["event"] = []
    else:
        settings["emission"] = {"mode":"continuous"}
    with pytest.raises(ValueError):
        Compositor(make(fixture, settings))

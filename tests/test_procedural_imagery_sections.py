"""Caption/cue exactness, blended field states and accumulator-free rendering."""
from contextlib import closing

import pytest

from framerudiments import Compositor, Project
from test_effect_graph_fields_project import configured, project
from test_procedural_imagery_choreography import ctx, graph

__all__ = ["project"]


def resolved(g, beat):
    cfg = g._resolved_configs(context=ctx(beat))
    return cfg.get("f", g.nodes["f"].config)


def test_musical_window_fades_with_tracks_and_switches_enum_at_threshold():
    g = graph("constant", dict(
        tracks=[dict(property="field_value", period_beats=1, keyframes=[[0, .2], [.5, .4], [1, .2]])],
        sections=[dict(beats=[1, 3], fade_in_beats=.5, fade_out_beats=.5, easing="linear",
                       values=dict(field_value=.9, field_invert=True))]), field_value=.1)
    samples = [resolved(g, b) for b in (.9, 1, 1.125, 1.25, 1.5, 2.75, 3)]
    assert [row["field_value"] for row in samples] == pytest.approx([.24, .2, .4125, .6, .9, .6, .2])
    assert [row.get("field_invert", False) for row in samples] == [False, False, False, True, True, True, False]
    assert g.nodes["f"].config["field_value"] == .1


def test_priority_and_authored_order_define_overlap():
    g = graph("constant", dict(sections=[
        dict(beats=[0, 8], priority=2, values=dict(field_value=.9)),
        dict(beats=[0, 8], priority=1, values=dict(field_value=.4)),
        dict(beats=[2, 4], priority=2, fade_in_beats=1, easing="linear", values=dict(field_value=.5)),
    ]))
    assert [resolved(g, b)["field_value"] for b in (1, 2.5, 3, 4)] == pytest.approx([.9, .7, .5, .9])


def test_numeric_palette_stop_and_fractal_family_are_section_controls():
    g = graph("julia", dict(sections=[
        dict(beats=[0, 2], fade_in_beats=.5, easing="linear", values={
            "field_type": "mandelbrot", "field_palette.glow.color.r": 200, "field_gamma": .7}),
    ]), field_palette=[dict(id="ink", position=0, color="#000000"), dict(id="glow", position=1, color="#6499bb")])
    assert resolved(g, 0)["field_type"] == "julia"
    assert resolved(g, .2)["field_type"] == "julia"
    assert resolved(g, .25)["field_type"] == "mandelbrot"
    assert g.base_control_value("f", "field_palette.glow.color.r") == 100
    out = resolved(g, .25)
    assert out["field_palette"][1]["color"] == "#9699bb"


@pytest.mark.parametrize("scope", ["source", "continuous"])
def test_pinned_cue_windows_repeat_then_release_at_next_cue(project, scope):
    p = configured(project, dict(field_type="constant", field_value=.2, field_choreography=dict(
        clock=scope,
        sections=[
            dict(cue_labels=["open*"], until_cue_labels=["clos*"], fade_in_beats=.5, easing="linear",
                 values=dict(field_value=.8)),
            dict(cue_labels=["close", "clos*"], duration_beats=.5, offset_beats=-.25, priority=1,
                 values=dict(field_value=.4)),
        ])), [])
    data = dict(p.data, audio=dict(p.data["audio"], repeats=2))
    p = Project(data, p.base)
    with closing(Compositor(p)) as comp:
        frames = [0, 7, 16, 112, 114, 122, 128, p.fps * 4 + 16]
        values = [comp.effect_graph._resolved_configs(context=comp.context(f))["f"]["field_value"] for f in frames]
        assert values == pytest.approx([.2, .48, .8, .8, .4, .4, .2, .8])
        pictures = {f: comp.frame(f, apply_quality=False)[0].tobytes() for f in frames}
        score = comp.effect_graph.field_choreography["f"]
        assert len(score.section_lanes[0].starts) == (1 if scope == "source" else 2)
    with closing(Compositor(Project(data, p.base))) as other:
        assert [other.frame(f, apply_quality=False)[0].tobytes() for f in frames[::-1]] == [
            pictures[f] for f in frames[::-1]]


def test_motion_and_direct_values_override_section_base(project):
    p = configured(project, dict(field_type="constant", field_value=.2, field_choreography=dict(
        sections=[dict(beats=[1, 2], values=dict(field_value=.5))])),
        [dict(node="f", property="field_value", combine="add", axis="pulse",
              range=[0, .25], motion=dict(kind="beat-envelope"))])
    with closing(Compositor(p)) as comp:
        context = comp.context(30)
        values = comp.effect_graph_controls.values(context, comp.effect_graph)
        assert values[("f", "field_value")] == pytest.approx(.75)
        assert comp.frame(30, apply_quality=False)[0].getpixel((0, 0))[:3] == (191, 191, 191)
        assert comp.effect_graph._resolved_configs({("f", "field_value"): .1}, context)["f"]["field_value"] == .1


def test_sections_blend_without_resetting_a_clocked_lattice(project):
    p = configured(project, dict(field_type="ca_life", field_choreography=dict(
        automaton=dict(step_beats=.25, mode="hold"), sections=[
            dict(beats=[1, 2], values=dict(field_gamma=.5, field_type="ca_highlife"))])), [])
    with closing(Compositor(p)) as comp:
        samples = [comp.effect_graph._resolved_configs(context=comp.context(f))["f"] for f in (29, 30, 60)]
        assert [s["field_ca_generation"] for s in samples] == [3, 4, 8]
        assert [s["field_type"] for s in samples] == ["ca_life", "ca_highlife", "ca_life"]


@pytest.mark.parametrize("row,option,match", [
    (dict(beats=[0, 0]), {}, "end beat"),
    (dict(beats=[0, 2], cue_labels=["drop*"]), {}, "exactly one"),
    (dict(cue_labels=["drop*"]), {}, "duration_beats"),
    (dict(cue_labels=["drop*"], duration_beats=2, until_cue_labels=["verse*"]), {}, "duration_beats"),
    (dict(beats=[0, 2], offset_beats=.5), {}, "cue-only"),
    (dict(beats=[0, 2], switch_at=0), {}, "switch threshold"),
    (dict(beats=[0, 2], values=dict(field_ca_generation=2)), dict(automaton={}), "owns field_ca_generation"),
    (dict(beats=[0, 2], values=dict(field_type="ca_life_3d")), dict(automaton={}), "dimensionality"),
])
def test_sections_are_admitted_with_existing_field_contract(row, option, match):
    with pytest.raises(ValueError, match=match):
        graph(routine=dict(sections=[dict({"values": {"field_gamma": .7}}, **row)], **option))


def test_stagetrack_override_keeps_priority_on_a_section_property(project):
    p = configured(project, dict(field_type="constant", field_value=.2, field_choreography=dict(
        sections=[dict(beats=[0, 4], values=dict(field_value=.5, opacity=.9))])), [
            dict(node="f", property="field_value", combine="add", axis="pulse", range=[0, .25],
                 motion=dict(kind="beat-envelope"))
        ])
    data = dict(p.data, performance_score=dict(default={"f": {"field_value": .25}}, cues={}))
    with closing(Compositor(Project(data, p.base))) as comp:
        context = comp.context(30)
        values = comp.effect_graph_controls.values(context, comp.effect_graph)
        assert values[("f", "field_value")] == pytest.approx(.5)
        assert values[("f", "opacity")] == .9
        assert comp.evidence()["performance_score"]["last_used"]["cue_base"] == [
            {"node": "f", "property": "field_value", "value": .25}]

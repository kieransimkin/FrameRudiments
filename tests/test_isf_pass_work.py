"""Only verified draw-uniform dispatch may use the largest-arm work charge."""

from contextlib import closing
import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still

fixture = shared
BODY = "for(int i=0;i<16;++i){value+=.02;value*=.99;value+=.001;value*=.98;}"
PASSTEST = "PASSINDEX == 0"
HEADER = b'/*{"ISFVSN":"2","PASSES":[{"TARGET":"a"},{"TARGET":"b"},{}]}*/'


def shader(body):
    raw = HEADER + ("void main(){float value=0.;" + body + "gl_FragColor=vec4(value);}").encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)), ["a", "b"])


def chain(first=PASSTEST, body=BODY):
    return f"if({first}){{{body}}}else if(PASSINDEX == 1){{{body}}}else{{{body}}}"


def test_charges_heaviest_arm_without_changing_the_shader():
    text, report = shader(chain())
    assert "if(PASSINDEX == 0)" in text
    assert report["pass_budget_chains"] == 1
    assert report["whole_source_steps"] < 256  # small example; receipt still shows discount
    assert report["whole_source_steps"] > 2 * report["expanded_steps"]
    assert report["loops"] == 3


@pytest.mark.parametrize(
    "first", ["PASSINDEX == 0 && TIME > 0.", "gl_FragCoord.x > 0.", "PASSINDEX >= 0", "PASSINDEX == 1"],
)
def test_nonmatching_disjointness_candidate_is_charged_conservatively(first):
    with pytest.raises(ValueError, match="static budget"):
        shader(chain(first, BODY.replace("value*=.98;", "value*=.98;value+=.03;")))


def test_later_nonuniform_condition_cancels_discount_for_entire_chain():
    expensive = BODY.replace("value*=.98;", "value*=.98;value+=.03;")
    mixed = chain(body=expensive).replace("PASSINDEX == 1", "gl_FragCoord.x > 0.")
    with pytest.raises(ValueError, match="static budget"):
        shader(mixed)


def test_serial_chains_and_work_before_them_keep_charging():
    with pytest.raises(ValueError, match="static budget"):
        shader(BODY + chain() + chain() + BODY)


def test_single_costly_arm_remains_over_budget():
    slow = "for(int j=0;j<16;++j){for(int k=0;k<16;++k){value+=.01;}}"
    with pytest.raises(ValueError, match="static budget"):
        shader(chain(body=slow))


def test_aggregate_compiler_work_still_has_a_separate_cap():
    heavy = "for(int i=0;i<16;++i){" + "value+=.01;" * 12 + "}"
    whole = "else ".join(f"if(PASSINDEX == {i}){{{heavy}}}" for i in range(6))
    with pytest.raises(ValueError, match="whole-source work budget"):
        shader(whole)


def test_no_flow_fact_is_lost_or_invented_when_work_is_discounted():
    raw = HEADER + b"""void main(){vec4 value;
    if(PASSINDEX==0){value=vec4(0.);}
    else if(PASSINDEX==1){value=vec4(1.);}
    gl_FragColor=value;}"""
    with pytest.raises(ValueError, match="uninitialized components"):
        compile_fragment(raw, shader_inputs(_metadata(raw)), ["a", "b"])


@pytest.mark.isf_gl
def test_native_chromatic_bloom_and_zero_amount_match_reference(fixture):
    need_context()
    source = {"file": still(fixture[3])}
    no_bloom = scene(fixture, source, key="chromatic-bloom-plate", changes=lambda opts: opts.update(
        controls={"halo": 0.},
    ))
    # scene() reuses a fixture filename, so construct prior to replacing it.
    with closing(Compositor(no_bloom, layer_cache=False)) as comp:
        result = comp.frame(6)[0].tobytes()
    base = scene(fixture, source)
    with closing(Compositor(base, layer_cache=False)) as comp:
        assert comp.frame(6)[0].tobytes() == result
    with closing(Compositor(scene(fixture, source, key="chromatic-bloom-plate"), layer_cache=False)) as comp:
        changed = comp.frame(6)[0].tobytes()
        assert changed != result
        assert comp.frame(36)[0].tobytes() == changed
        guard = comp.layers[0].isf.evidence["guard"]
        assert guard["expanded_steps"] <= 256 < guard["whole_source_steps"]
        assert guard["pass_budget_chains"] == 1

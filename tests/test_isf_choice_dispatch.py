"""A helper's implicit domain must be proven at every reachable call site."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still

fixture = shared
CONTROL = dict(NAME="stock", TYPE="long", VALUES=[-2, 1, 4], LABELS=["A", "B", "C"], DEFAULT=1)
DISPATCH = """
float tint(vec2 p, int code) {
    if (code == -2) return p.x;
    else if (1 == code) return p.y;
    else if (code == 4) return .75;
}
"""
MAIN = "void main(){gl_FragColor = vec4(tint(vec2(.2,.4),stock));}"


def shader(code, control=CONTROL):
    raw = ("/*" + json.dumps({"ISFVSN": "2", "INPUTS": [control]}) + "*/" + code).encode()
    return compile_fragment(raw, _metadata(raw)["inputs"])


def test_checked_dispatch_accepts_a_literal_and_a_declared_choice_domain():
    source, report = shader(DISPATCH + MAIN.replace("stock)", "-2) + tint(vec2(.1),stock)"))
    assert report["choice_dispatch_helpers"] == 1
    assert report["return_sites"] == 3
    assert "if (code == 4)" not in source
    assert "return .75;" in source


@pytest.mark.parametrize("call", [
    "tint(vec2(.2),7)", "tint(vec2(.2),stock+1)", "tint(vec2(.2),04)", "tint(vec2(.2),4.)",
    "tint(vec2(.2),int(stock))", "tint(vec2(.2),stock,4)", "tint(vec2(.2))",
    "tint(TIME>0. ? vec2(.2) : vec2(.3),stock)",
])
def test_unproved_argument_forms_do_not_reach_glsl(call):
    with pytest.raises(ValueError, match="choice-dispatch helper"):
        shader(DISPATCH + f"void main(){{gl_FragColor=vec4({call});}}")


@pytest.mark.parametrize("prefix", ["int stock=7;", "int other=stock;"])
def test_local_is_not_an_immutable_host_choice(prefix):
    body = MAIN.replace("main(){", f"main(){{{prefix}")
    if "other" in prefix:
        body = body.replace("stock)", "other)")
    with pytest.raises(ValueError, match="choice-dispatch helper argument"):
        shader(DISPATCH + body)


def test_incomplete_domain_and_nonreturning_or_mutated_dispatch_fail_closed():
    with pytest.raises(ValueError, match="choice-dispatch helper argument"):
        shader(DISPATCH + MAIN, dict(CONTROL, VALUES=[-2, 1, 5]))
    for modification in [
        DISPATCH.replace("if (code == -2)", "code+=1; if (code == -2)"),
        DISPATCH.replace("return .75;", "{}"),
    ]:
        with pytest.raises(ValueError, match="return a value on every path"):
            shader(modification + MAIN)


def test_other_helper_cannot_forward_an_unproved_value_parameter():
    outer = "float forward(int stock){return tint(vec2(.3),stock);}"
    with pytest.raises(ValueError, match="choice-dispatch helper argument"):
        shader(DISPATCH + outer + MAIN)


def test_a_bad_call_is_rejected_even_in_an_uncalled_helper():
    unused = "float unused(){return tint(vec2(.3),7);}"
    with pytest.raises(ValueError, match="choice-dispatch helper argument"):
        shader(DISPATCH + unused + MAIN)


def test_global_constant_cannot_call_a_conditional_helper():
    with pytest.raises(ValueError, match="unsupported function"):
        shader(DISPATCH + "const float invalid=tint(vec2(.3),7);" + MAIN)


@pytest.mark.isf_gl
def test_aperture_choice_changes_shape_and_cold_replay_is_exact(fixture):
    need_context()
    source = {"file": still(fixture[3])}
    result = []
    for choice in range(3):
        p = scene(fixture, source, key="kaleido-aperture", changes=lambda o: o.update(
            controls={"fromShape": choice, "toShape": choice},
        ))
        with closing(Compositor(p, layer_cache=False)) as comp:
            result.append(comp.frame(6)[0].tobytes())
            assert comp.frame(36)[0].tobytes() == result[-1]
        with closing(Compositor(p, layer_cache=False)) as comp:
            assert comp.frame(6)[0].tobytes() == result[-1]
    assert len(set(result)) == 3

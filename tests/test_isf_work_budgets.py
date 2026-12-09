"""Separate ISF source limits from the execution work they can expand to."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.gl_shader_guard import inspect_restricted_gl_transition
from framerudiments.isf_body_guard import MAX_IF_ARMS
from test_isf_feedback_bank import need_context
from test_isf_helpers import compile_code
from test_sonic_isf import fixture


def terms(n, term="0.002"):
    return "+".join([term] * n)


def test_large_isf_expression_is_counted_without_changing_gl_transition_limits():
    expr = terms(425)
    _, result = compile_code("void main(){ gl_FragColor = vec4(" + expr + "); }")
    assert result["source_tokens"] > 768
    assert result["expanded_expression_tokens"] > 768
    with pytest.raises(ValueError, match="768 token"):
        inspect_restricted_gl_transition("vec4 transition(vec2 uv){ return vec4(" + expr + "); }")


def test_isf_direct_call_cap_remains_separate_from_expanded_calls():
    _, evidence = compile_code("void main(){ gl_FragColor=vec4(" + terms(70, "abs(0.002)") + "); }")
    assert evidence["expanded_calls"] == 71
    with pytest.raises(ValueError, match="function call budget"):
        compile_code("void main(){ gl_FragColor=vec4(" + terms(128, "abs(0.002)") + "); }")


def test_each_body_and_full_source_have_hard_token_caps():
    with pytest.raises(ValueError, match="3072 token"):
        compile_code("void main(){gl_FragColor=vec4(" + terms(1600) + ");}")
    helpers = [f"float f{i}() {{return {terms(500)};}}" for i in range(5)]
    with pytest.raises(ValueError, match="4096 token"):
        compile_code(" ".join(helpers) + "void main(){gl_FragColor=vec4(1.0);}")


@pytest.mark.parametrize("ordered", [True, False])
def test_expression_work_charges_static_loop_scaling_including_helpers(ordered):
    expr = terms(310)
    if ordered:
        code = f"float longSum(float x) {{ return x+{expr}; }}\n"
        body = "acc += longSum(acc);"
    else:
        code = ""
        body = f"acc += {expr};"
    code += f"""void main(){{
        float acc = 0.0;
        for(int i=0; i<16; ++i) {{ {body} }}
        gl_FragColor=vec4(acc);
    }}"""
    with pytest.raises(ValueError, match="expanded expression tokens"):
        compile_code(code)


def chain(arms):
    return " else ".join(f"if(TIME < {i}/30.0) value = {i}.0/20.0;" for i in range(1, arms + 1))


def test_flat_dispatch_and_real_nesting_are_bounded_independently():
    _, result = compile_code(
        "void main(){float value;" + chain(MAX_IF_ARMS) + " else value=1.0; gl_FragColor=vec4(value);}"
    )
    assert result["branches"] == MAX_IF_ARMS
    with pytest.raises(ValueError, match="static arm limit"):
        compile_code(
            "void main(){float value;"
            + chain(MAX_IF_ARMS + 1)
            + " else value=1.0; gl_FragColor=vec4(value);}"
        )
    deep = "if(TIME>0.0){" * 7 + "gl_FragColor=vec4(1.0);" + "}" * 7
    with pytest.raises(ValueError, match="nesting exceeds"):
        compile_code("void main(){" + deep + "}")


@pytest.mark.isf_gl
def test_large_flat_native_dispatch_exercises_later_arms(tmp_path):
    need_context()
    expr = terms(425)
    p, _ = fixture(
        tmp_path,
        body=f"""void main(){{
        float value;
        {chain(18)} else value=0.9;
        gl_FragColor=vec4(value, {expr}, 0.0, 1.0);
    }}""",
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for frame, red in ((0, 13), (11, 77), (25, 166), (55, 230), (60, 13)):
            assert c.frame(frame)[0].getpixel((58, 58)) == pytest.approx((red, 217, 0), abs=1)

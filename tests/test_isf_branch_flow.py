"""Check ISF single-statement arms, complete helper returns and real pixels."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from test_isf_feedback_bank import need_context
from test_isf_helpers import compile_code
from test_sonic_isf import fixture


def compile_helper(body):
    return compile_code(
        f"float sample(float x) {{ {body} }} void main() {{ gl_FragColor = vec4(sample(0.5)); }}"
    )


def test_assignment_facts_merge_only_from_paths_that_continue():
    _, evidence = compile_helper("""
        float v;
        if (x < 0.0) return 0.25;
        else v = 0.5;
        return v;
    """)
    assert evidence["short_arms"] == 2 and evidence["return_sites"] == 2


def test_helper_can_return_in_each_arm_without_a_trailing_return():
    _, evidence = compile_helper("if (x < 0.1) return 0.2; else return 0.3;")
    assert evidence["short_arms"] == evidence["return_sites"] == 2


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("float v; if (x < 0.1) v = 0.2; return v;", "inaccessible"),
        ("float v; if (x < 0.1) return 0.2; return v;", "inaccessible"),
        ("if (x < 0.1) return 0.2;", "every path"),
        ("if (x < 0.1) return;", "empty"),
        ("if (x < 0.1) return 0.2; else return 0.3; return 0.4;", "unreachable"),
        ("if (x < 0.1) float y = 0.2; return x;", "require braces"),
        ("if (x < 0.1) discard; return x;", "mutable local"),
        ("for(int i=0; i<4; ++i) return x; return x;", "expected '{'"),
        ("for(int i=0; i<0; ++i) {return x;} return x;", "fixed iterations"),
    ],
)
def test_bad_short_arms_or_return_paths_fail_before_gl(body, reason):
    with pytest.raises(ValueError, match=reason):
        compile_helper(body)


def test_control_flow_cost_includes_both_arms_and_repeated_helper_calls():
    with pytest.raises(ValueError, match="static budget"):
        compile_code("""
            float choose(float x) {
                float w = 0.0;
                for(int i=0; i<16; ++i) {
                    if(x>0.0) w += 0.1;
                    else w -= 0.1;
                }
                return w;
            }
            void main() {
                float acc=0.0;
                for(int i=0; i<8; ++i) { acc += choose(acc); }
                gl_FragColor=vec4(acc);
            }
        """)


@pytest.mark.isf_gl
def test_dangling_else_and_nested_returns_follow_glsl_rules(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        float shade(float x) {
            float v = 0.2;
            if (x > 0.2)
                if (x > 0.6) return 0.8;
                else v = 0.4;
            return v;
        }
        void main() {
            float red = shade(TIME);
            if (TIME > 0.5) gl_FragColor = vec4(red, 0.1, 0.0, 1.0);
            else gl_FragColor = vec4(red, 0.0, 0.0, 1.0);
        }
    """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for index, expected in [(0, (51, 0, 0)), (18, (102, 0, 0)), (42, (204, 26, 0)), (60, (51, 0, 0))]:
            assert c.frame(index)[0].getpixel((58, 58)) == pytest.approx(expected, abs=1)


def test_extra_semicolons_do_not_reopen_helper_control_paths():
    body = "if (x < 0.1) {return 0.2;} else {return 0.3;};"
    source, evidence = compile_helper(body)
    _, clean = compile_helper(body.removesuffix(";"))
    assert evidence["return_sites"] == 2
    assert evidence["empty_statements"] == 1
    assert evidence["expanded_steps"] == clean["expanded_steps"] + 1
    assert "};" not in source


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("float x; ; gl_FragColor = vec4(x);", "uninitialized"),
        ("if(TIME>0.1); else gl_FragColor = vec4(1.);", "mutable local"),
        ("for (int i=0;i<2;++i) {break;; gl_FragColor=vec4(1.);} gl_FragColor=vec4(0.);", "unreachable"),
        ("for (int i=0;i<16;++i) {;;;;;;;;;;;;;;;;;} gl_FragColor=vec4(1.);", "budget"),
    ],
)
def test_empty_statements_do_not_hide_writes_or_reduce_work_budget(source, message):
    with pytest.raises(ValueError, match=message):
        compile_code(f"void main() {{ {source} }}")

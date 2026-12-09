"""Qualify typed nonrecursive ISF helpers and their transitive cost."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_sonic_isf import fixture


def compile_code(text):
    return compile_fragment(('/*{"ISFVSN":"2"}*/\n' + text).encode(), [])


MAIN = "void main() { gl_FragColor = vec4(helper(0.1)); }"


def test_helpers_count_transitive_calls_and_static_constants():
    _, report = compile_code("""
        const float base = 0.25;
        const vec2 pattern = vec2(base, 0.5);
        float halfSignal(float x) { return x * pattern.x; }
        float transition(float x) {
            float y = halfSignal(x);
            for (int i = 0; i < 4; i++) { y += halfSignal(x); }
            return y;
        }
        void main(void) { gl_FragColor = vec4(transition(TIME)); }
    """)
    assert report["helpers"] == report["helper_depth"] == report["constants"] == 2
    assert report["expanded_steps"] == 17
    assert report["expanded_calls"] == 7


@pytest.mark.parametrize(
    ("helper", "match"),
    [
        ("float helper(float x) { return helper(x); }", "unsupported function"),
        (
            "float helper(float x) { return other(x); } float other(float x) { return helper(x); }",
            "unsupported",
        ),
        ("float helper(float x) { x = 0.0; return x; }", "mutable local"),
        ("float helper(out float x) { return x; }", "typed values"),
        ("float helper(float TIME) { return TIME; }", "reserved"),
        ("float helper(float x) { gl_FragColor = vec4(x); return x; }", "mutable local"),
        ("float helper(float x) { return isf_host_colour.r; }", "identifier"),
        ("float helper(float x) { if(x>0.0){ return x; } return 0.0; }", "mutable local"),
        ("float helper(float x) { return x; return x; }", "final top-level"),
        ("float helper(float x) { float y = x; }", "final top-level return value"),
        ("float helper(float x) { return x; } float helper(int x) { return float(x); }", "unique"),
        ("const float offset = TIME; float helper(float x) { return x; }", "inaccessible identifier"),
        ("uniform float external; float helper(float x) { return x; }", "global declarations"),
        ("float helper(float x) { return texture(x, vec2(0)).r; }", "unsupported function"),
        ("float helper(float x) { return x; }\n#define RUN helper", "preprocessor"),
        ("float helper(float x) { return x; } void main() {}", "exactly one"),
    ],
)
def test_bad_helpers_are_rejected_before_native_compilation(helper, match):
    with pytest.raises(ValueError, match=match):
        compile_code(helper + "\n" + MAIN)


def test_helper_chain_and_amplified_loop_calls_are_bounded():
    chain = ["float f0(float x) { return x; }"]
    for i in range(1, 7):
        chain.append(f"float f{i}(float x) {{ return f{i - 1}(x); }}")
    with pytest.raises(ValueError, match="depth"):
        compile_code(" ".join(chain) + " void main(){gl_FragColor=vec4(f6(0.0));}")
    with pytest.raises(ValueError, match="static budget"):
        compile_code("""
            float busy(float v) {
                float x = v;
                for (int i=0; i<16; i++) { x += 0.01; }
                return x;
            }
            void main() {
                float acc = 0.0;
                for (int j=0; j<16; j++) { acc += busy(acc); }
                gl_FragColor = vec4(acc);
            }
        """)


@pytest.mark.isf_gl
def test_value_and_sampler_helpers_render_known_pixels(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        const float scale = 0.2;
        float signal(sampler2D tex, vec2 uv) { return IMG_NORM_PIXEL(tex, uv).r; }
        float getFromColor(float r) { return r + scale; }
        vec4 transition(float t) {
            float a = signal(wave, vec2(0.5, 0.0));
            return vec4(getFromColor(t), a, 0.0, 1.0);
        }
        void main() { gl_FragColor = transition(TIME); }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((58, 58)) == pytest.approx((51, 128, 0), abs=1)
        assert comp.frame(15)[0].getpixel((58, 58))[0] == pytest.approx(115, abs=1)
        assert comp.frame(60)[0].tobytes() == comp.frame(0)[0].tobytes()

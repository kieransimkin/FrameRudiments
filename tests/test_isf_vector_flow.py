"""Regression coverage for definite assignment of individual vector components."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.gl_shader_guard import inspect_restricted_gl_transition
from test_isf_feedback_bank import need_context
from test_isf_helpers import compile_code
from test_sonic_isf import fixture


def main(code):
    return compile_code("void main() {" + code + "}")


def test_components_merge_by_alias_and_support_literals():
    _, r = main("""
        vec4 colour;
        colour[0] = 0.1;
        if (TIME > 0.15) colour.y = colour.r;
        else colour[1] = colour[0] + 0.1;
        colour.zw = vec2(colour.g, 1.0);
        colour.r += colour.b;
        gl_FragColor = colour;
    """)
    assert r["component_initializers"] == 4
    assert r["literal_indices"] == 3
    with pytest.raises(ValueError, match=r"unsupported expression operation: \["):
        inspect_restricted_gl_transition("vec4 transition(vec2 uv) {return vec4(uv[0]);}")


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("vec2 v; v.x=0.1; gl_FragColor=vec4(v,0,1);", "uninitialized components"),
        ("vec2 v; v.x=0.1; gl_FragColor=vec4(v[1]);", "uninitialized components"),
        ("vec2 v; v.x=0.1; v.y+=0.2; gl_FragColor=vec4(v,0,1);", "compound writes"),
        ("vec2 v; v.x=v.y; gl_FragColor=vec4(1);", "uninitialized components"),
        ("vec2 v; if(TIME>0.0) v.x=0.1; else v.y=0.2; gl_FragColor=vec4(v,0,1);", "uninitialized components"),
        ("vec2 v; if(TIME>0.0) v.x=0.1; gl_FragColor=vec4(v.x);", "uninitialized components"),
        ("vec2 v=vec2(0); v.xr=vec2(1); gl_FragColor=vec4(v,0,1);", "one naming family"),
        ("vec2 v=vec2(0); v.xx=vec2(1); gl_FragColor=vec4(v,0,1);", "repeats"),
        ("vec2 v=vec2(0); v[2]=1.0; gl_FragColor=vec4(v,0,1);", "outside the vector"),
        ("vec2 v=vec2(0); gl_FragColor=vec4(v[2]);", "outside the vector"),
        ("float x=0.1; gl_FragColor=vec4(x[0]);", "declared vector"),
        ("vec2 v=vec2(0); gl_FragColor=vec4(v[FRAMEINDEX]);", "literal component"),
        ("vec2 v=vec2(0); gl_FragColor=vec4(v[1+0]);", "single literal"),
        ("vec2 v=vec2(0); gl_FragColor=vec4(v.xy[0]);", "single literal"),
        ("float v[2]; gl_FragColor=vec4(1);", "expected '='"),
    ],
)
def test_partial_state_and_vector_indexing_fail_closed(text, error):
    with pytest.raises(ValueError, match=error):
        main(text)


def test_helper_returns_only_initialized_components():
    _, r = compile_code("""
        float sample(float x){
            vec3 v; v[0]=x;
            if (x<0.0) return v.r;
            v.g = v[0]+0.25;
            return v[1];
        }
        void main(){gl_FragColor=vec4(sample(TIME));}
    """)
    assert r["component_initializers"] == 2
    assert r["literal_indices"] == 3


@pytest.mark.isf_gl
def test_real_component_assembly_matches_known_pixels(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        void main() {
            vec4 v;
            v[0] = 0.2;
            if (TIME > 0.2) v[1] = v.r;
            else v.g = v[0] * 0.5;
            v.ba = vec2(0.4, 1.0);
            gl_FragColor = v;
        }
    """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for i, px in [(0, (51, 26, 102)), (18, (51, 51, 102)), (60, (51, 26, 102))]:
            assert c.frame(i)[0].getpixel((58, 58)) == pytest.approx(px, abs=1)



def test_counted_indices_use_the_whole_proven_counter_range():
    _, result = compile_code("""
        vec3 weights = vec3(0.125, 0.25, 0.375);
        float fold() {
            vec3 colour;
            colour.rg = vec2(0.25);
            for (int i=0; i<2; ++i) { colour[i] += weights[i]; }
            for (int i=2; i>=2; i--) { colour[i] = weights[i]; }
            return colour.b;
        }
        void main(){gl_FragColor=vec4(fold());}
    """)
    assert result["loops"] == 0  # The counted loops are in the called helper.
    assert result["counted_indices"] == 4
    assert result["component_initializers"] == 2


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ("vec3 v=vec3(0); for(int i=0;i<=3;++i){float x=v[i];}", "index range"),
        ("vec3 v=vec3(0); for(int i=2;i>=-1;--i){v[i]=0.0;}", "index range"),
        ("vec3 v; v.xy=vec2(0); for(int i=2;i>=0;--i){float x=v[i];}", "uninitialized"),
        ("vec3 v; v.xy=vec2(0); for(int i=2;i>=0;--i){v[i]+=0.1;}", "compound writes"),
        ("vec3 v; for(int i=0;i<3;++i){v[i]=0.0;} float x=v.z;", "uninitialized"),
        ("vec3 v=vec3(0); for(int i=0;i<3;++i){float x=v[i+1];}", "single literal"),
        ("vec3 v=vec3(0); for(int i=0;i<3;++i){} int i=0; float x=v[i];", "literal component"),
        ("mat2 m=mat2(1); for(int i=0;i<2;++i){vec2 x=m[i];}", "literal column"),
        ("vec3 v=vec3(0); for(int i=0;i<3;++i){i=2;v[i]=0.1;}", "mutable local"),
    ],
)
def test_unproven_indexing_is_rejected(body, error):
    with pytest.raises(ValueError, match=error):
        main(body + "gl_FragColor=vec4(1.0);")


@pytest.mark.isf_gl
def test_descending_and_nested_counted_vector_indices_render_exactly(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        vec3 offsets = vec3(0.0, 0.125, 0.25);
        void main() {
            vec3 result = vec3(0.125);
            for (int i=2; i>=0; --i) {
                for (int j=0; j<2; ++j) {
                    result[i] += offsets[i] + offsets[j];
                }
            }
            gl_FragColor = vec4(result, 1.0);
        }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(0)[0].getpixel((58, 58)) == pytest.approx((64, 128, 191), abs=1)
        assert c.frame(60)[0].tobytes() == c.frame(0)[0].tobytes()

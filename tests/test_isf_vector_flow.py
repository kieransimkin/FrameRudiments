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
        ("float v[]; gl_FragColor=vec4(1);", "explicit length"),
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



def test_local_array_element_flow_and_generated_clamp():
    source, report = compile_code("""
        vec4 palette(int i) {
            vec4 colours[2];
            if (TIME > 0.5) { colours[0] = vec4(0.1); }
            else { colours[0] = vec4(0.2); }
            colours[1] = vec4(0.4);
            return colours[i + 1];
        }
        void main() { gl_FragColor = palette(FRAMEINDEX); }
    """)
    assert "colours[(clamp(i, -1, 0) + 1)]" in source
    assert report["array_elements"] == 2 and report["clamped_indices"] == 1
    assert report["expanded_calls"] == 5


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ("float t[2]; t[0]=0.25; gl_FragColor=vec4(t[1]);", "uninitialized"),
        ("float t[2]; t[0]=0.25; int i=0; gl_FragColor=vec4(t[i]);", "uninitialized"),
        ("float t[2]; t[0]=0.25; t[1]=0.5; int i; gl_FragColor=vec4(t[i]);", "uninitialized"),
        ("float t[2]; t[2]=0.25;", "outside the fixed array"),
        ("float t[2]; int i=0; t[i]=0.5;", "literal or a fixed loop counter"),
        ("float t[2]; t = 0.5;", "written one element at a time"),
        ("float t[2]; t[0]=0.25; t[1]=0.5; gl_FragColor=vec4(t);", "read one element at a time"),
        ("float t[17];", "explicit length"),
        ("const float t[2];", "expected '='"),
        ("mat2 t[2];", "scalar or vector"),
        ("float t[2] = float[3](0.,1.,2.);", "constructor length"),
        ("float a[16], b[16], c[16], d[16], e[1];", "storage exceeds"),
        ("float t[2]; int i=0; float x=t[i+100000];", "small offset"),
        ("float t[2]; for(int i=0;i<3;++i){t[i]=0.5;}", "outside the fixed array"),
    ],
)
def test_local_array_access_fails_closed(body, error):
    with pytest.raises(ValueError, match=error):
        main(body + "gl_FragColor=vec4(1.0);")


@pytest.mark.isf_gl
def test_array_reads_clamp_edges_and_retain_defined_values(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        vec4 palette(int i) {
            vec4 colours[2];
            colours[0] = vec4(0.125, 0.25, 0.375, 1.0);
            colours[1] = vec4(0.625, 0.75, 0.875, 1.0);
            return vec4(colours[i].r, colours[i + 1].g, colours[i - 1].b, 1.0);
        }
        void main() {
            gl_FragColor = palette(int(TIME * 6.0) - 2);
        }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for frame, expected in [(0, (32, 64, 96)), (21, (32, 191, 96)), (31, (159, 191, 96)),
                                (41, (159, 191, 223)), (60, (32, 64, 96))]:
            assert c.frame(frame)[0].getpixel((58, 58)) == pytest.approx(expected, abs=1)



def test_global_table_respects_order_and_keeps_checks_on_named_reads():
    source, result = compile_code("""
        const float gain = 0.5;
        const vec2 values[2] = vec2[](vec2(gain), vec2(0.25));
        void main() {
            int pick = FRAMEINDEX;
            gl_FragColor = vec4(values[pick], 0.0, 1.0);
        }
    """)
    assert "const vec2 values[2]" in source
    assert "values[clamp(pick, 0, 1)]" in source
    assert result["constant_array_elements"] == 2 and result["clamped_indices"] == 1


@pytest.mark.parametrize(
    ("source", "error"),
    [
        ("const float t[2] = float[1](1.0);", "constructor length"),
        ("const float t[2] = float[2](0.0);", "exactly one"),
        ("const float t[2] = float[2](0.0,1.0,2.0);", "exactly one"),
        ("const float t[2] = float[](0.0,TIME);", "inaccessible identifier"),
        ("const float t[2] = float[](0.0,next); const float next=1.0;", "inaccessible identifier"),
        ("const float t[0] = float[]();", "explicit length"),
        ("const mat2 t[2] = mat2[](mat2(1.0),mat2(1.0));", "scalar or vector"),
        ("const float t[2] = float[](0.0,1.0); const float y=t;", "inaccessible identifier"),
        ("const float t[2] = float[](0.0,1.0); void main(){t[0]=1.0;gl_FragColor=vec4(1.0);}", "mutable local"),
        ("void main(){const float t[2]=float[](0.0,1.0);t[0]=1.0;gl_FragColor=vec4(1.0);}", "mutable local"),
    ],
)
def test_constant_table_malformed_or_runtime_initializers_are_rejected(source, error):
    if "main()" not in source:
        source += "void main(){gl_FragColor=vec4(1.0);}"
    with pytest.raises(ValueError, match=error):
        compile_code(source)


def test_global_array_storage_budget_spans_declarations():
    rows = ", ".join(["0.0"] * 16)
    source = " ".join(f"const float t{i}[16] = float[16]({rows});" for i in range(5))
    with pytest.raises(ValueError, match="at most 64 elements"):
        compile_code(source + "void main(){gl_FragColor=vec4(1.0);}")


@pytest.mark.isf_gl
def test_native_constant_tables_share_values_with_initialized_local_arrays(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        const vec2 palette[2] = vec2[2](vec2(0.125, 0.25), vec2(0.375, 0.5));
        vec4 drawColour(int index) {
            const vec2 ramps[2] = vec2[](vec2(0.125), vec2(0.5));
            vec2 tones[2] = vec2[2](palette[index], ramps[index]);
            return vec4(tones[0], tones[1].x, 1.0);
        }
        void main(){gl_FragColor=drawColour(int(TIME*4.0)-1);}
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for index, expected in [(0, (32, 64, 32)), (30, (96, 128, 128)), (59, (96, 128, 128)), (60, (32, 64, 32))]:
            assert c.frame(index)[0].getpixel((58, 58)) == pytest.approx(expected, abs=1)


def test_inner_loop_exits_keep_outer_definite_assignment():
    _, report = main("""
        float ready;
        for (int outer=0; outer<2; ++outer) {
            for (int inner=0; inner<2; ++inner) {
                if (TIME < 0.5) break;
                continue;
            }
            ready = 0.25;
        }
        abs(mod(ready, 0.2));
        gl_FragColor = vec4(ready);
    """)
    assert report["break_sites"] == 1
    assert report["continue_sites"] == 1
    assert report["expanded_steps"] > 12
    assert report["expanded_calls"] == 3


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("float x; for(int i=0;i<3;++i){if(TIME>0.0)break; x=0.1;} gl_FragColor=vec4(x);", "uninitialized"),
        ("float x; for(int i=0;i<3;++i){if(TIME>0.0)continue; x=0.1;} gl_FragColor=vec4(x);", "uninitialized"),
        ("for(int i=0;i<3;++i){break; gl_FragColor=vec4(1);} gl_FragColor=vec4(0);", "unreachable"),
        ("for(int i=0;i<3;++i){continue; gl_FragColor=vec4(1);} gl_FragColor=vec4(0);", "unreachable"),
        ("while(true){break;} gl_FragColor=vec4(0);", "mutable local"),
        ("sin(TIME += 1.0); gl_FragColor=vec4(0);", "unsupported expression operation"),
        ("for(int i=0;i<16;++i){for(int j=0;j<16;++j){if(TIME>0.0)break;}} gl_FragColor=vec4(0);", "budget"),
    ],
)
def test_early_loop_exit_cannot_hide_bad_state_or_reduce_the_work_proof(source, expected):
    with pytest.raises(ValueError, match=expected):
        main(source)


def test_helper_return_and_early_loop_exits_are_distinct_paths():
    _, report = compile_code("""
        float readValue() {
            float x;
            for (int i=0;i<3;++i) {
                if (TIME < 0.5) return 0.1;
                x = 0.3;
                if (i==0) continue;
                break;
            }
            return x;
        }
        void main(){gl_FragColor=vec4(readValue());}
    """)
    assert report["return_sites"] == 2
    assert report["break_sites"] == report["continue_sites"] == 1


@pytest.mark.isf_gl
def test_native_fixed_loop_break_and_continue_at_known_pixels(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        vec3 values(float stop) {
            float x = 0.0;
            float seen = 0.0;
            for (int i=0; i<6; ++i) {
                if (float(i) >= stop) break;
                if (i == 1 || i == 3) continue;
                x += float(i) * 0.0625;
                seen += 0.125;
            }
            return vec3(x, seen, 0.25);
        }
        void main() {
            gl_FragColor = vec4(values(TIME < 0.25 ? 3.0 : 6.0), 1.0);
        }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for frame, expected in [(0,(32,64,64)), (30,(175,128,64)), (60,(32,64,64))]:
            assert c.frame(frame)[0].getpixel((58,58)) == pytest.approx(expected, abs=1)

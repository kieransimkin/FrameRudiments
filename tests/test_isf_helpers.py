"""Qualify typed nonrecursive ISF helpers and their transitive cost."""

from contextlib import closing
from hashlib import sha256

import pytest

from framerudiments import Compositor, Project
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context, pixel, project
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
        ("float helper(const in float x) { x = 0.0; return x; }", "mutable local"),
        ("float helper(sampler2D x) { x = x; return 0.1; }", "mutable local"),
        ("float helper(out float x) { return x; }", "typed values"),
        ("float helper(inout float x) { return x; }", "typed values"),
        ("float helper(float x) { return later; } const float later = 0.4;", "inaccessible identifier"),
        ("float helper(float x) { return x; } const float helper = 0.3;", "non-reserved"),
        ("float helper(float x) { return x; } const float gain = helper(0.1);", "unsupported function"),
        ("float helper(float x) { return x; } const int gain = 2; const int gain = 3;", "non-reserved"),
        ("float helper(float TIME) { return TIME; }", "reserved"),
        ("float helper(float x) { gl_FragColor = vec4(x); return x; }", "mutable local"),
        ("float helper(float x) { return isf_host_colour.r; }", "identifier"),
        ("float helper(float x) { if(x>0.0){ return x; } }", "every path"),
        ("float helper(float x) { return x; return x; }", "unreachable statements"),
        ("float helper(float x) { float y = x; }", "return a value on every path"),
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


def test_qualified_inputs_and_interleaved_constants_preserve_shader_order():
    fragment, report = compile_code("""
        float gain(in float x) { x += 0.25; return x; }
        const float scale = 0.5;
        vec2 shift(in vec2 v, const in vec2 offset) { v.xy += offset; return v * scale; }
        const float red = scale * 0.75;
        void main() {
            float x = 0.25;
            gl_FragColor = vec4(gain(x), shift(vec2(x), vec2(0.5)), red);
        }
    """)
    names = ["float gain(", "const float scale", "vec2 shift(", "const float red"]
    positions = [fragment.index(name) for name in names]
    assert positions == sorted(positions)
    assert report["helpers"] == report["constants"] == 2


@pytest.mark.parametrize(
    "source",
    [
        "const int limit = 3 + 2; void main(){for(int i=0;i<limit;i++){} gl_FragColor=vec4(1);}",
        "float count(){for(int i=0;i<limit;i++){}return 0.0;}"
        " const int limit=3; void main(){gl_FragColor=vec4(count());}",
        "void main(){for(int i=010;i<15;i++){} gl_FragColor=vec4(1);}",
        "void main(){for(int i=32768;i<32769;i++){} gl_FragColor=vec4(1);}",
        "const int limit=16; void main(){for(int i=-1;i<limit;i++){} gl_FragColor=vec4(1);}",
    ],
)
def test_named_signed_loop_bounds_still_require_proven_fixed_trips(source):
    with pytest.raises(ValueError, match="decimal integer|integer range|fixed iterations"):
        compile_code(source)


@pytest.mark.isf_gl
def test_native_helper_mutates_its_copy_and_signed_constant_loop_matches_pixel(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        float twice(in float x) { x *= 2.0; return x; }
        const int first = -2;
        const int last = 1;
        vec2 values(in float x, const in float stepSize) {
            for(int i=first; i<=last; ++i) { x += stepSize; }
            return vec2(twice(x), x);
        }
        void main(){
            float x = 0.125;
            gl_FragColor = vec4(values(x, 0.0625), x, 1.0);
        }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((58, 58)) == pytest.approx((191, 96, 32), abs=1)
        assert comp.frame(60)[0].tobytes() == comp.frame(0)[0].tobytes()


def test_forward_helpers_charge_a_shared_callee_on_each_path():
    fragment, report = compile_code("""
        float tail(float);
        float left(float x) { return tail(x); }
        float right(float x) { return tail(x); }
        void main() { gl_FragColor = vec4(left(0.25) + right(0.25)); }
        float tail(float x) { return x + 0.125; }
    """)
    assert report["helpers"] == 3
    assert report["helper_depth"] == 2
    assert report["expanded_calls"] == 5
    assert report["expanded_steps"] == 5
    assert fragment.index("float tail(float);") < fragment.index("float left(float x)")


@pytest.mark.parametrize(
    ("source", "match"),
    [
        ("float f(float x); void main(){gl_FragColor=vec4(f(0.0));}", "has no definition"),
        ("float f(float); vec2 f(float x){return vec2(x);}", "match its prototype"),
        ("float f(float); float f(int x){return float(x);}", "match its prototype"),
        ("float f(in float); float f(const in float x){return x;}", "match its prototype"),
        ("float f(float); float f(float); float f(float x){return x;}", "only one prototype"),
        ("float f(float 2); float f(float x){return x;}", "parameter labels"),
        ("float f(float x, float x); float f(float a, float b){return a+b;}", "parameter labels"),
        ("float f(out float); float f(float x){return x;}", "typed values"),
        ("float f(float); float f(float x){return f(x);}", "recursive"),
        ("float b(float); float a(float x){return b(x);} float b(float x){return a(x);}", "recursive"),
        ("float a(float x){return b(x);} float b(float); float b(float x){return x;}", "unsupported function"),
        ("float a(float x){return b(x);} float b(float x){return x;}", "unsupported function"),
        ("float f(float); float f(float){return 0.0;}", "require named"),
    ],
)
def test_forward_signatures_reject_ambiguous_or_unbounded_graphs(source, match):
    with pytest.raises(ValueError, match=match):
        compile_code(source + (" void main(){gl_FragColor=vec4(0);}" if "main()" not in source else ""))


def test_forward_call_budget_includes_loop_amplification():
    with pytest.raises(ValueError, match="static budget"):
        compile_code("""
            float work(float);
            void main() {
                float x = 0.0;
                for(int i=0; i<16; ++i) { x += work(x); }
                gl_FragColor = vec4(x);
            }
            float work(float x) {
                for(int i=0; i<16; ++i) { x += 0.01; }
                return x;
            }
        """)


@pytest.mark.isf_gl
def test_native_forward_prototypes_and_source_order(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        float readLuma(sampler2D, const in vec2);
        float exactOffset(void);
        float colour(in vec2 uv) { return readLuma(wave, uv) * 0.5; }
        const vec2 samplePoint = vec2(0.5, 0.0);
        void main() { gl_FragColor = vec4(colour(samplePoint), exactOffset(), 0.0, 1.0); }
        float exactOffset() { return 0.125; }
        float readLuma(sampler2D tex, const in vec2 uv) { return IMG_NORM_PIXEL(tex, uv).r; }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((58, 58)) == pytest.approx((64, 32, 0), abs=1)
        assert comp.frame(60)[0].tobytes() == comp.frame(0)[0].tobytes()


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



def test_runtime_global_aliases_are_charged_with_helpers_and_ignore_swizzle_names():
    fragment, report = compile_code("""
        float x = TIME + 0.1;
        vec2 offset = vec2(x, 0.25);
        vec4 signal() { return vec4(offset.x, x, 0.0, 1.0); }
        void main() { gl_FragColor = signal(); }
    """)
    assert "float x() { return" in fragment
    assert "offset().x, x()" in fragment
    assert report["helpers"] == 1 and report["global_aliases"] == 2
    assert report["expanded_calls"] == 6 and report["helper_depth"] == 3


@pytest.mark.parametrize(
    ("source", "match"),
    [
        ("float x = later; float later = 0.2;", "inaccessible identifier"),
        ("float x = TIME; float y = x();", "unsupported function"),
        ("float a = 0.2; float f(){return a();}", "values, not callable"),
        ("float x = 0.1; float f(){x = 0.2; return x;}", "mutable local"),
        ("float x = 0.1; float f(){float x = 0.2; return x;}", "reserved local"),
        ("float f(){return TIME;} float x = f();", "unsupported function"),
        ("float x = IMG_NORM_PIXEL(vec2(0),vec2(0)).r;", "unsupported function"),
        ("float x = TIME; const float y = x;", "inaccessible identifier"),
        ("float x = 1.0; float x = 2.0;", "unique typed helper"),
        ("float x = 1.0; void main(){x=2.0;gl_FragColor=vec4(x);}", "mutable local"),
    ],
)
def test_global_aliases_do_not_add_mutable_state_or_hidden_resources(source, match):
    with pytest.raises(ValueError, match=match):
        compile_code(source + (" void main(){gl_FragColor=vec4(0);}" if "main()" not in source else ""))


def test_dynamic_alias_chains_have_existing_work_limits():
    text = "float a0 = TIME; "
    for index in range(1, 8):
        text += f"float a{index} = a{index-1} + a{index-1}; "
    with pytest.raises(ValueError, match="depth|budget"):
        compile_code(text + "void main(){gl_FragColor=vec4(a7);}")


@pytest.mark.isf_gl
def test_readonly_alias_follows_source_time_and_native_pass_size(tmp_path):
    need_context()
    passes = [{"TARGET": "down", "WIDTH": "$WIDTH / 2", "HEIGHT": "$HEIGHT"}, {}]
    p, path = project(tmp_path, passes, "gl_FragColor = vec4(0.0);")
    source = path.read_text(encoding="utf-8")
    path.write_text(
        source.replace(
            "void main() {gl_FragColor = vec4(0.0);}",
            """
            float horizontal = RENDERSIZE.x / 128.0;
            float shift = TIME * 0.25;
            vec2 state = vec2(horizontal, shift);
            void main() {
                vec4 sampleDown = IMG_THIS_NORM_PIXEL(down);
                gl_FragColor = PASSINDEX == 0
                    ? vec4(state.x, state.y, 0.0, 1.0)
                    : vec4(sampleDown.r, sampleDown.g, horizontal, 1.0);
            }
            """,
        ),
        encoding="utf-8",
    )
    data = p.data
    data["layers"][0]["isf_audio"]["shader"]["sha256"] = sha256(path.read_bytes()).hexdigest()
    with closing(Compositor(Project(data, tmp_path), layer_cache=False)) as c:
        assert pixel(c, 0) == pytest.approx((128, 0, 255), abs=1)
        assert pixel(c, 30) == pytest.approx((128, 32, 255), abs=1)
        assert pixel(c, 60) == pixel(c, 0)



def test_local_declarations_are_sequential_and_charge_each_initializer():
    _, result = compile_code("""
        float f(float z) { return z * 0.5; }
        void main() {
            float a = f(1.0), b = (TIME > 0.0) ? f(a) : a, c;
            { float temp = b; c = temp; }
            gl_FragColor = vec4(a, b, c, 1.0);
        }
    """)
    assert result["deferred_locals"] == 1
    assert result["expanded_steps"] == 8


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ("float a, b=a;", "uninitialized"),
        ("float a = b, b = 0.0;", "inaccessible"),
        ("float a=0.0, a=1.0;", "duplicate"),
        ("const float a=0.0, b;", "expected"),
        ("float a=0.0,;", "reserved local"),
        ("float a,b,c,d,e,f,g,h,i,j,k,l,m;", "twelve locals"),
        ("float a; {float b=0.0; a=b;} a=b;", "inaccessible"),
        ("mat2 axes; vec2 a=axes[0];", "uninitialized"),
        ("mat2 axes=mat2(1.0); vec2 a=axes[2];", "in-range literal column"),
        ("mat3 axes=mat3(1.0); int j=0; vec3 a=axes[j];", "in-range literal column"),
        ("mat2 axes=mat2(1.0); axes[0]=vec2(1.0);", "literal component"),
        ("mat2 axes=mat2(1.0); float a=axes[0][0];", "literal component"),
    ],
)
def test_local_groups_and_matrices_preserve_scope_and_initialization(body, match):
    with pytest.raises(ValueError, match=match):
        compile_code("void main(){" + body + "gl_FragColor=vec4(1.0);}")


@pytest.mark.isf_gl
def test_matrix_value_helpers_and_standalone_scope_render_known_pixels(tmp_path):
    need_context()
    p, _ = fixture(
        tmp_path,
        body="""
        mat2 transform(const in mat2 axes) { return transpose(axes); }
        void main() {
            mat2 axes = mat2(0.25, 0.5, 0.0, 0.75);
            vec2 a, b = axes[0];
            {
                mat2 flip = transform(axes);
                a = flip * vec2(0.5, 0.0);
            }
            gl_FragColor = vec4(a.x, b.y, determinant(axes), 1.0);
        }
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((58, 58)) == pytest.approx((32, 128, 48), abs=1)
        assert comp.frame(60)[0].tobytes() == comp.frame(0)[0].tobytes()

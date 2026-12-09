"""Validate source compatibility without compiling arbitrary vertex files."""

from contextlib import closing
from hashlib import sha256
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_compat import desktop_fragment
from framerudiments.isf_vertex import PINS, vertex_source
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, pin, scene

fixture = sprite_fixture
HEADER = '/*{"ISFVSN":"2"}*/\n'
PROBE = (
    HEADER
    + """
#if __VERSION__ <= 120
varying vec2 left_coord;
#else
in vec2 left_coord;
#endif
#define CHANNEL 0.5
void main() { gl_FragColor = vec4(left_coord.x, CHANNEL, 0.0, 1.0); }
"""
)


def test_exact_desktop_conditions_and_tokenwise_numeric_expansion():
    result, summary = desktop_fragment(
        """
#ifdef GL_ES
precision mediump float;
#else
#define AMOUNT 0.25
#endif
#ifndef GL_ES
float a = AMOUNT + AMOUNT_extra + 1e-6;
#endif
#if __VERSION__ <= 120
unsupported_old_path();
#else
float b = AMOUNT;
#endif
""",
        reserved=set(),
    )
    assert "#" not in result and "precision" not in result and "unsupported_old_path" not in result
    assert "0.25" in result and "AMOUNT_extra" in result and "1e-6" in result
    assert summary == {"numeric_aliases": 1, "desktop_guards": 3}


@pytest.mark.parametrize(
    "directive",
    [
        "#include file.fs",
        "#define f(x) (x)",
        "#define A 1 + 2",
        "#define A 1e309",
        "#define A 1\n#define A 2",
        "#define gl_FragCoord 1",
        "#define TIME 1",
        "#if 1\n#endif",
        "#ifdef GL_ES\n#include hidden.fs\n#endif",
        "#ifdef GL_ES\n#else\n#else\n#endif",
        "#ifdef GL_ES",
        "#endif",
        "#version 120",
        "#define A 1 \\",
        "float a; #define A 1",
    ],
)
def test_rejects_other_directives_even_in_inactive_paths(directive):
    with pytest.raises(ValueError):
        desktop_fragment(directive, reserved={"TIME"})


def test_varyings_require_exact_profile_and_scalar_control():
    raw = PROBE.encode()
    with pytest.raises(ValueError, match="matching pinned vertex profile"):
        compile_fragment(raw, [])
    source, evidence = compile_fragment(raw, [], vertex="clamped-neighbours-v1")
    assert evidence["vertex_profile"] == "clamped-neighbours-v1" and evidence["numeric_aliases"] == 1
    assert evidence["varyings"] == ["left_coord"]
    assert source.count("#") == 1 and "in vec2 left_coord;" in source
    with pytest.raises(ValueError, match="needs the declared float input spread"):
        compile_fragment(raw, [{"type": "color", "name": "spread"}], vertex="clamped-spread-v1")
    with pytest.raises(ValueError, match="matching pinned vertex profile"):
        compile_fragment(raw.replace(b"left_coord", b"unknown_coord"), [], vertex="clamped-neighbours-v1")


def supplied_pair(root, monkeypatch):
    frag = root / "probe.fs"
    frag.write_text(PROBE, encoding="utf-8")
    vertex = root / "probe.vs"
    # Deliberately not compilable: only the host's built-in program may be compiled.
    raw = b"recognised test-only companion, not executable GLSL"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), "clamped-neighbours-v1")
    return frag, vertex


def test_catalogue_reports_pin_and_refuses_unknown_present_companion(tmp_path, monkeypatch):
    _, vertex = supplied_pair(tmp_path, monkeypatch)
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "static-subset-match"
    assert row["vertex_companion"]["file"] == "probe.vs"
    assert row["vertex_companion"]["sha256"] == sha256(vertex.read_bytes()).hexdigest()
    vertex.write_bytes(b"changed")
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "not-supported" and "not a recognised" in row["reason"]


@pytest.mark.isf_gl
def test_native_vertex_adapter_never_compiles_companion_bytes(fixture, monkeypatch):
    need_context()
    root = fixture[3]
    frag, vertex = supplied_pair(root, monkeypatch)
    p = scene(
        fixture, None, changes=lambda opts: opts.update(shader=pin(root, frag), vertex=pin(root, vertex))
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        image = c.frame(0)[0]
        assert image.getpixel((10, 30)) == pytest.approx((2, 128, 0), abs=1)
        # The clamped left coordinate interpolates from 0 to 63/64 across a width of 64.
        assert image.getpixel((73, 30)) == pytest.approx((249, 128, 0), abs=1)
        assert c.layers[0].isf.evidence["vertex_companion"]["profile"] == "clamped-neighbours-v1"



@pytest.mark.parametrize("profile, extent", [
    ("fast-blur-taps-v1", 5), ("edge-blur-taps-v1", 5),
    ("multiscale-blur-taps-v1", 5), ("fixed-glow-taps-v1", 3),
])
def test_tap_arrays_require_the_exact_pinned_extent_and_are_read_only(profile, extent):
    raw = (
        '/*{"ISFVSN":"2"}*/\n'
        f'in vec2 texOffsets[{extent}]; void main() {{ gl_FragColor = vec4(texOffsets[2], 0.0, 1.0); }}'
    ).encode()
    params = [{"name": "blurAmount", "type": "float"}]
    source, report = compile_fragment(raw, params, vertex=profile)
    assert f"in vec2 texOffsets[{extent}];" in source
    vertex = vertex_source(profile, report["varyings"])
    assert "uniform int PASSINDEX;" in vertex
    assert f"out vec2 texOffsets[{extent}];" in vertex
    with pytest.raises(ValueError, match="size must match"):
        compile_fragment(raw.replace(f"[{extent}]".encode(), b"[4]"), params, vertex=profile)
    with pytest.raises(ValueError, match="outside the fixed array"):
        compile_fragment(raw.replace(b"texOffsets[2]", b"texOffsets[8]"), params, vertex=profile)
    with pytest.raises(ValueError, match="mutable local"):
        compile_fragment(raw.replace(b"gl_FragColor =", b"texOffsets[0]=vec2(0); gl_FragColor ="), params, vertex=profile)
    if profile != "fixed-glow-taps-v1":
        with pytest.raises(ValueError, match="declared float input blurAmount"):
            compile_fragment(raw, [], vertex=profile)


@pytest.mark.isf_gl
def test_native_blur_taps_follow_each_pass_axis_and_fill_unavailable_taps(fixture, monkeypatch):
    need_context()
    root = fixture[3]
    vertex = root / "tap-probe.vs"
    raw = b"test-only pinned description, never compiled"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), "fast-blur-taps-v1")
    shader = root / "tap-probe.fs"
    shader.write_text(
        """/*{"ISFVSN":"2","INPUTS":[{"NAME":"blurAmount","TYPE":"float","DEFAULT":4.0}],
        "PASSES":[{"TARGET":"p0"},{"TARGET":"p1"},{"TARGET":"p2"},{"TARGET":"p3"},
        {"TARGET":"p4"},{"TARGET":"p5"},{}]}*/
        in vec2 texOffsets[5];
        void main() {
            if (PASSINDEX == 5) gl_FragColor = vec4(texOffsets[1].x, 0.0, 0.0, 1.0);
            else if (PASSINDEX == 6) {
                float x = IMG_THIS_NORM_PIXEL(p5).r;
                gl_FragColor = vec4(x, texOffsets[1].y, texOffsets[3].x, 1.0);
            } else gl_FragColor = vec4(0.0);
        }""",
        encoding="utf-8",
    )
    for amount, expected in [(4, (121,114,129)), (0, (129,125,129))]:
        p = scene(fixture, None, changes=lambda opts: opts.update(
            shader=pin(root, shader), vertex=pin(root, vertex), controls={"blurAmount": amount}
        ))
        with closing(Compositor(p, layer_cache=False)) as c:
            frame = c.frame(0)[0]
            assert frame.getpixel((42, 34)) == pytest.approx(expected, abs=1)
            assert c.frame(30)[0].tobytes() == frame.tobytes()


@pytest.mark.parametrize("profile", ["pixel-neighbours-v1", "flow-neighbours-v1"])
@pytest.mark.isf_gl
def test_native_neighbour_profiles_use_the_correct_units(fixture, monkeypatch, profile):
    need_context()
    root = fixture[3]
    raw = b"test-only fixed neighbour description"
    vertex = root / "neighbour.vs"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), profile)
    shader = root / "neighbour.fs"
    scale = "RENDERSIZE" if profile == "pixel-neighbours-v1" else "vec2(1.0)"
    shader.write_text(
        HEADER
        + f"in vec2 left_coord; void main() {{gl_FragColor = vec4(left_coord/{scale}, 0.0, 1.0);}}",
        encoding="utf-8",
    )
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, shader), vertex=pin(root, vertex)))
    with closing(Compositor(p, layer_cache=False)) as c:
        frame = c.frame(0)[0]
        # Pixel offsets subtract one full pixel. The normalised, clamped
        # four-pixel variant interpolates its coordinates between vertices.
        expected = (249, 125, 0) if profile == "pixel-neighbours-v1" else (237, 125, 0)
        assert frame.getpixel((73, 34)) == pytest.approx(expected, abs=1)


@pytest.mark.parametrize("profile", ["perspective-quad-v1", "pixel-corner-quad-v1"])
@pytest.mark.isf_gl
def test_native_geometry_profiles_clip_and_restore_the_same_quad(fixture, monkeypatch, profile):
    need_context()
    root = fixture[3]
    raw = b"test-only fixed geometry description"
    vertex = root / "geometry.vs"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), profile)
    shader = root / "geometry.fs"
    if profile == "perspective-quad-v1":
        types = dict.fromkeys(("xrot", "yrot", "zrot", "zoom"), "float")
        small = dict(xrot=0., yrot=0., zrot=0., zoom=.5)
        full = dict(small, zoom=1.)
    else:
        types = dict.fromkeys(("topleft", "topright", "bottomleft", "bottomright"), "point2D")
        small = dict(topleft=[16, 36], topright=[48, 36], bottomleft=[16, 12], bottomright=[48, 12])
        full = dict(topleft=[0, 48], topright=[64, 48], bottomleft=[0, 0], bottomright=[64, 0])
    inputs = [{"NAME": k, "TYPE": t} for k, t in types.items()]
    shader.write_text(
        "/*" + json.dumps({"ISFVSN": "2", "INPUTS": inputs}) + "*/\n"
        "void main(){gl_FragColor = vec4(0.25,0.5,0.75,1.0);}",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="geometry profile needs"):
        compile_fragment(shader.read_bytes(), [], vertex=profile)
    for controls, outer in [(small, (0, 0, 0)), (full, (64, 128, 191))]:
        p = scene(fixture, None, changes=lambda opts: opts.update(
            shader=pin(root, shader), vertex=pin(root, vertex), controls=controls
        ))
        with closing(Compositor(p, layer_cache=False)) as c:
            frame = c.frame(0)[0]
            assert frame.getpixel((12, 12)) == pytest.approx(outer, abs=1)
            assert frame.getpixel((42, 34)) == pytest.approx((64, 128, 191), abs=1)
            assert c.frame(30)[0].tobytes() == frame.tobytes()


def test_legacy_length_value_keeps_the_builtin_callable_and_reserved_names():
    inputs = [{"name": "length", "type": "float"}]
    raw = (HEADER + "void main(){gl_FragColor=vec4(length+length(vec2(0,1)));}").encode()
    source, report = compile_fragment(raw, inputs)
    assert report["uniform_aliases"] == {"length": "isf_host_input_length"}
    assert "isf_host_input_length+length(vec2" in source
    with pytest.raises(ValueError, match="reserved uniform alias"):
        compile_fragment(raw.replace(b"vec2(0,1)", b"vec2(isf_host_input_length,1)"), inputs)
    with pytest.raises(ValueError, match="shadows a host function"):
        compile_fragment(raw, [{"name": "length", "type": "image"}])
    with pytest.raises(ValueError, match="mutable local"):
        compile_fragment(raw.replace(b"gl_FragColor=", b"length=0.0;gl_FragColor="), inputs)


@pytest.mark.parametrize("signature", [
    "float f(const in float size) { size += 1.0; return size; }",
    "float f(float TIME) { TIME += 1.0; return TIME; }",
    "float f(float inputImage) { return inputImage; }",
])
def test_helper_cannot_modify_const_parameters_or_shadow_host_or_sampler(signature):
    inputs = [{"name": "size", "type": "float"}, {"name": "inputImage", "type": "image"}]
    raw = (HEADER + signature + "void main(){gl_FragColor=vec4(1.0);}").encode()
    with pytest.raises(ValueError, match="mutable local|reserved local"):
        compile_fragment(raw, inputs)


@pytest.mark.isf_gl
def test_native_legacy_value_and_matrix_varying_and_parameter_copy(fixture, monkeypatch):
    need_context()
    root = fixture[3]
    raw = b"test-only matrix profile description, never executable"
    vertex = root / "light.vs"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), "light-leak-matrix-v1")
    shader = root / "light.fs"
    shader.write_text(
        """/*{"ISFVSN":"2","INPUTS":[{"NAME":"length","TYPE":"float","DEFAULT":0.25},
          {"NAME":"angle","TYPE":"float","DEFAULT":90},{"NAME":"size","TYPE":"float","DEFAULT":0.1}]}*/
        in mat2 rotmat;
        float adjust(float size) { size *= 2.0; return size; }
        void main() {
            vec2 twist = rotmat * vec2(0.25, 0.0);
            gl_FragColor = vec4(length + length(vec2(0.25, 0.0)), abs(twist.x) + size,
                                abs(twist.y) + adjust(size), 1.0);
        }
        """,
        encoding="utf-8",
    )
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, shader), vertex=pin(root, vertex)))
    with closing(Compositor(p, layer_cache=False)) as c:
        frame = c.frame(0)[0]
        assert frame.getpixel((42, 34)) == pytest.approx((128, 26, 115), abs=1)
        assert c.frame(30)[0].tobytes() == frame.tobytes()
    with pytest.raises(ValueError, match="varying type must match"):
        compile_fragment(
            shader.read_bytes().replace(b"in mat2", b"in vec2"),
            [{"name": "length", "type": "float"}, {"name": "angle", "type": "float"}],
            vertex="light-leak-matrix-v1",
        )


def test_only_local_numeric_precision_hints_are_removed():
    from test_isf_helpers import compile_code

    fragment, report = compile_code("""
        float shade(float a) {
            const highp float baseline = 0.2;
            mediump vec3 tint = vec3(baseline + a);
            return tint.r;
        }
        void main() {
            lowp float c = shade(0.3);;
            gl_FragColor = vec4(c);
        }
    """)
    assert report["local_precision_qualifiers"] == 3 and report["empty_statements"] == 1
    assert not any(keyword in fragment for keyword in ("highp", "mediump", "lowp", ";;"))


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("precision highp float; void main(){gl_FragColor=vec4(1.);}", "global declarations"),
        ("void main(){highp lowp float x=1.;gl_FragColor=vec4(x);}", "numeric declaration"),
        ("void main(){highp bool x=true;gl_FragColor=vec4(1.);}", "numeric declaration"),
        ("void main(){highp sampler2D t;gl_FragColor=vec4(1.);}", "numeric declaration"),
        ("void main(){highp gl_FragColor=vec4(1.);}", "numeric declaration"),
    ],
)
def test_precision_qualifiers_do_not_open_other_declaration_paths(code, message):
    with pytest.raises(ValueError, match=message):
        compile_fragment((HEADER + code).encode(), [])


LEGACY_HELPERS = """
float sign(vec2 a, vec2 b, vec2 c);
float round(float x) { return floor(x); }

float sign(vec2 a, vec2 b, vec2 c) {
    return a.x + b.y + c.x;
}
void main() {
    float r = sign(vec2(0.25, 0.0), vec2(0.0, 0.5), vec2(0.0));
    gl_FragColor = vec4(r, sign(-0.5) + 1.0, round(0.75), 1.0);
}
"""


def test_legacy_names_preserve_unary_builtin_and_prototype_binding():
    source, report = compile_fragment((HEADER + LEGACY_HELPERS).encode(), [])
    assert report["legacy_helpers"] == ["round", "sign"]
    assert report["helpers"] == 2
    assert "float isf_legacy_fn_sign(vec2, vec2, vec2);" in source
    assert "sign(-0.5)" in source and "isf_legacy_fn_round(0.75)" in source
    assert "isf_legacy_fn_sign(-0.5)" not in source


@pytest.mark.parametrize(
    ("shader", "message"),
    [
        ("float round(float x) { return round(x); } void main(){gl_FragColor=vec4(round(0.));}", "unsupported"),
        ("float sign(vec2 a) { return a.x; } void main(){gl_FragColor=vec4(0.);}", "global declarations"),
        ("float round(float x) {return x;} float round(vec2 x){return x.x;}"
         "void main(){gl_FragColor=vec4(0.);}", "unique"),
        ("float isf_legacy_fn_round(float x){return x;} void main(){gl_FragColor=vec4(0.);}", "reserved"),
    ],
)
def test_legacy_helper_alias_does_not_bypass_the_ordinary_helper_guard(shader, message):
    with pytest.raises(ValueError, match=message):
        compile_fragment((HEADER + shader).encode(), [])


@pytest.mark.isf_gl
def test_legacy_helper_uses_the_shaders_maths_instead_of_glsl_builtin(fixture):
    need_context()
    root = fixture[3]
    raw = root / "legacy-helper.fs"
    raw.write_text(HEADER + LEGACY_HELPERS, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, raw)))
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(0)[0].getpixel((16, 16)) == (191, 0, 0)


def test_v1_coordinate_is_a_host_read_and_not_a_local_alias():
    source, report = compile_fragment(
        (HEADER + "void main(){gl_FragColor=vec4(vv_FragNormCoord,0.,1.);}").encode(), []
    )
    assert report["legacy_coord_reads"] == 1 and "vv_FragNormCoord" not in source
    with pytest.raises(ValueError, match="reserved"):
        compile_fragment((HEADER + "void main(){vec2 vv_FragNormCoord=vec2(1.);"
                         "gl_FragColor=vec4(vv_FragNormCoord,0.,1.);}").encode(), [])


SCOPED_CONTROLS = [{"name": "gain", "type": "float"}]
SCOPED_BODY = """
    float red=0.;
    {
        float gain = gain + .25;
        gain += .25;
        red = gain;
    }
    float distance = distance(vec2(0.), vec2(.5, 0.));
    gl_FragColor = vec4(red, gain, distance, 1.);
"""


def scoped_fragment(body, *, helpers="", controls=None):
    if controls is None:
        controls = SCOPED_CONTROLS
    return compile_fragment((HEADER + helpers + "void main() {" + body + "}").encode(), controls)


def test_scoped_values_keep_outer_bindings_visible_to_initializers():
    source, report = scoped_fragment(SCOPED_BODY)
    assert report["scoped_value_bindings"] == 2
    assert "float gain = gain + .25;" in source
    assert "uniform float gain;" in source


@pytest.mark.parametrize(("body", "reason"), [
    ("float gain; gl_FragColor=vec4(1.);", "expected '='"),
    ("float TIME=TIME; gl_FragColor=vec4(TIME);", "reserved"),
    ("float gain=gain; float gain=1.; gl_FragColor=vec4(gain);", "reserved"),
    ("{float gain=gain;} gain=0.; gl_FragColor=vec4(gain);", "mutable local"),
    ("float distance=1.; gl_FragColor=vec4(distance(vec2(0.),vec2(1.)));", "not callable"),
    ("float gain=gain, other=0.; gl_FragColor=vec4(other);", "single initialized"),
])
def test_scoped_values_cannot_escape_or_bypass_other_bindings(body, reason):
    with pytest.raises(ValueError, match=reason):
        scoped_fragment(body)


def test_same_named_local_does_not_become_a_callable_helper():
    with pytest.raises(ValueError, match="not callable"):
        scoped_fragment("float foo=0.; gl_FragColor=vec4(foo(1.));", helpers="float foo(float x){return x;}")


@pytest.mark.isf_gl
def test_same_named_locals_bind_and_restore_at_known_pixels(fixture):
    need_context()
    root = fixture[3]
    raw = root / "scoped.fs"
    header = '/*{"ISFVSN":"2","INPUTS":[{"NAME":"gain","TYPE":"float","DEFAULT":0.25}]}*/'
    raw.write_text(header + "void main() {" + SCOPED_BODY + "}", encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, raw)))
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(0)[0].getpixel((16, 16)) == (191, 64, 128)


ALIAS_SHADOW = """
float ratio = RENDERSIZE.x / RENDERSIZE.y;
float aspect() { return ratio; }
float adjust(float value);
float adjust(float ratio) {
    ratio += .25;
    return ratio + aspect() * .125;
}
void main() {
    gl_FragColor = vec4(adjust(.125), ratio * .25, 0., 1.);
}
"""


def test_alias_lowering_respects_function_parameters():
    source, report = compile_fragment((HEADER + ALIAS_SHADOW).encode(), {})
    assert "return ratio();" in source
    assert "return ratio + aspect()" in source
    assert "ratio() * .25" in source
    assert report["global_aliases"] == 1


@pytest.mark.parametrize("helpers", [
    "float ratio=TIME; float bad(float ratio){return ratio();}",
    "float ratio=TIME; float bad(float ratio, float ratio){return ratio;}",
    "float ratio=TIME; float bad(const float ratio){ratio=.5;return ratio;}",
    "float ratio=TIME; float bad(sampler2D ratio){return 0.;}",
    "float helper(){return TIME;} float bad(float helper){return helper;}",
    "float early(float ratio){return ratio;} float ratio=TIME;",
    "float ratio=TIME; float bad(){ratio=.5;return ratio;}",
    "float ratio=TIME; float bad(){return ratio();}",
])
def test_alias_parameter_scope_does_not_open_other_bindings(helpers):
    with pytest.raises(ValueError):
        compile_fragment((HEADER + helpers + "void main(){gl_FragColor=vec4(1.);}").encode(), {})


@pytest.mark.isf_gl
def test_alias_and_same_named_parameter_have_distinct_values(fixture):
    need_context()
    root = fixture[3]
    raw = root / "alias-param.fs"
    raw.write_text(HEADER + ALIAS_SHADOW, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, raw)))
    with closing(Compositor(p, layer_cache=False)) as comp:
        # Both channels encode the pass aspect ratio independently; red also
        # includes the locally changed parameter passed to adjust().
        assert comp.frame(0)[0].getpixel((16, 16))[:2] == (138, 85)

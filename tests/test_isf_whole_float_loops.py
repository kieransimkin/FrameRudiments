"""Bound legacy GLSL float counters without exposing them as integer indices."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, pin, scene


fixture = sprite_fixture
HEADER = '/*{"ISFVSN":"2"}*/\n'
LEGACY = """
mediump float tap(vec2 at);
highp float tap(in lowp vec2 at) { return .125 + .125 * (at.x + at.y); }
void main() {
    float total = 0.;
    for (float y = .0; y <= 1.; y++)
    for (float x = 1.0; x >= 0.0; --x) {
        total += tap(vec2(x, y));
    }
    gl_FragColor = vec4(total, .125, 0., 1.);
}
"""


def shader(body):
    return compile_fragment((HEADER + body).encode(), {})


def test_glsl_precision_hints_are_not_emitted_and_the_nested_loop_is_bounded():
    source, report = shader(LEGACY)
    assert "float tap(vec2);" in source
    assert "float tap(vec2 at)" in source
    assert not {"highp", "mediump", "lowp"}.intersection(source.split())
    assert "for (float" in source
    assert report["loops"] == 2
    assert report["expanded_steps"] > 8


@pytest.mark.parametrize(("head", "body", "reason"), [
    ("float i=0.5;i<2.0;++i", "x+=i;", "whole-number"),
    ("float i=0.;i<2e0;++i", "x+=i;", "whole-number"),
    ("float i=0.;i<TIME;++i", "x+=i;", "whole-number"),
    ("float i=0.;i<2.0;i+=1.0", "x+=i;", "expected"),
    ("float i=0.;i<17.0;++i", "x+=i;", "1..16 fixed"),
    ("float i=-32768.;i<-32767.;++i", "x+=i;", "outside"),
    ("float i=0.;i<2.0;++i", "i=0.;", "mutable local"),
    ("float i=0.;i<2.0;++i", "x+=v[i];", "vector indexing"),
    ("float i=0.;i<2.0;++i", "for(float j=0.;j<2.;++j)for(float k=0.;k<2.;++k){}", "nesting"),
])
def test_float_loops_do_not_relax_index_work_or_mutability_checks(head, body, reason):
    with pytest.raises(ValueError, match=reason):
        shader(f"void main(){{float x=0.;vec2 v=vec2(1.);for({head}){{{body}}}gl_FragColor=vec4(x);}}")


@pytest.mark.parametrize(("declaration", "reason"), [
    ("highp bool f(){return true;}", "numeric return"),
    ("lowp float f(in mediump sampler2D x){return .0;}", "numeric type"),
    ("highp float f=.0;", "only supported on numeric helpers"),
    ("highp float f(out highp float p){return p;}", "must be typed"),
])
def test_precision_hints_are_limited_to_checked_numeric_signatures(declaration, reason):
    with pytest.raises(ValueError, match=reason):
        shader(declaration + "void main(){gl_FragColor=vec4(0.);}")


@pytest.mark.isf_gl
def test_legacy_nested_float_loop_and_qualified_helper_render_known_pixels(fixture):
    need_context()
    root = fixture[3]
    raw = root / "float-counter.fs"
    raw.write_text(HEADER + LEGACY, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, raw)))
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((16, 16)) == (255, 32, 0)

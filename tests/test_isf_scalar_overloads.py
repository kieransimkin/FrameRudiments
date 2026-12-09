"""Scalar reducers and checked colour-to-scalar forwards retain native GLSL overloads."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene, still
from test_isf_vector_overloads import HEADER, shader

fixture = shared
REDUCE3 = "float shade(vec3 c) {return c.r;}"
REDUCE4 = "float shade(vec4 c) {return c.g * c.a;}"
SAMPLE = "float press(vec2 p, float d) {return d + p.x;}"
WRAP3 = "vec3 press(vec2 p, vec3 c) {return c * press(p, shade(c));}"
WRAP4 = "vec4 press(vec2 p, vec4 c) {return vec4(c.rgb * press(p, shade(c)), 1.0);}"
MAIN = """
void main() {
    vec3 a = press(vec2(0.), vec3(.5,.5,.5));
    vec4 b = press(vec2(.25), vec4(1.,.5,.25,.5));
    gl_FragColor = vec4(a.r, b.r, b.g, 1.);
}
"""


def test_typed_family_is_kept_in_order_and_all_variants_are_checked():
    authored = REDUCE3+REDUCE4+SAMPLE+WRAP3+WRAP4+MAIN
    emitted, guard = shader(authored)
    assert emitted.index("float press(") < emitted.index("vec3 press(") < emitted.index("vec4 press(")
    assert guard["overloaded_helpers"] == guard["overload_forwards"] == 2
    assert guard["helpers"] == 5


@pytest.mark.parametrize("wrapper", [
    WRAP3.replace("shade(c)", "c"),
    WRAP3.replace("shade(c)", "shade(c) + .3"),
    WRAP3.replace("press(p,", "press(p + .2,"),
    WRAP3.replace("return c *", "c *= 2.; return c *"),
    WRAP3.replace("shade(c)", "shade(vec4(c,1.))"),
])
def test_same_family_only_admits_the_proven_shape(wrapper):
    with pytest.raises(ValueError, match="recursive"):
        shader(REDUCE3+REDUCE4+SAMPLE+wrapper+MAIN)


def test_forwarding_requires_visible_exact_reducer():
    with pytest.raises(ValueError, match="recursive"):
        shader(REDUCE3+SAMPLE+WRAP4+REDUCE4+MAIN)


def test_no_prototype_or_duplicate_scalar_signatures():
    for other in ("float shade(vec3 c);", "float shade(vec3 q){return q.g;}"):
        with pytest.raises(ValueError, match="checked distinct"):
            shader(REDUCE3+other+MAIN)


def test_cross_family_cycle_is_rejected_even_before_a_forward():
    sample = SAMPLE.replace("d + p.x", "shade(press(p,vec3(d)))")
    with pytest.raises(ValueError, match="recursive|unsupported function"):
        shader(REDUCE3+sample+WRAP3+MAIN)


def test_scalar_cost_is_charged_inside_the_forward_and_across_a_loop():
    costly = SAMPLE.replace("return d", "for(int i=0;i<16;++i){d+=.01; d*=.9;}return d")
    main = "void main(){vec3 c=vec3(0.);for(int i=0;i<8;++i){c=press(vec2(0.),c);}gl_FragColor=vec4(c,1.);}"
    with pytest.raises(ValueError, match="static budget"):
        shader(REDUCE3+costly+WRAP3+main)


@pytest.mark.isf_gl
def test_different_native_reducers_feed_the_right_colour_variants(fixture):
    need_context()
    root = fixture[3]
    fs = root / "scalar-overload.fs"
    fs.write_text(HEADER+REDUCE3+REDUCE4+SAMPLE+WRAP3+WRAP4+MAIN,encoding="utf-8")
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(root,fs)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        actual = comp.frame(0)[0].getpixel((16,16))
        assert all(abs(a-b) <= 1 for a,b in zip(actual,(64,128,64),strict=True))


@pytest.mark.isf_gl
def test_newsprint_changes_across_frames_and_seeks_exactly(fixture):
    need_context()
    p = scene(fixture,{"file":still(fixture[3])},key="neon-newsprint")
    with closing(Compositor(p,layer_cache=False)) as comp:
        first = comp.frame(0)[0].tobytes()
        assert comp.frame(6)[0].tobytes() != first
        assert comp.frame(0)[0].tobytes() == first

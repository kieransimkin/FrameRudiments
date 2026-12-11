"""Check vector overloads, the shared call budget, and native GLSL selection."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, pin, scene


fixture = sprite_fixture
HEADER = '/*{"ISFVSN":"2"}*/\n'
TAP2 = "vec2 tap(vec2 p) { return p + .25; }"
TAP3 = "vec3 tap(vec3 p) { return p + .5; }"
LEGACY = TAP2 + """
float deltaBeforeSecondDefinition(vec2 p) { return tap(p).x; }
""" + TAP3 + """
void main() {
    gl_FragColor = vec4(deltaBeforeSecondDefinition(vec2(0.)), tap(vec3(.25)).x, 0., 1.);
}
"""


def shader(source):
    return compile_fragment((HEADER + source).encode(), {})


def test_family_preserves_lexical_declaration_order_and_counts_both_implementations():
    source, report = shader(LEGACY)
    assert source.index("vec2 tap(") < source.index("float deltaBeforeSecondDefinition(") < source.index("vec3 tap(")
    assert report["helpers"] == 3
    assert report["overloaded_helpers"] == 1
    assert report["return_sites"] == 3


@pytest.mark.parametrize(("extra", "reason"), [
    ("vec2 tap(vec2 v){return v;}", "distinct unary"),
    ("vec3 tap(vec2 v){return vec3(v,1.);}", "distinct unary"),
    ("vec3 tap(vec2 v, float k){return vec3(v,k);}", "distinct unary"),
    ("float tap(float v){return v;}", "distinct unary"),
    ("vec3 tap(vec3 v);", "distinct unary"),
    ("vec3 tap(vec3 v){return tap(v);}", "recursive"),
    ("vec3 tap(vec3 v){return vec3(tap(v.xy),.0);}", "recursive"),
    ("vec3 tap(vec3 v){if(TIME>0.)return v;}", "return a value on every path"),
])
def test_overloads_do_not_allow_other_signature_forms_or_unchecked_bodies(extra, reason):
    with pytest.raises(ValueError, match=reason):
        shader(TAP2 + extra + "void main(){gl_FragColor=vec4(0.);}")


def test_overloaded_family_cannot_extend_a_forward_prototype():
    with pytest.raises(ValueError, match="distinct unary"):
        shader("vec2 tap(vec2 p);" + TAP2 + TAP3 + "void main(){gl_FragColor=vec4(0.);}")


def test_overload_definitions_count_toward_helper_limit():
    helpers = "".join(f"float f{i}(float x){{return x;}}" for i in range(15))
    with pytest.raises(ValueError, match="sixteen helper definitions"):
        shader(helpers + TAP2 + TAP3 + "void main(){gl_FragColor=vec4(0.);}")


def test_call_charges_the_heaviest_overload_even_when_cheap_one_is_selected():
    slow = "vec3 tap(vec3 p){for(int i=0;i<16;++i){p+=.1;p*=.9;}return p;}"
    main = "void main(){vec2 p=vec2(0.);for(int i=0;i<8;++i){p=tap(p);}gl_FragColor=vec4(p,0.,1.);}"
    shader(TAP2 + main)
    with pytest.raises(ValueError, match="static budget"):
        shader(TAP2 + slow + main)


@pytest.mark.isf_gl
def test_known_pixels_for_both_native_overloads(fixture):
    need_context()
    root = fixture[3]
    fs = root / "overloads.fs"
    fs.write_text(HEADER + LEGACY, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, fs)))
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((16, 16)) == (64, 191, 0)

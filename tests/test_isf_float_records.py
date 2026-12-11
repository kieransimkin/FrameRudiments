"""Checked scalar record fields are tracked individually without changing GLSL types."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene
from test_isf_vector_overloads import HEADER, shader

fixture = shared
STRUCT = "struct Sample { float red; float green_tint; float blue; };"
FACTORY = """
Sample makeValue(float choice) {
    Sample result;
    result.red = .25;
    if (choice > .5) result.green_tint = .75;
    else result.green_tint = .5;
    result.blue = 1. - result.red;
    return result;
}
"""
USE = "vec4 shade(Sample a) {return vec4(a.red, a.green_tint, a.blue, 1.);}"
MAIN = "void main() {Sample sample = makeValue(.2); gl_FragColor = shade(sample);}"


def test_float_record_preserves_native_glsl_and_tracks_fields_through_branches():
    emitted, guard = shader(STRUCT + FACTORY + USE + MAIN)
    assert STRUCT in emitted
    assert "Sample makeValue(float choice)" in emitted
    assert guard["record_types"] == {"Sample": ["red", "green_tint", "blue"]}
    assert guard["component_initializers"] == 4


@pytest.mark.parametrize("code,reason", [
    (STRUCT.replace("float blue;", "vec2 blue;"), "scalar float fields"),
    (STRUCT.replace("float blue;", "Sample blue;"), "scalar float fields"),
    (STRUCT.replace("blue;", "red;"), "unique, non-reserved"),
    (STRUCT.replace("blue;", "blur[2];"), "expected ';'"),
    ("struct Sample {};","at least one float field"),
    (STRUCT + STRUCT, "unique checked record"),
    (STRUCT + STRUCT.replace("Sample", "TIME"), "unique checked record"),
    (STRUCT + FACTORY.replace("else result.green_tint = .5;", "") + USE + MAIN, "uninitialized components"),
    (STRUCT + FACTORY.replace("result.red = .25;", "result.red += .25;") + USE + MAIN, "initialized components"),
    (STRUCT + FACTORY.replace("result.blue =", "result[0] =") + USE + MAIN, "field names, not subscripts"),
    (STRUCT + FACTORY.replace("1. - result.red", "result.nope") + USE + MAIN, "no field nope"),
    (STRUCT + FACTORY.replace("1. - result.red", "result.red()") + USE + MAIN, "not methods"),
    (STRUCT+"Sample globalArray[3];", "scratch arrays"),
    (STRUCT+"Sample stored = Sample(.1,.2,.3);", "global aliases"),
    (STRUCT+"void main(){Sample data[2]; gl_FragColor=vec4(0.);}", "scalar or vector elements"),
    (STRUCT+"void main(){Sample a=Sample(1.,0.); gl_FragColor=vec4(a.red);}", "argument list"),
    ("void main(){gl_FragColor=vec4(0.);}"+STRUCT,"before main"),
])
def test_rejects_unproved_fields_and_other_record_layouts(code,reason):
    with pytest.raises(ValueError, match=reason):
        shader(code)


@pytest.mark.isf_gl
def test_compound_field_operations_and_full_copies_match_known_pixels(fixture):
    need_context()
    root = fixture[3]
    path = root / "records.fs"
    main = """
    void main() {
        Sample first = makeValue(.2);
        Sample copy;
        copy = first;
        Sample extra = Sample(.125, copy.green_tint, .25);
        copy.red += extra.red;
        gl_FragColor = shade(copy);
    }
    """
    path.write_text(HEADER+STRUCT+FACTORY+USE+main,encoding="utf-8")
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(root,path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        pixel = comp.frame(0)[0].getpixel((16,16))
        assert all(abs(a-b)<=1 for a,b in zip(pixel,(96,128,191),strict=True))

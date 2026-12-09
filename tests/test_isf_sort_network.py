"""Exact legacy compare/exchange forms still pass the ordinary body guard."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared
SWAP = "#define pair(a,b) tmp=a; a=min(a,b); b=max(tmp,b);\n"
THREE = "#define triple(a,b,c) pair(a,b); pair(b,c); pair(a,b);\n"
GATHER = """
for(int xx=-1;xx<=1;++xx) {
    for(int yy=-1;yy<=1;++yy) {
        vec2 offset = vec2(float(xx),float(yy));
        buf[(xx+1)*3+(yy+1)] = IMG_PIXEL(inputImage, gl_FragCoord.xy + offset * radius);
    }
}
"""
HEADER = dict(ISFVSN="2",INPUTS=[
    dict(NAME="inputImage",TYPE="image"),dict(NAME="radius",TYPE="float",DEFAULT=1.)])


def source(code):
    return ("/*"+json.dumps(HEADER)+"*/\n"+code).encode()


def compiled(code):
    raw=source(code)
    return compile_fragment(raw,shader_inputs(_metadata(raw)))


def test_exact_gather_fills_all_nine_slots_in_lexical_order():
    code = SWAP+THREE+"void main(){vec4 buf[9];"+GATHER+"vec4 tmp; triple(buf[0],buf[1],buf[8]);gl_FragColor=buf[1];}"
    text,guard=compiled(code)
    assert guard["grid_gathers"] == 1 and guard["sorting_macros"] == 2
    assert [text.index(f"buf[{i}] = IMG_PIXEL") for i in range(9)] == sorted(
        text.index(f"buf[{i}] = IMG_PIXEL") for i in range(9)
    )
    assert guard["component_initializers"] == 9


@pytest.mark.parametrize("edit", [
    lambda s: s.replace("(xx+1)*3","(xx+1)*4"),
    lambda s: s.replace("yy<=1","yy<=0"),
    lambda s: s.replace("IMG_PIXEL","IMG_NORM_PIXEL"),
    lambda s: s.replace("++yy","yy++"),
])
def test_other_affine_or_unproved_gathers_are_not_accepted(edit):
    with pytest.raises(ValueError,match="array index"):
        compiled(SWAP+"void main(){vec4 buf[9];"+edit(GATHER)+"gl_FragColor=buf[0];}")


@pytest.mark.parametrize("body,problem", [
    ("pair(a,a);","distinct arguments"),
    ("pair(a,tmp);","separate scratch"),
    ("pair(a+1.,b);","local names or literal array cells"),
    ("if(TIME>0.) pair(a,b);","standalone statement"),
    ("pair(a,b)","distinct arguments"),
    ("pair(a, TIME);","mutable local"),
])
def test_macro_operands_cannot_escape_scope_or_modify_uniforms(body,problem):
    with pytest.raises(ValueError,match=problem):
        compiled(SWAP+"void main(){float a=.8,b=.2,tmp;"+body+"gl_FragColor=vec4(a);}")


def test_statement_macros_cannot_inject_other_operations():
    for macro in (SWAP.replace("max(tmp,b)","sin(b)"),SWAP+"#define arbitrary(a,b) pair(a,b); discard;\n"):
        with pytest.raises(ValueError,match="general macros"):
            compiled(macro+"void main(){gl_FragColor=vec4(1.);}")


@pytest.mark.isf_gl
def test_native_three_sample_median_matches_known_value(fixture):
    need_context()
    root=fixture[3]
    path=root/"median.fs"
    raw=source(THREE+SWAP+"void main() { gl_FragColor=vec4(0.); }")  # Composition requires earlier definitions.
    with pytest.raises(ValueError,match="general macros"):
        compile_fragment(raw,shader_inputs(_metadata(raw)))
    path.write_bytes(source(SWAP+THREE+"void main(){float a=.8,b=.2,c=.5,tmp;triple(a,b,c);gl_FragColor=vec4(b);}"))
    from test_isf_image_filters import still
    p=scene(fixture,{"file":still(root)},changes=lambda o:o.update(shader=pin(root,path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        rgb=comp.frame(0)[0].getpixel((16,16))
        assert all(abs(x-64)<=1 for x in rgb)

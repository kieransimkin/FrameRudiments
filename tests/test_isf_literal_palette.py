"""Literal palettes lower to a bounded lookup only after full structural proof."""

from contextlib import closing
import json
from pathlib import Path

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared
CONSTANTS = """
const vec3 red=vec3(1.,0.,0.);
const vec3 green=vec3(0.,255./255.,0.);
const vec3 blue=vec3(0.,0.,1.);
"""
TABLE = """
vec3 shade(int group, int note) {
    vec3 result=vec3(0.);
    if(group==0) {
        if(note==0) result.rgb=red;
        else if(note==1) result.rgb=green;
    } else if(group==1) {
        if(note==0) result.rgb=blue;
        else if(note==1) result.rgb=red;
    }
    return result;
}
"""
MAIN = "void main(){gl_FragColor=vec4(shade(1,0),1.);}"


def raw(text):
    return ('/*{"ISFVSN":"2"}*/\n' + text).encode()


def compiled(text):
    return compile_fragment(raw(text),[])


def test_rectangular_table_checks_range_and_preserves_constants():
    emitted, stats = compiled(CONSTANTS+TABLE+MAIN)
    assert "const vec3 isf_palette_data_shade[4] = vec3[4](red, green, blue, red)" in emitted
    assert "clamp(group, 0, 1) * 2 + clamp(note, 0, 1)" in emitted
    assert "note < 0 || note >= 2" in emitted
    assert stats["palette_cells"] == 4


@pytest.mark.parametrize("table", [
    TABLE.replace("note==1) result.rgb=red", "note==2) result.rgb=red"),
    TABLE.replace("else if(note==1) result.rgb=red;", ""),
    TABLE.replace("note==1) result.rgb=red", "note==1) result.rgb=red*green"),
    TABLE.replace("vec3 result=vec3(0.)", "vec3 result=vec3(1.)"),
    TABLE.replace("vec3 result=vec3(0.);","vec3 result=vec3(0.); group+=1;"),
    TABLE.replace("result.rgb=red", "result.r=red.r"),
    "vec3 shade(int group, int note);" + TABLE,
])
def test_ragged_mutable_or_nonliteral_tables_keep_original_logic(table):
    emitted, stats = compiled(CONSTANTS+table+MAIN)
    assert "isf_palette_data_shade" not in emitted
    assert stats["palette_cells"] == 0


def test_named_palettes_are_allowed_without_allowing_more_complex_constants():
    many = "".join(f"const vec3 p{i}=vec3(.25,.5,1.);" for i in range(12))
    _, stats = compiled(many+CONSTANTS+TABLE+MAIN)
    assert stats["constants"] == 15
    state = "".join(f"const vec3 p{i}=vec3(.25,.5,1.)*.02;" for i in range(9))
    with pytest.raises(ValueError,match="eight typed constants"):
        compiled(state+CONSTANTS+TABLE+MAIN)


def test_palette_storage_names_are_not_available_to_source_or_host_controls():
    with pytest.raises(ValueError,match="reserved palette"):
        compiled(CONSTANTS+TABLE+MAIN.replace("shade(1,0)","isf_palette_data_shade[0]"))
    data = dict(ISFVSN="2",INPUTS=[dict(NAME="isf_palette_data_shade", TYPE="float", DEFAULT=0)])
    source = ("/*"+json.dumps(data)+"*/"+CONSTANTS+TABLE+MAIN).encode()
    with pytest.raises(ValueError,match="reserved name"):
        compile_fragment(source,_metadata(source)["inputs"])


@pytest.mark.isf_gl
@pytest.mark.parametrize(("row","column","expected"), [
    (0,0,(255,0,0)), (0,1,(0,255,0)), (1,0,(0,0,255)), (1,1,(255,0,0)),
    (-1,0,(0,0,0)), (0,2,(0,0,0)), (9999,9999,(0,0,0)),
])
def test_glsl_lookup_matches_each_cell_and_out_of_range_default(fixture,row,column,expected):
    need_context()
    root=fixture[3]
    path=root/"palette.fs"
    path.write_bytes(raw(CONSTANTS+TABLE+MAIN.replace("shade(1,0)",f"shade({row},{column})")))
    p=scene(fixture,None,changes=lambda o:o.update(shader=pin(root,path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((16,16)) == expected


def test_gallery_shader_exercises_a_larger_palette_than_legacy_constant_cap():
    path=Path(__file__).resolve().parents[1]/"examples/isf-filters/harbour-chromatone.fs"
    source=path.read_bytes()
    _,report=compile_fragment(source,_metadata(source)["inputs"])
    assert report["palette_cells"] == report["constants"] == 12

"""Legacy display-only metadata and immutable local counts stay tightly scoped."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still

fixture = shared


def source(metadata, statements="gl_FragColor=vec4(1.);"):
    return ("/*"+metadata+"*/void main(){"+statements+"}").encode()


@pytest.mark.parametrize("fields", ['"DESCRIPTION":"","DESCRIPTION":"Neon"', '"DESCRIPTION":"Neon","DESCRIPTION":""'])
def test_root_display_description_can_contain_one_legacy_empty_duplicate(fields):
    data = _metadata(source('{"ISFVSN":"2",'+fields+'}'))
    assert data["description"] == "Neon"
    assert data["legacy_blank_description"] is True


@pytest.mark.parametrize("fields", [
    '"DESCRIPTION":"First","DESCRIPTION":"Second"',
    '"DESCRIPTION":"","DESCRIPTION":""',
    '"DESCRIPTION":"","DESCRIPTION":"   "',
    '"DESCRIPTION":"","DESCRIPTION":3',
    '"DESCRIPTION":"","DESCRIPTION":"Valid","DESCRIPTION":""',
    '"DESCRIPTION":"","DESCRIPTION":"Valid","PASSES":[{"DESCRIPTION":"","DESCRIPTION":"Nested"}]',
    '"DESCRIPTION":"","DESCRIPTION":"Valid","INPUTS":[{"NAME":"x","NAME":"y","TYPE":"float"}]',
])
def test_other_duplicate_keys_or_ambiguous_descriptions_still_fail(fields):
    with pytest.raises(ValueError,match="Duplicate JSON key"):
        _metadata(source('{"ISFVSN":"2",'+fields+'}'))


def test_description_compatibility_cannot_hide_nonfinite_numbers():
    with pytest.raises(ValueError,match="Non-finite JSON"):
        _metadata(source('{"ISFVSN":"2","DESCRIPTION":"","DESCRIPTION":"One","VSN":NaN}'))


def compiled(statements):
    return compile_fragment(source(json.dumps({"ISFVSN":"2"}),statements),[])


def loop(count,extra=""):
    return f"int n={count};{extra} float sum=0.;for(int i=0;i<n;++i){{sum+=.01;}}gl_FragColor=vec4(sum);"


def test_fixed_local_count_is_not_rewritten():
    emitted,guard = compiled(loop(30))
    assert "int n=30;" in emitted and "i<n" in emitted
    assert guard["control_loops"] == 1


@pytest.mark.parametrize("body,reason", [
    (loop(33),"1..32 iterations"),
    (loop(30,"n-=1;"),"literal integer constants"),
    (loop(30,"if(TIME>.2) n=1;"),"literal integer constants"),
    (loop(30).replace("gl_FragColor","n=4;gl_FragColor"),"literal integer constants"),
    (loop(30).replace("sum+=.01;","n-=1;sum+=.01;"),"literal integer constants"),
    (loop(30).replace("sum+=.01;","for(int j=0;j<16;++j){sum+=.01;}"),"static budget"),
])
def test_fixed_local_proof_does_not_admit_mutation_or_expensive_loops(body,reason):
    with pytest.raises(ValueError,match=reason):
        compiled(body)


@pytest.mark.isf_gl
def test_afterdark_rays_changes_with_time_and_seeks_exactly(fixture):
    need_context()
    p = scene(fixture,{"file":still(fixture[3])},key="afterdark-rays")
    with closing(Compositor(p,layer_cache=False)) as comp:
        first=comp.frame(0)[0].tobytes()
        assert comp.frame(11)[0].tobytes()!=first
        assert comp.frame(0)[0].tobytes()==first

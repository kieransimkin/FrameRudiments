"""Exact-byte admission never widens the structural checker for new code."""

from hashlib import sha256

import pytest

from framerudiments import isf_legacy_profiles as legacy
from framerudiments.isf_legacy_city import clean_header
from framerudiments.io import parse_json
from framerudiments.sonic_isf import compile_fragment


def test_registry_has_19_distinct_desktop_programs():
    profiles = legacy.reviewed_profiles()
    assert len(profiles) == 19
    assert len({row[0] for row in profiles.values()}) == 19
    assert profiles[legacy.CITY_FRAGMENT_SHA256][0] == "City Lights.fs"
    assert all(callable(adapt) and notes and type(trips) is int for _, adapt, notes, trips in profiles.values())


def test_one_changed_byte_falls_back_to_normal_guard(monkeypatch):
    raw = (
        b'/*{"ISFVSN":"2"}*/\nvoid main(){float sum=0.;'
        b'for(int i=0;i<40;++i){sum+=float(i);}gl_FragColor=vec4(sum);}'
    )
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(legacy, "reviewed_profiles", lambda: {digest: ("sample.fs", lambda body: body, "Test pin", 40)})
    source, report = compile_fragment(raw, [])
    assert report["legacy_profile"]["source_sha256"] == digest
    assert report["legacy_profile"]["reviewed_max_loop_trips"] == 40
    assert report["pass_reads"] is None   # No inferred native sampler aliases.
    assert "gl_FragColor" not in source
    with pytest.raises(ValueError, match="fixed iterations"):
        compile_fragment(raw + b" ", [])


@pytest.mark.parametrize("unsafe", [
    '#include "something.glsl"\n',
    "void helper(){while(true){}}\n",
    "layout(location=3) uniform float custom;\n",
])
def test_profile_adapters_cannot_introduce_extra_native_abi(monkeypatch, unsafe):
    raw = b'/*{"ISFVSN":"2"}*/\nvoid main(){gl_FragColor=vec4(0.);}'
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(
        legacy, "reviewed_profiles", lambda: {digest: ("sample.fs", lambda body: unsafe + body, "Test pin", 0)},
    )
    with pytest.raises(ValueError, match="reviewed desktop ABI"):
        compile_fragment(raw, [])


def test_city_disambiguates_only_its_reviewed_description():
    header = '{"PASSES":[{"TARGET":"edges","DESCRIPTION":"PASSINDEX is 0","DESCRIPTION":"Pass 0"}]}'
    assert parse_json(clean_header(header))["PASSES"][0]["DESCRIPTION"] == "Pass 0"
    with pytest.raises(ValueError, match="duplicate metadata layout"):
        clean_header(header.replace("edges", "other"))
    with pytest.raises(ValueError, match="exact reviewed vertex companion"):
        legacy.city_vertex(b"void main(){}", legacy.CITY_VERTEX_SHA256)

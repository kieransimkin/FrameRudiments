"""Inlining preserves an exact pinned source sample and never waives its cost."""

from pathlib import Path

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment

HEADER = b'''/*{"ISFVSN":"2","INPUTS":[{"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},{"NAME":"progress","TYPE":"float","DEFAULT":0,"MIN":0,"MAX":1}]}*/'''
FORWARD = "vec4 tap(vec2 p){return IMG_NORM_PIXEL(startImage,p);}"
MAIN = "void main(){gl_FragColor=tap(vec2(.25,.75));}"


def compile_source(source):
    raw = HEADER + source.encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


def test_one_sample_is_charged_and_coordinate_evaluated_once():
    source, report = compile_source(FORWARD + MAIN)
    assert "IMG_NORM_PIXEL(startImage, vec2(.25,.75))" in source
    assert report["inlined_image_reads"] == 1
    assert report["expanded_calls"] == 2  # one vec2 constructor and one sample
    assert report["expanded_steps"] == 1


@pytest.mark.parametrize("forward", [
    FORWARD.replace(",p)", ",p+.01)"),
    FORWARD.replace("IMG_NORM_PIXEL", "IMG_PIXEL"),
    FORWARD.replace("return", "p*=.99; return"),
    "vec4 tap(vec2 p);" + FORWARD,
    FORWARD.replace("return IMG", "return vec4(0.)+IMG"),
])
def test_modified_coordinates_body_and_prototypes_are_not_inlined(forward):
    source, report = compile_source(forward + MAIN)
    assert "tap(vec2(.25,.75))" in source
    assert report["inlined_image_reads"] == 0
    assert report["expanded_calls"] >= 3


def test_nested_forwarding_calls_use_both_bound_sources():
    two = "vec4 other(vec2 p){return IMG_NORM_PIXEL(endImage,p);}"
    body = "void main(){gl_FragColor=tap(other(vec2(.25,.75)).xy);}"
    source, report = compile_source(FORWARD + two + body)
    assert "IMG_NORM_PIXEL(startImage, IMG_NORM_PIXEL(endImage, vec2(.25,.75)).xy)" in source
    assert report["inlined_image_reads"] == 2
    assert report["expanded_calls"] == 3


def test_unproved_argument_syntax_keeps_original_call_and_cost():
    call = "tap(TIME>0. ? vec2(.2) : vec2(.3))"
    emitted, report = compile_source(FORWARD + f"void main(){{gl_FragColor={call};}}")
    assert call in emitted
    assert report["inlined_image_reads"] == 0


def test_source_transition_uses_real_lowering_not_a_budget_increase(monkeypatch):
    p = Path(__file__).resolve().parents[1] / "examples/isf-transitions/prismatic-smear.fs"
    raw = p.read_bytes()
    controls = shader_inputs(_metadata(raw))
    _, report = compile_fragment(raw, controls)
    assert 200 <= report["expanded_steps"] <= 256
    assert report["inlined_image_reads"] == 4
    import framerudiments.sonic_isf as module
    splitter = module.split_functions
    monkeypatch.setattr(module, "split_functions",
                        lambda *a, **kw: splitter(*a, **dict(kw, forward_images=())))
    with pytest.raises(ValueError, match="static budget"):
        compile_fragment(raw, controls)

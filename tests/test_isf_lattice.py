"""Exact two-lane lattice math and narrow opacity folding."""

from pathlib import Path

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment

RAW = (Path(__file__).resolve().parents[1] / "examples/isf-filters/amber-repeater.fs").read_bytes()


def compile_source(raw):
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


def test_two_wrap_lanes_and_opacity_are_coalesced_under_normal_budget():
    source, report = compile_source(RAW)
    assert report["vector_lattice_helpers"] == 1
    assert report["folded_lattice_opacity"] == 1
    assert report["expanded_steps"] < 256
    assert "return mod(loc*(1.0/zl)" in source
    assert "float opacity = clamp(base + fade * float(i), 0.0, 1.0);" in source
    assert source.count("IMG_NORM_PIXEL(inputImage,uv)") == 1
    assert "i<6" in source


@pytest.mark.parametrize(("old", "new"), [
    (b"returnMe.y = (returnMe.y)*zoomMult", b"returnMe.y = (returnMe.y)*zoomMult*0.9"),
    (b"returnMe.y = mod(returnMe.y", b"returnMe.y = mod(returnMe.x"),
    (b"return returnMe;", b"return returnMe.yx;"),
])
def test_nearby_unequal_lane_math_is_not_coalesced(old, new):
    assert old in RAW
    _, report = compile_source(RAW.replace(old, new))
    assert "vector_lattice_helpers" not in report
    assert "folded_lattice_opacity" not in report


def test_opacity_clamp_must_be_immediate_and_canonical():
    old = b"opacity = clamp(opacity,0.0,1.0);"
    assert old in RAW
    for altered in (b"opacity = clamp(opacity,0.0,0.91);", b"opacity *= .91; " + old):
        _, report = compile_source(RAW.replace(old, altered))
        assert report["vector_lattice_helpers"] == 1
        assert report["folded_lattice_opacity"] == 0

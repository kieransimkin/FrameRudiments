"""The CMYK vector pass must preserve all five authored sample positions."""

from pathlib import Path

import pytest

from framerudiments.gl_shader_guard import _strip_comments
from framerudiments.isf_cmyk_dots import lower_cmyk_dots
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment

RAW = (Path(__file__).resolve().parents[1] / "examples/isf-filters/ink-register-lookaround.fs").read_bytes()


def test_coalesces_exact_ink_conversions_within_ordinary_work_budget():
    source, report = compile_fragment(RAW, shader_inputs(_metadata(RAW)))
    assert report["cmyk_vectorized_inks"]
    assert "vec4((1.0 - rgb.xyz - k) / (1.0 - k), k)" in source
    assert source.count("IMG_PIXEL(inputImage, renderDotLoc)") == 2  # center + the four-visit neighbor site
    assert "i<4" in source and "j<4" in source
    assert report["expanded_steps"] <= 256


@pytest.mark.parametrize(("old", "new"), [
    ("ret.x = (1.0-inColor.x-ret.w)", "ret.x = (1.0-inColor.y-ret.w)"),
    ("float imageChannelAmount = renderDotImageColorCMYK[i]", "float imageChannelAmount = renderDotImageColorCMYK[j]"),
    ("separation = distance(gl_FragCoord.xy,renderDotLoc);",
     "separation = distance(gl_FragCoord.xy,renderDotLoc) + imageChannelAmount;"),
    ("for (i=0; i<4; ++i)", "for (i=1; i<4; ++i)"),
    ("vec2 gridOriginLoc = floor(back * gl_FragCoord.xy / gridSize);",
     "} vec2 gridOriginLoc = floor(back * gl_FragCoord.xy / gridSize);"),
])
def test_unknown_ink_flow_is_not_rewritten(old, new):
    source = _strip_comments(RAW.decode().split("*/", 1)[1])
    assert old in source
    near_miss = source.replace(old, new, 1)
    assert lower_cmyk_dots(near_miss) == (near_miss, False)

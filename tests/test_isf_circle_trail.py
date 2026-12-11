"""Keep first-hit ordering and scope the 32-tap allowance to the checked trail."""

from pathlib import Path

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment

CRUMBS = (Path(__file__).resolve().parents[1] / "examples/isf-feedback/neon-breadcrumbs.fs").read_bytes()


def compile_source(raw):
    return compile_fragment(raw, shader_inputs(_metadata(raw)), ["pointsBuffer"], pass_count=2)


def test_preserves_all_32_candidates_and_defines_one_point_coordinate():
    source, report = compile_source(CRUMBS)
    assert report["circle_trail_first_hit"]
    assert report["expanded_steps"] <= 256
    assert source.count("distance(pt, circlePosition)") == 1
    assert "isf_circle_trail_index<32" in source
    assert "trailFloor > 1.0 ? 1.0 / (trailFloor-1.0) : 0.0" in source


@pytest.mark.parametrize(("old", "new"), [
    (b"i<32", b"i<33"),
    (b'"MAX":32', b'"MAX":48'),
    (b"if (ptInfo.g > 0.0)", b"if (ptInfo.g >= 0.0)"),
    (b"inCircle += drawCircle", b"inCircle -= drawCircle"),
    (b"float rim = smoothstep(.58,.95,inCircle);", b"float rim = float(j) + smoothstep(.58,.95,inCircle);"),
])
def test_other_loops_do_not_get_the_32_tap_allowance(old, new):
    assert old in CRUMBS
    with pytest.raises(ValueError, match="fixed iterations"):
        compile_source(CRUMBS.replace(old, new, 1))


def test_authored_shader_cannot_use_reserved_private_cursor():
    raw = CRUMBS.replace(b"int j = 0;", b"int isf_circle_trail_index = 0;")
    with pytest.raises(ValueError, match="reserved scan cursor"):
        compile_source(raw)

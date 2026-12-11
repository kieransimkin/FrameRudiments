"""Check exact tile shape matching and portable behavior at near-zero sizes."""
from contextlib import closing
from pathlib import Path

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared_fixture, pin, scene

fixture = shared_fixture
TILE = (Path(__file__).resolve().parents[1] / "examples/isf-bank/tile-current.fs").read_text(encoding="utf-8")


def compile_source(src):
    raw = src.encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


def test_explicit_inverted_edge_and_complete_assignment_reach_glsl():
    source, report = compile_source(TILE)
    assert report["truchet_tiles"]
    assert "smoothstep(.0, -.02, df)" not in source
    assert "check >= 0.0 && check <= 1.0" in source
    assert "isf_truchet_edge * isf_truchet_edge" in source


@pytest.mark.parametrize(("old", "new"), [
    ("check <= .75", "check <= .72"),
    ("subuv.y - 1. + subuv.x", "subuv.y - 1. - subuv.x"),
    ("tSize == 0.0", "tSize < 0.0"),
    ("uv *= fScale", "uv += fScale"),
    ('"MIN":0,"MAX":1', '"MIN":0,"MAX":2'),
])
def test_nearby_unproved_branches_remain_rejected(old, new):
    assert old in TILE
    with pytest.raises(ValueError, match="uninitialized"):
        compile_source(TILE.replace(old, new))


@pytest.mark.isf_gl
def test_subnormal_scale_takes_the_authored_zero_branch(fixture):
    need_context()
    root = fixture[3]
    raw = root / "tile.fs"
    static = TILE.replace('{"NAME":"bands","TYPE":"audioFFT","MAX":64},', "").replace(
        "IMG_NORM_PIXEL(bands,vec2(.05 + .65 * fract(grid.x*.073),.5)).r", ".1",
    )
    raw.write_text(static, encoding="utf-8")

    def frame(size):
        p = scene(fixture, None, changes=lambda opts: opts.update(
            shader=pin(root, raw), controls={"tSize": size},
        ))
        with closing(Compositor(p, layer_cache=False)) as c:
            return c.frame(0)[0].tobytes()

    zero = frame(0.)
    assert frame(1.e-40) == zero
    assert frame(.11) != zero

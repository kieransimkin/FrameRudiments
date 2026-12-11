"""Ordered radial reductions lower only their proved header work."""
from pathlib import Path

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment

AMBER = (Path(__file__).resolve().parents[1] / "examples/isf-transitions/amber-zoom.fs").read_text(
    encoding="utf-8",
)


def compile_source(source=AMBER):
    raw = source.encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


def test_ordered_radial_taps_keep_all_sample_work():
    source, report = compile_source()
    assert "for (float" not in source
    assert source.count("colour += pairedTap") == 41
    offsets = [source.index(f"fraction = ({i}.0 + offset)") for i in range(41)]
    assert offsets == sorted(offsets)
    assert report["unrolled_radial_taps"] == 41
    assert report["expanded_calls"] >= 82
    assert report["expanded_expression_tokens"] > 1600
    assert report["expanded_steps"] <= 256


@pytest.mark.parametrize(("old", "new", "match"), [
    ("<= 40.", "<= 41.", "fixed iterations"),
    ("<= 40.", "< 40.", "fixed iterations"),
    ("+ offset) / 40.", "+ offset) / 39.", "fixed iterations"),
    ("total += weight;", "total += weight; break;", "fixed iterations"),
    ("total += weight;", "stepIndex += weight;", "mutable local"),
    ("strength, blend)", "strength, stepIndex)", "counter must occur once"),
    ("vec2 toward = centre - uv;", "vec2 toward;", "uninitialized"),
    (
        "return mix(IMG_NORM_PIXEL",
        "point *= .5; point += .1; return mix(IMG_NORM_PIXEL",
        "static budget",
    ),
])
def test_only_checked_radial_shape_and_costs_are_admitted(old, new, match):
    assert AMBER.count(old) == 1
    with pytest.raises(ValueError, match=match):
        compile_source(AMBER.replace(old, new))


def test_generated_tokens_are_counted_against_source_budget(monkeypatch):
    import framerudiments.sonic_isf as module

    monkeypatch.setattr(module, "MAX_ISF_SOURCE_TOKENS", 2048)
    with pytest.raises(ValueError, match="radial expansion exceeds its source token limit"):
        compile_source()

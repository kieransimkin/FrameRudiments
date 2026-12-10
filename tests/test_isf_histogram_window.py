"""A named two-pixel reduction may use a proved absolute bin window."""

from pathlib import Path

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment, micro_pass_sizes

RAW = (Path(__file__).resolve().parents[1] / "examples/isf-filters/duotone-ember.fs").read_bytes()


def compile_window(raw):
    meta = _metadata(raw)
    return compile_fragment(
        raw, shader_inputs(meta), ["tones", "held"], pass_count=3,
        micro_passes=micro_pass_sizes(meta["pass_plan"]),
    )


def test_scan_keeps_the_absolute_bin_and_uses_a_fixed_ceiling():
    source, report = compile_window(RAW)
    assert report["bounded_histogram_window"]
    assert "if (isf_histogram_step >= rangeLength) break;" in source
    assert "int i = rangeStart + isf_histogram_step;" in source
    assert report["micro_pass_work"]["0"]["pixels"] == 2
    assert report["expanded_steps"] < 256


@pytest.mark.parametrize(("old", "new"), [
    (b"128 - int(midRange", b"129 - int(midRange"),
    (b'"MIN":0,"MAX":0.5', b'"MIN":-1,"MAX":0.5'),
    (b'"MIN":0,"MAX":0.25', b'"MIN":0,"MAX":0.75'),
    (b"float strongest = -1.;", b"rangeLength += 1; float strongest = -1.;"),
    (b"float center = 0.;", b"++rangeStart; float center = 0.;"),
    (b"float count = IMG_PIXEL", b"i += 1; float count = IMG_PIXEL"),
    (b"float count = IMG_PIXEL", b"rangeStart = 0; float count = IMG_PIXEL"),
    (b'"WIDTH":"2"', b'"WIDTH":"$WIDTH"'),
])
def test_uncertain_window_never_receives_a_widened_scan(old, new):
    assert old in RAW
    with pytest.raises(ValueError, match="fixed decimal|1..16 fixed|mutable local"):
        compile_window(RAW.replace(old, new))

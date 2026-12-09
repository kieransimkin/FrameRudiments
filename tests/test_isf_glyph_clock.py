"""Qualify native packed calendar overlay admission and repeat behaviour."""
from contextlib import closing
from pathlib import Path

import pytest

from framerudiments import Compositor
from framerudiments.isf_glyphs import _YEAR_PREFIX, _year_false_arm
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared_fixture, pin, scene, still

fixture = shared_fixture
BEACON = Path(__file__).resolve().parents[1] / "examples/isf-filters/utc-beacon.fs"


def test_checked_clock_sentinel_is_emitted_and_reported():
    raw = BEACON.read_bytes()
    source, report = compile_fragment(raw, shader_inputs(_metadata(raw)))
    assert report["packed_glyphs"] == 96
    assert report["packed_glyph_clock"]
    assert report["requires_date_start_utc"]
    assert source.count("if (tIndex < 0) return 0;") == 2
    assert "uvec2(thisCell)" not in source


@pytest.mark.parametrize("near_miss", [
    ("cellCoord.x - 1;", "cellCoord.x - 2;"),
    ("uvec2(thisCell)", "uvec2(thisCell + 1)"),
])
def test_unproved_clock_bindings_are_rejected(near_miss):
    raw = BEACON.read_bytes()
    old, new = (item.encode() for item in near_miss)
    assert old in raw
    with pytest.raises(ValueError, match="checked calendar and cell bindings"):
        compile_fragment(raw.replace(old, new), shader_inputs(_metadata(raw)))


def test_year_specialization_rejects_other_writes_on_the_false_path():
    class Prefix:
        def end(self):
            return 0

    tail = "else if (val > 10.0) { iChars.x = 0; } else { iChars.y = 0; } return iChars; }"
    assert _year_false_arm(tail, Prefix())
    assert not _year_false_arm(tail.replace("return iChars;", "iChars.x = 7; return iChars;"), Prefix())
    assert not _year_false_arm(tail.replace("return iChars;", "return ivec4(0);"), Prefix())
    assert _YEAR_PREFIX.search("ivec4 charsFor4Digit(float val, bool decimals){return ivec4(0);}") is None


@pytest.mark.isf_gl
def test_calendar_digit_changes_at_midnight_and_repeats_with_source(fixture):
    need_context()
    width, height = 160, 96
    fixture[0].update(width=width, height=height)
    root = fixture[3]
    shader = root / "utc-beacon.fs"
    shader.write_bytes(BEACON.read_bytes())

    def options(config):
        config.update(shader=pin(root, shader), date_start_utc="2028-02-28T23:59:59.500Z")

    p = scene(fixture, {"file": still(root)}, changes=options, bounds=(0, 0, width, height))
    with closing(Compositor(p, layer_cache=False)) as comp:
        roi = (10, 11, 90, 27)
        before = comp.frame(14)[0].crop(roi).tobytes()
        after = comp.frame(15)[0].crop(roi).tobytes()
        assert before != after
        assert comp.frame(44)[0].crop(roi).tobytes() == before
        assert comp.frame(45)[0].crop(roi).tobytes() == after
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(15)[0].crop(roi).tobytes() == after

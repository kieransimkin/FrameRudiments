"""Exercise original bitmap words, their orientation and decoder admission."""

from contextlib import closing
from pathlib import Path
import re

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared_fixture, pin, scene

fixture = shared_fixture
EXAMPLE = (Path(__file__).resolve().parents[1] / "examples/isf-bank/glyph-telemetry.fs").read_text(encoding="utf-8")


def compile_source(source):
    raw = source.encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


def test_only_host_emits_unsigned_lookup():
    shader, report = compile_source(EXAMPLE)
    assert report["packed_glyphs"] == 96
    assert report["expanded_calls"] > 24
    assert "uint line = (word >> (8u * row)) & 0xffu;" in shader
    assert re.search(r"0x[0-9a-f]{8}", EXAMPLE)[0] + "u" in shader


@pytest.mark.parametrize(("before", "after", "error"), [
    ("[96] = uvec4[96]", "[95] = uvec4[95]", "unsupported token"),
    ("8*localRow", "9*localRow", "checked 8×16 decoder"),
    ("font_data[char_code]", "font_data[char_code+1]", "checked 8×16 decoder"),
    ("vec3 paper =", "float v = float(current_line); vec3 paper =", "temporaries"),
    ("vec3 paper =", "float v = isf_packed_glyph_bit(0., vec2(0.)); vec3 paper =", "reserved packed glyph"),
    ("uvec4(0x", "uvec4(0 + 0x", "exactly 96 four-word entries"),
])
def test_refuses_extra_unsigned_syntax(before, after, error):
    assert before in EXAMPLE
    with pytest.raises(ValueError, match=error):
        compile_source(EXAMPLE.replace(before, after, 1))


@pytest.mark.isf_gl
def test_all_glyph_pixels_match_integer_reference(fixture):
    need_context()
    width, height = 96 * 8, 16
    fixture[0].update(width=width, height=height)
    root = fixture[3]
    glyph = root / "bitmap.fs"
    hex_words = [int(w, 16) for w in re.findall(r"0x[0-9a-f]{8}", EXAMPLE)]
    glyph.write_text(
        EXAMPLE[:EXAMPLE.index("void main()")].replace('{"NAME":"scope","TYPE":"audio","MAX":256}', "")
        + "void main(){float seed = (floor(gl_FragCoord.x/8.0)+.25)/96.0;"
        + EXAMPLE[EXAMPLE.index("uint char_code"):EXAMPLE.index("    float band")]
        + "gl_FragColor = vec4(vec3(current_pixel),1.0);}",
        encoding="utf-8",
    )
    p = scene(fixture, None, changes=lambda options: options.update(shader=pin(root, glyph)),
              bounds=(0, 0, width, height))
    expected = bytearray()
    for y in range(height - 1, -1, -1):
        flipped = 16 - (y + .5) + 1
        word = int(flipped // 4)
        row = int((y + .5 - 1) % 4)
        for x in range(width):
            packed = hex_words[(x // 8) * 4 + word] if word < 4 else 0
            bit = (packed >> (8 * row + 7 - (x % 8))) & 1
            expected.extend([255 * bit] * 3)
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].tobytes() == expected
        assert comp.frame(30)[0].tobytes() == expected

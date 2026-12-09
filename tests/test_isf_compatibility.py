"""Validate source compatibility without compiling arbitrary vertex files."""

from contextlib import closing
from hashlib import sha256

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_compat import desktop_fragment
from framerudiments.isf_vertex import PINS
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, pin, scene

fixture = sprite_fixture
HEADER = '/*{"ISFVSN":"2"}*/\n'
PROBE = (
    HEADER
    + """
#if __VERSION__ <= 120
varying vec2 left_coord;
#else
in vec2 left_coord;
#endif
#define CHANNEL 0.5
void main() { gl_FragColor = vec4(left_coord.x, CHANNEL, 0.0, 1.0); }
"""
)


def test_exact_desktop_conditions_and_tokenwise_numeric_expansion():
    result, summary = desktop_fragment(
        """
#ifdef GL_ES
precision mediump float;
#else
#define AMOUNT 0.25
#endif
#ifndef GL_ES
float a = AMOUNT + AMOUNT_extra + 1e-6;
#endif
#if __VERSION__ <= 120
unsupported_old_path();
#else
float b = AMOUNT;
#endif
""",
        reserved=set(),
    )
    assert "#" not in result and "precision" not in result and "unsupported_old_path" not in result
    assert "0.25" in result and "AMOUNT_extra" in result and "1e-6" in result
    assert summary == {"numeric_aliases": 1, "desktop_guards": 3}


@pytest.mark.parametrize(
    "directive",
    [
        "#include file.fs",
        "#define f(x) (x)",
        "#define A 1 + 2",
        "#define A 1e309",
        "#define A 1\n#define A 2",
        "#define gl_FragCoord 1",
        "#define TIME 1",
        "#if 1\n#endif",
        "#ifdef GL_ES\n#include hidden.fs\n#endif",
        "#ifdef GL_ES\n#else\n#else\n#endif",
        "#ifdef GL_ES",
        "#endif",
        "#version 120",
        "#define A 1 \\",
        "float a; #define A 1",
    ],
)
def test_rejects_other_directives_even_in_inactive_paths(directive):
    with pytest.raises(ValueError):
        desktop_fragment(directive, reserved={"TIME"})


def test_varyings_require_exact_profile_and_scalar_control():
    raw = PROBE.encode()
    with pytest.raises(ValueError, match="matching pinned vertex profile"):
        compile_fragment(raw, [])
    source, evidence = compile_fragment(raw, [], vertex="clamped-neighbours-v1")
    assert evidence["vertex_profile"] == "clamped-neighbours-v1" and evidence["numeric_aliases"] == 1
    assert evidence["varyings"] == ["left_coord"]
    assert source.count("#") == 1 and "in vec2 left_coord;" in source
    with pytest.raises(ValueError, match="needs the declared float input spread"):
        compile_fragment(raw, [{"type": "color", "name": "spread"}], vertex="clamped-spread-v1")
    with pytest.raises(ValueError, match="matching pinned vertex profile"):
        compile_fragment(raw.replace(b"left_coord", b"unknown_coord"), [], vertex="clamped-neighbours-v1")


def supplied_pair(root, monkeypatch):
    frag = root / "probe.fs"
    frag.write_text(PROBE, encoding="utf-8")
    vertex = root / "probe.vs"
    # Deliberately not compilable: only the host's built-in program may be compiled.
    raw = b"recognised test-only companion, not executable GLSL"
    vertex.write_bytes(raw)
    monkeypatch.setitem(PINS, sha256(raw).hexdigest(), "clamped-neighbours-v1")
    return frag, vertex


def test_catalogue_reports_pin_and_refuses_unknown_present_companion(tmp_path, monkeypatch):
    _, vertex = supplied_pair(tmp_path, monkeypatch)
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "static-subset-match"
    assert row["vertex_companion"]["file"] == "probe.vs"
    assert row["vertex_companion"]["sha256"] == sha256(vertex.read_bytes()).hexdigest()
    vertex.write_bytes(b"changed")
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "not-supported" and "not a recognised" in row["reason"]


@pytest.mark.isf_gl
def test_native_vertex_adapter_never_compiles_companion_bytes(fixture, monkeypatch):
    need_context()
    root = fixture[3]
    frag, vertex = supplied_pair(root, monkeypatch)
    p = scene(
        fixture, None, changes=lambda opts: opts.update(shader=pin(root, frag), vertex=pin(root, vertex))
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        image = c.frame(0)[0]
        assert image.getpixel((10, 30)) == pytest.approx((2, 128, 0), abs=1)
        # The clamped left coordinate interpolates from 0 to 63/64 across a width of 64.
        assert image.getpixel((73, 30)) == pytest.approx((249, 128, 0), abs=1)
        assert c.layers[0].isf.evidence["vertex_companion"]["profile"] == "clamped-neighbours-v1"

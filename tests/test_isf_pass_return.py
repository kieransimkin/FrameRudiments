"""Keep screen-entry pass returns narrow and verify float history replay."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context, pixel, project

ROOT = Path(__file__).resolve().parents[1]
BEACON = (ROOT / "examples/isf-feedback/spectral-beacon.fs").read_bytes()
ARM = "if (PASSINDEX == 0) { gl_FragColor = vec4(1.); return; }"
TAIL = "gl_FragColor = vec4(0.);"


@pytest.mark.parametrize("body", [
    f"if (true) {{ {ARM} }} {TAIL}",
    f"if (true) {ARM} {TAIL}",
    ARM.replace("gl_FragColor =", "gl_FragColor.r =") + TAIL,
    ARM + " else { " + TAIL + " }",
    ARM + "return; " + TAIL,
    ARM.replace("PASSINDEX == 0", "TIME == 0.0") + TAIL,
])
def test_unproved_main_returns_still_fail(body):
    raw = ("/*{\"ISFVSN\":\"2\"}*/\nvoid main(){" + body + "}").encode()
    with pytest.raises(ValueError, match="early return"):
        compile_fragment(raw, [], ["slot"], pass_count=2)


def test_malformed_size_header_needs_exact_pin_and_has_no_default(monkeypatch):
    import framerudiments.isf_metadata as module

    raw = BEACON.replace(
        b'{"NAME":"advance","TYPE":"float","DEFAULT":0.026,"MIN":0,"MAX":0.05}',
        b'{"NAME":"size","TYPE":"float","DEFAULT":0.001,"MIN":1,"MAX":0.05}',
    )
    assert raw != BEACON
    with pytest.raises(ValueError, match="MIN exceeds MAX"):
        _metadata(raw)
    monkeypatch.setattr(module, "RADIAL_SPECTROGRAM_SHA256", sha256(raw).hexdigest())
    metadata = _metadata(raw)
    size = next(c for c in shader_inputs(metadata) if c["name"] == "size")
    assert size["minimum"] == 0.0 and size["maximum"] == 0.05 and "default" not in size
    assert metadata["legacy_radial_size"]["authored"]["default"] == 0.001
    assert metadata["legacy_radial_size"]["requires_explicit_value"]


@pytest.mark.isf_gl
def test_pass_return_does_not_overwrite_the_accumulator(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [{"TARGET": "tick", "FLOAT": True, "PERSISTENT": True, "WIDTH": "1", "HEIGHT": "1"}, {}],
        """
        float v = IMG_PIXEL(tick,vec2(0.0)).r;
        if (PASSINDEX == 0) { gl_FragColor = vec4(v + .125, 0., 0., 1.); return; }
        gl_FragColor = vec4(v, .5, 0., 1.);
        """,
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert [pixel(comp, i) for i in (0, 1, 2, 3)] == [
            (32, 128, 0), (64, 128, 0), (96, 128, 0), (128, 128, 0),
        ]
        assert pixel(comp, 2) == pixel(comp, 62) == (96, 128, 0)
        assert comp.layers[0].isf.evidence["guard"]["early_pass_return"]
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert pixel(comp, 3) == (128, 128, 0)

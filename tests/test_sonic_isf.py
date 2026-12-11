"""Pinned ISF admission and native pixel proof for audio textures."""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path

import numpy as np
import pytest

from framerudiments import Compositor, Project
from framerudiments.isf_metadata import inspect_isf

if not os.environ.get("FRAMERUDIMENTS_REQUIRE_ISF_GL"):
    pytest.importorskip("soundfile")
from framerudiments.sonic_isf import audio_texture, compile_fragment  # noqa: E402
import test_sonic_scope as scope  # noqa: E402


def fixture(tmp_path, *, trusted=True, body=None, extras=None):
    pcm = scope.periodic(np.pi / 2)
    project = scope.make_project(tmp_path, pcm, repeats=2)
    path = tmp_path / "local.fs"
    if body is None:
        path.write_bytes((Path(__file__).parents[1] / "examples/isf-audio-prism.fs").read_bytes())
    else:
        path.write_text(
            '/*{"ISFVSN":"2.0","INPUTS":[{"NAME":"wave","TYPE":"audio"}]}*/\n' + body, encoding="utf-8"
        )
    layer = dict(
        type="sonic-visualiser",
        id="prism",
        mode="isf-audio",
        bounds=[16, 10, 216, 170],
        isf_audio=dict(
            shader=dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest()),
            trusted_shader=trusted,
            **(extras or {}),
        ),
    )
    return Project(dict(project.data, layers=[layer]), tmp_path), path


def test_metadata_declares_audio_and_fft_limits(tmp_path):
    _, shader = fixture(tmp_path)
    receipt = inspect_isf(shader)
    assert receipt["scope"] == "metadata_only"
    assert [(c["type"], c.get("maximum_samples")) for c in receipt["inputs"]] == [
        ("audio", 512),
        ("audioFFT", 256),
        ("float", None),
    ]
    fragment, report = compile_fragment(shader.read_bytes(), receipt["inputs"])
    assert "uniform sampler2D wave;" in fragment and "uniform sampler2D spectrum;" in fragment
    assert report["tokens"] > 100


def test_fft_peak_waveform_channels_and_causal_padding():
    t = np.arange(4096)
    a = np.column_stack((0.7 * np.sin(t * 2 * np.pi / 32), 0.4 * np.sin(t * 2 * np.pi / 16)))
    f = audio_texture(a, len(a), "audioFFT", 1024)
    assert list(np.argmax(f, axis=1)) == [64, 128]
    np.testing.assert_allclose(f.max(axis=1), [0.7, 0.4], atol=0.001)
    np.testing.assert_allclose(audio_texture(a, 6, "audio", 10)[:, :4], 0.5)
    np.testing.assert_allclose(audio_texture(a, 6, "audio", 10)[:, 4:], 0.5 + a[:6].T * 0.5)


@pytest.mark.parametrize(
    ("opt", "match"),
    [
        ({"trusted": False}, "trusted_shader"),
        ({"extras": {"controls": {"response": 2}}}, "outside"),
        ({"body": "void main(){for(int i=0; i<17; i++){ } gl_FragColor=vec4(1.0);}"}, "fixed iterations"),
        ({"body": "void main(){gl_FragColor=texture(wave, vec2(0.3));}"}, "unsupported function"),
        ({"body": "void main(){float value = 0.0;}"}, "explicit gl_FragColor"),
    ],
)
def test_rejects_unsupported_source_and_controls_without_gl(tmp_path, opt, match):
    p, _ = fixture(tmp_path, **opt)
    with pytest.raises(ValueError, match=match):
        Compositor(p)


@pytest.mark.isf_gl
def test_two_native_isf_layers_render_and_repeat(tmp_path):
    if not os.environ.get("FRAMERUDIMENTS_REQUIRE_ISF_GL"):
        pytest.importorskip("moderngl")
        from framerudiments.effect_graph_gpu import GLMatteBackend
        import moderngl

        try:
            ctx = GLMatteBackend._make_context(moderngl, None)
            ctx.release()
        except RuntimeError as exc:
            pytest.skip(f"No standalone GL: {exc}")
    p, shader = fixture(tmp_path)
    layer = p.data["layers"][0]
    layers = [
        dict(layer, bounds=[8, 24, 112, 144]),
        dict(
            layer,
            id="control",
            bounds=[128, 24, 232, 144],
            isf_audio=dict(layer["isf_audio"], controls=dict(response=0)),
        ),
    ]
    p = Project(dict(p.data, layers=layers), tmp_path)
    with closing(Compositor(p, layer_cache=False)) as c:
        baseline = c.frame(0)[0]
        assert baseline.crop((8, 24, 112, 144)).tobytes() == baseline.crop((128, 24, 232, 144)).tobytes()
        shown = c.frame(30)[0]
        score = c.frame_reports()["prism"]["isf_audio"]
        assert score["source_sample"] == 6000 and score["consumed_samples"] == 4000
        assert shown.crop((8, 24, 112, 144)).tobytes() != shown.crop((128, 24, 232, 144)).tobytes()
        c.frame(2)
        assert c.frame(90)[0].tobytes() == shown.tobytes()
        assert c.frame(30)[0].tobytes() == shown.tobytes()
    assert c.layers[0].isf.ctx is None and c.layers[1].isf.ctx is None
    assert json.loads(shader.read_text().split("*/")[0][2:])["ISFVSN"] == "2.0"

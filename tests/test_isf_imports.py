"""Check that ISF imports remain inert hints until an explicit pinned binding."""

from contextlib import closing
import json

from PIL import Image
import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _metadata, inspect_isf
from framerudiments.sonic_isf import compile_fragment, plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared


def imported_shader(hint="unopened/texture.png", body=None, *, name="ink"):
    template = {"ISFVSN": "2", "IMPORTED": {name: {"PATH": hint}}}
    body = (
        body
        or "vec4 out_color=IMG_THIS_NORM_PIXEL(ink); gl_FragColor.rgb=out_color.rgb; gl_FragColor.a=out_color.a;"
    )
    return ("/*" + json.dumps(template) + "*/ void main(){" + body + "}").encode()


def test_metadata_and_catalogue_never_require_hint_file_to_exist(tmp_path):
    shader = tmp_path / "shader.fs"
    shader.write_bytes(imported_shader())
    assert inspect_isf(shader)["imports"] == [{"name": "ink", "path_hint": "unopened/texture.png"}]
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "static-subset-match" and row["imported_texture_hints"][0]["name"] == "ink"
    assert row["kind"] == "generator" and not row["named_image_inputs"]


@pytest.mark.parametrize(
    "hint",
    [
        "/tmp/texture.png",
        "../texture.png",
        "nested/../texture.png",
        "C:/texture.png",
        "https://example.com/img.png",
        "nested\\texture.png",
        "nested//texture.png",
    ],
)
def test_unsafe_hint_syntax_is_rejected_without_resolving_path(hint):
    with pytest.raises(ValueError, match="portable relative PATH hint"):
        _metadata(imported_shader(hint))


def test_import_namespace_and_sampler_budget():
    with pytest.raises(ValueError, match="unique non-reserved"):
        _metadata(imported_shader(name="inputImage"))
    raw = imported_shader().replace(
        b'"ISFVSN": "2"', b'"ISFVSN": "2", "INPUTS": [{"NAME":"ink","TYPE":"image"}]'
    )
    with pytest.raises(ValueError, match="unique non-reserved"):
        _metadata(raw)
    raw = imported_shader().replace(b'"ISFVSN": "2"', b'"ISFVSN": "2", "PASSES": [{"TARGET":"ink"}]')
    with pytest.raises(ValueError, match="non-reserved target"):
        _metadata(raw)
    with pytest.raises(ValueError, match="16 sampler"):
        plans(
            {
                "pass_plan": [
                    dict(target=f"t{i}", width=1, height=1, persistent=False, float=False) for i in range(12)
                ],
                "inputs": [dict(type="audio")] * 4,
                "imports": [{"name": "ink"}],
            },
            (16, 16),
        )


@pytest.mark.parametrize(
    "body",
    [
        "gl_FragColor.rgb = vec3(1.0);",
        "if(TIME>0.0) gl_FragColor.rgb=vec3(1); gl_FragColor.a=1.0;",
        "gl_FragColor.rg=vec2(1.0); gl_FragColor.b=1.0;",
    ],
)
def test_partial_fragment_output_needs_all_channels(body):
    with pytest.raises(ValueError, match="all four channels"):
        compile_fragment(imported_shader(body=body), [{"name": "ink", "type": "image"}])


@pytest.mark.parametrize(
    ("case", "match"),
    [
        ("missing", "missing explicit imported texture pins"),
        ("unknown", "Unknown ISF imports"),
        ("wrong hash", "hash mismatch"),
    ],
)
def test_project_bindings_are_explicit_and_pinned(fixture, case, match):
    root = fixture[3]
    approved = root / "approved.png"
    Image.new("RGB", (64, 48), "red").save(approved)
    raw = root / "custom.fs"
    raw.write_bytes(imported_shader())

    def change(opts):
        opts["shader"] = pin(root, raw)
        if case == "unknown":
            opts["imports"] = {"other": pin(root, approved)}
        if case == "wrong hash":
            opts["imports"] = {"ink": dict(pin(root, approved), sha256="0" * 64)}

    with pytest.raises(ValueError, match=match):
        Compositor(scene(fixture, None, changes=change))


@pytest.mark.isf_gl
def test_gl_uses_only_the_pinned_texture_not_the_path_in_metadata(fixture):
    need_context()
    root = fixture[3]
    approved = root / "approved.png"
    Image.new("RGB", (64, 48), (27, 91, 200)).save(approved)
    Image.new("RGB", (64, 48), "red").save(root / "texture.png")
    raw = root / "custom.fs"
    raw.write_bytes(imported_shader("texture.png"))
    p = scene(
        fixture,
        None,
        changes=lambda opts: opts.update(shader=pin(root, raw), imports={"ink": pin(root, approved)}),
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        pixels = c.frame(0)[0]
        assert pixels.getpixel((19, 18)) == (27, 91, 200)
        assert c.frame_reports()["visible"]["isf_audio"]["image_frames"] == {"ink": 0}
        report = c.layers[0].isf.evidence["imported_textures"][0]
        assert report["path_hint"] == "texture.png" and report["sha256"] == pin(root, approved)["sha256"]


@pytest.mark.isf_gl
def test_legacy_rectangle_uses_the_explicit_import_pin(fixture):
    need_context()
    root = fixture[3]
    approved = root / "pinned.png"
    Image.new("RGB", (23, 37)).save(approved)
    raw = root / "rect.fs"
    raw.write_bytes(imported_shader(body="gl_FragColor = vec4(_ink_imgRect.zw / 255., 0., 1.);"))

    def change(opts):
        opts.update(shader=pin(root, raw), imports={"ink": pin(root, approved)})

    with closing(Compositor(scene(fixture, None, changes=change), layer_cache=False)) as c:
        assert c.frame(0)[0].getpixel((16, 16)) == (23, 37, 0)

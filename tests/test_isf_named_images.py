"""Verify pinned extra images, exact texture slots, and independent source clocks."""

from contextlib import closing
from PIL import Image
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _metadata, check_input_count
from framerudiments.sonic_isf import _working_texture_bytes, compile_fragment, plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, footage, pin, scene, still
from test_isf_transitions import project as transition_scene

fixture = shared


def shader(inputs, body="gl_FragColor=vec4(1);"):
    meta = {"ISFVSN": "2", "INPUTS": [{"NAME": nm, "TYPE": ty} for nm, ty in inputs]}
    return ("/*" + json.dumps(meta) + "*/ void main(){" + body + "}").encode()


def test_kind_uses_standard_names_and_permits_explicit_extra_inputs():
    pair = [("startImage", "image"), ("endImage", "image"), ("progress", "float")]
    assert _metadata(shader(pair + [("mask", "image")]))["kind"] == "transition"
    assert _metadata(shader([("inputImage", "image"), ("mask", "image")]))["kind"] == "filter"
    assert _metadata(shader([("lookupImage", "image")]))["kind"] == "generator"
    with pytest.raises(ValueError, match="complete startImage/endImage"):
        _metadata(shader(pair + [("inputImage", "image")]))
    with pytest.raises(ValueError, match="four image"):
        check_input_count(_metadata(shader([(f"im{i}", "image") for i in range(5)]))["inputs"])


def test_catalogue_reports_additional_pins_and_estimates_all_texture_bytes(tmp_path):
    (tmp_path / "test.fs").write_bytes(shader([("lookupImage", "image")]))
    row = inspect_bank(tmp_path)["files"][0]
    assert row["named_image_inputs"] == ["lookupImage"] and not row["needs_input_image"]
    meta = {
        "pass_plan": [{"target": "store", "width": 1160, "height": 1160, "float": True, "persistent": True}]
    }
    layout = plans(meta, (1920, 1080))
    one = _working_texture_bytes(layout, (1920, 1080), 2_097_152 * 4)
    several = _working_texture_bytes(layout, (1920, 1080), 3 * 2_097_152 * 4)
    assert one < 64 * 1024**2 < several


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("missing", "missing pinned image inputs"),
        ("unknown", "Unknown ISF images"),
        ("primary", "Unknown ISF images"),
        ("badpin", "hash mismatch"),
    ],
)
def test_bad_extra_bindings_fail_before_gl(fixture, case, message):
    root = fixture[3]
    ref = still(root)
    extra = {"maskImage": {"file": ref}}
    if case == "missing":
        extra = {}
    elif case == "unknown":
        extra["mask"] = {"file": ref}
    elif case == "primary":
        extra["inputImage"] = {"file": ref}
    else:
        extra["maskImage"] = {"file": dict(ref, sha256="0" * 64)}
    p = scene(fixture, {"file": ref}, key="mask-afterglow", changes=lambda opts: opts.update(images=extra))
    with pytest.raises(ValueError, match=message):
        Compositor(p)


@pytest.mark.isf_gl
def test_multisource_feedback_seeks_and_repeats_with_independent_source_clocks(fixture):
    need_context()
    root = fixture[3]
    seq = footage(root)

    def change(opts):
        opts["images"] = {"maskImage": {"footage": {"manifest": seq, "offset_seconds": 0.5, "edge": "loop"}}}

    p = scene(fixture, {"footage": {"manifest": seq, "edge": "error"}}, key="mask-afterglow", changes=change)
    with closing(Compositor(p, layer_cache=False)) as c:
        start = c.frame(0)[0].tobytes()
        output = c.frame(15)[0].tobytes()
        r = c.frame_reports()["visible"]["isf_audio"]
        assert r["image_frames"] == {"inputImage": 3, "maskImage": 0}
        assert c.frame(30)[0].tobytes() == start and c.frame(45)[0].tobytes() == output
        assert start != output
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(15)[0].tobytes() == output


@pytest.mark.isf_gl
def test_transition_accepts_a_third_pinned_image(fixture):
    need_context()

    def change(root, opts):
        path = root / "matte.fs"
        path.write_bytes(
            shader(
                [("startImage", "image"), ("endImage", "image"), ("progress", "float"), ("matte", "image")],
                "float m=IMG_THIS_NORM_PIXEL(matte).r;"
                "gl_FragColor=mix(IMG_THIS_NORM_PIXEL(startImage),IMG_THIS_NORM_PIXEL(endImage),progress*m);",
            )
        )
        opts["shader"] = pin(root, path)
        opts["images"] = {"matte": opts["transition"]["start_image"]}

    p = transition_scene(fixture, change=change)
    with closing(Compositor(p, layer_cache=False)) as c:
        im = c.frame(15)[0]
        assert im.getpixel((19, 18)) == pytest.approx((255, 128, 0), abs=1)
        assert im.getpixel((19, 46)) == (0, 0, 255)
        assert c.frame_reports()["cut"]["isf_audio"]["transition_image_frames"] == {
            "startImage": 0,
            "endImage": 0,
            "matte": 0,
        }


@pytest.mark.parametrize(
    ("inputs", "targets", "body", "message"),
    [
        ([], (), "gl_FragColor = _missing_imgRect;", "requires a declared image"),
        ([("wave", "audio")], (), "gl_FragColor = _wave_imgRect;", "requires a declared image"),
        ([], ("history",), "gl_FragColor = _history_imgRect;", "requires a declared image"),
        ([("_mask_imgRect", "color")], (), "gl_FragColor = _mask_imgRect;", "reserved name"),
        ([("mask", "image")], ("_mask_imgRect",), "gl_FragColor = _mask_imgRect;", "reserved name"),
        ([("mask", "image")], (), "_mask_imgRect.z = 1.; gl_FragColor = vec4(1.);", "mutable local"),
        ([("mask", "image")], (), "vec4 _mask_imgRect = vec4(1.); gl_FragColor = _mask_imgRect;", "reserved"),
    ],
)
def test_image_rectangle_is_read_only_and_cannot_create_resources(inputs, targets, body, message):
    raw = shader(inputs, body)
    with pytest.raises(ValueError, match=message):
        compile_fragment(raw, _metadata(raw)["inputs"], targets)


def test_rectangle_detection_ignores_comments_and_inactive_paths(tmp_path):
    raw = shader(
        [("mask", "image")],
        """
        // gl_FragColor = _notBound_imgRect;
        #ifdef GL_ES
        gl_FragColor = _different_imgRect;
        #else
        gl_FragColor = _mask_imgRect * 0.01;
        #endif
        """,
    )
    (tmp_path / "rect.fs").write_bytes(raw)
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "static-subset-match"
    assert row["legacy_image_rects"] == {"_mask_imgRect": "mask"}


@pytest.mark.isf_gl
def test_rectangle_uses_native_image_sizes_without_active_samplers(fixture):
    need_context()
    root = fixture[3]
    plate = still(root)
    mask = root / "narrow.png"
    Image.new("RGB", (17, 29)).save(mask)
    path = root / "size-only.fs"
    path.write_bytes(shader(
        [("inputImage", "image"), ("mask", "image")],
        "vec4 source = _inputImage_imgRect; vec4 rect = _mask_imgRect;"
        "gl_FragColor = vec4((rect.x + rect.y + source.z) / 255., rect.zw / 255., 1.);",
    ))

    def change(opts):
        opts.update(shader=pin(root, path), images={"mask": {"file": pin(root, mask)}})

    p = scene(fixture, {"file": plate}, changes=change, bounds=(10, 10, 81, 50))
    with closing(Compositor(p, layer_cache=False)) as c:
        im = c.frame(0)[0]
        assert im.getpixel((16, 16)) == (64, 17, 29)
        assert c.layers[0].isf.image_textures == {}

"""Verify pinned extra images, exact texture slots, and independent source clocks."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _metadata, check_input_count
from framerudiments.sonic_isf import plans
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


def test_catalogue_reports_additional_pins_and_plans_reserve_all_texture_bytes(tmp_path):
    (tmp_path / "test.fs").write_bytes(shader([("lookupImage", "image")]))
    row = inspect_bank(tmp_path)["files"][0]
    assert row["named_image_inputs"] == ["lookupImage"] and not row["needs_input_image"]
    meta = {
        "pass_plan": [{"target": "store", "width": 1160, "height": 1160, "float": True, "persistent": True}]
    }
    assert plans(meta, (1920, 1080), image_bytes=2_097_152 * 4)
    with pytest.raises(ValueError, match="64 MiB"):
        plans(meta, (1920, 1080), image_bytes=3 * 2_097_152 * 4)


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

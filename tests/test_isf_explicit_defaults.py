"""Catalogue anomalies never set runtime values or change input ranges."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _metadata, inspect_isf
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene, still

fixture = shared
BAD = dict(NAME="amount", TYPE="float", MIN=.1, MAX=.9, DEFAULT=0)


def source(control=BAD, *others):
    header = json.dumps(dict(ISFVSN="2", INPUTS=[control, *others]))
    return f"/*{header}*/ void main() {{ gl_FragColor = vec4(vec3(amount),1.); }}".encode()


def test_strict_metadata_and_catalogue_report(tmp_path):
    path = tmp_path / "legacy.fs"
    path.write_bytes(source())
    with pytest.raises(ValueError, match="DEFAULT is outside"):
        inspect_isf(path)
    row = inspect_bank(tmp_path)["files"][0]
    assert row["status"] == "static-subset-match"
    assert row["requires_controls"] == ["amount"]
    assert row["invalid_defaults"] == {"amount": {"authored": 0.0, "minimum": .1, "maximum": .9}}


@pytest.mark.parametrize("control,pattern", [
    (dict(BAD, DEFAULT="0"), "DEFAULT"),
    (dict(BAD, DEFAULT=float("inf")), "Infinity"),
    (dict(BAD, MIN=.95), "MIN exceeds MAX"),
    (dict(BAD, IDENTITY=0), "IDENTITY is outside"),
    (dict(BAD, TYPE="long", MIN=1, MAX=9), "DEFAULT is outside"),
    (dict(BAD, NAME="progress"), "DEFAULT is outside"),
    ({k: v for k, v in BAD.items() if k != "MAX"}, "DEFAULT is outside"),
    (dict(BAD, LABELS=["A"], VALUES=[1]), r"Unknown ISF.*fields"),
])
def test_only_finite_two_sided_manual_float_defaults_can_be_replaced(control, pattern):
    with pytest.raises(ValueError, match=pattern):
        _metadata(source(control), report_invalid_defaults=True)


@pytest.mark.parametrize("controls,msg", [
    ({}, "provide an explicit value in controls"),
    ({"amount": 0}, "outside the declared range"),
    ({"amount": 1}, "outside the declared range"),
    ({"amount": "0.5"}, "amount"),
    ({"amount": None}, "amount"),
])
def test_runtime_never_falls_back_to_the_bad_default(fixture, controls, msg):
    root = fixture[3]
    shader = root / "legacy.fs"
    shader.write_bytes(source())
    p = scene(fixture, None, changes=lambda o: o.update(shader=pin(root,shader), controls=controls))
    with pytest.raises(ValueError, match=msg):
        Compositor(p)


@pytest.mark.isf_gl
@pytest.mark.parametrize("amount,expected", [(.1,26), (.5,128), (.9,230)])
def test_gpu_applies_explicit_controls_without_replacing_the_source(fixture, amount, expected):
    need_context()
    path = fixture[3] / "legacy.fs"
    path.write_bytes(source())
    p = scene(fixture, None, changes=lambda o: o.update(shader=pin(fixture[3],path), controls={"amount": amount}))
    with closing(Compositor(p,layer_cache=False)) as comp:
        actual = comp.frame(0)[0].getpixel((19,18))
        assert all(abs(x - expected) <= 1 for x in actual)
        evidence = comp.layers[0].isf.evidence
        assert evidence["overridden_invalid_defaults"] == {"amount": 0}
        assert evidence["controls"]["amount"] == amount
        assert evidence["shader"]["sha256"] == pin(fixture[3],path)["sha256"]


@pytest.mark.isf_gl
def test_tidal_lens_animates_only_after_explicit_binding(fixture):
    need_context()
    p = scene(fixture, {"file": still(fixture[3])}, key="tidal-lens",
              changes=lambda o: o.update(controls={"bend": .44}))
    with closing(Compositor(p,layer_cache=False)) as comp:
        frame = comp.frame(0)[0].tobytes()
        assert comp.frame(11)[0].tobytes() != frame
        assert comp.frame(0)[0].tobytes() == frame

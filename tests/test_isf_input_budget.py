"""A typed value occupies a uniform, not an image/audio/pass sampler slot."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import check_input_count
from framerudiments.sonic_isf import plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared


def colour_shader(count):
    inputs = [{"NAME": f"knob{i}", "TYPE": "color", "DEFAULT": [.25,.5,.75,1.]} for i in range(count)]
    statements = "".join(f"result += knob{i};\n" for i in range(count))
    raw = "/*" + json.dumps({"ISFVSN": "2", "INPUTS": inputs}) + "*/\n"
    return (raw+f"void main() {{vec4 result=vec4(0.); {statements} gl_FragColor = result / {count}.0;}}").encode()


def test_catalogue_admits_64_values_and_keeps_original_metadata_cap(tmp_path):
    path = tmp_path / "controls.fs"
    path.write_bytes(colour_shader(64))
    excessive = tmp_path / "too-many.fs"
    excessive.write_bytes(colour_shader(65))
    rows = {r["file"]: r for r in inspect_bank(tmp_path)["files"]}
    assert rows["controls.fs"]["status"] == "static-subset-match"
    assert rows["controls.fs"]["input_counts"] == dict(
        declared_inputs=64, value_inputs=64, image_inputs=0, audio_inputs=0,
        imported_images=0, input_samplers=0, sampler_slots=0,
    )
    assert rows["too-many.fs"]["status"] == "not-supported"
    assert "64" in rows["too-many.fs"]["reason"]


@pytest.mark.parametrize("kind,reason", [("image","four image"), ("audioFFT","four audio")])
def test_existing_per_family_input_limits_are_unchanged(kind, reason):
    with pytest.raises(ValueError, match=reason):
        check_input_count([{"type": kind}] * 5)


def test_images_audio_imports_and_passes_still_share_sixteen_slots():
    inputs = ([{"type": "image"}] * 4 + [{"type": "audio"}] * 4
              + [{"type": "event"}] * 3 + [{"type": "color"}] * 48)
    imports = [{"name": f"import{i}"} for i in range(4)]
    assert check_input_count(inputs, imports)["input_samplers"] == 12
    targets = [dict(target=f"pass{i}", width=1,height=1,persistent=False,float=False) for i in range(5)]
    meta = dict(inputs=inputs, imports=imports, pass_plan=targets[:4] + [{}])
    assert len(plans(meta,(16,16))) == 5
    with pytest.raises(ValueError, match="16 sampler"):
        plans(dict(meta,pass_plan=targets+[{}]),(16,16))


@pytest.mark.isf_gl
def test_native_driver_keeps_all_64_colour_uniforms_active(fixture):
    need_context()
    path = fixture[3] / "controls.fs"
    path.write_bytes(colour_shader(64))
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(fixture[3],path), controls={"knob63":[1.,1.,0.,1.]}))
    with closing(Compositor(p,layer_cache=False)) as comp:
        rgb = comp.frame(0)[0].getpixel((16,16))
        isf = comp.layers[0].isf
        assert all(f"knob{i}" in isf.program for i in range(64))
        assert isf.evidence["input_counts"]["sampler_slots"] == 0
        assert all(abs(a-b)<=1 for a,b in zip(rgb,(67,129,188),strict=True))

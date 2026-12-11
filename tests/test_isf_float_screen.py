"""An unnamed final draw may retain float samples before ordinary composition."""

from contextlib import closing
import json
import struct

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import _working_texture_bytes, plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared


def source(passes, body="gl_FragColor = vec4(1.65,-.25,.5,1.);"):
    header = json.dumps({"ISFVSN": "2", "PASSES": passes})
    return f"/*{header}*/ void main(){{{body}}}".encode()


def test_final_float_plan_uses_one_extra_texture_not_a_named_sampler(tmp_path):
    raw = source([{"FLOAT": True, "DESCRIPTION": "float conversion"}])
    path = tmp_path / "screen.fs"
    path.write_bytes(raw)
    row = inspect_bank(tmp_path,size=(1920,1080))["files"][0]
    assert row["status"] == "static-subset-match"
    assert row["input_counts"]["sampler_slots"] == 0
    assert row["pass_layout"] == [
        dict(target=None,size=(1920,1080),dtype="f4",persistent=False,description="float conversion"),
    ]
    assert row["working_texture_bytes"] == 1920*1080*(4+16)
    ordinary = plans(_metadata(source([{"FLOAT": False}])),(1920,1080))
    assert _working_texture_bytes(ordinary,(1920,1080),0) == 1920*1080*4


@pytest.mark.parametrize("passes,match", [
    ([{"FLOAT": "true"}],"FLOAT pass option must be boolean"),
    ([{"FLOAT": 1}],"FLOAT pass option must be boolean"),
    ([{"FLOAT": True}, {}],"unique non-reserved target"),
    ([{"FLOAT": True, "PERSISTENT": True}],"unique non-reserved target"),
    ([{"FLOAT": True, "WIDTH": 2}],"unique non-reserved target"),
])
def test_only_final_unnamed_pass_accepts_standalone_float(passes,match):
    with pytest.raises(ValueError,match=match):
        _metadata(source(passes))


@pytest.mark.isf_gl
def test_float_values_survive_until_the_converted_output(fixture):
    need_context()
    root = fixture[3]
    path = root/"hdr.fs"
    path.write_bytes(source([{"FLOAT": True}]))
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(root,path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        frame = comp.frame(0)[0]
        red,green,blue = frame.getpixel((16,16))
        assert (red,green) == (255,0) and abs(blue-128) <= 1
        isf = comp.layers[0].isf
        assert not isf.targets and isf.evidence["input_counts"]["sampler_slots"] == 0
        assert isf.float_output[0].dtype == "f4"
        with isf.ctx:
            raw = isf.float_output[0].read()
        assert struct.unpack_from("=4f",raw) == pytest.approx((1.65,-.25,.5,1.))


@pytest.mark.isf_gl
def test_float_finish_does_not_enter_feedback_history(fixture):
    need_context()
    root = fixture[3]
    path = root/"float-feedback.fs"
    passes = [{"TARGET":"trail","PERSISTENT":True}, {"FLOAT":True}]
    path.write_bytes(source(passes,"""
        if (PASSINDEX==0) { gl_FragColor=vec4(IMG_THIS_NORM_PIXEL(trail).r + .04,0.,0.,1.); }
        else { gl_FragColor=vec4(IMG_THIS_NORM_PIXEL(trail).r * 1.5,0.,0.,1.); }
    """))
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(root,path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        frame = comp.frame(12)[0].tobytes()
        assert comp.frame(0)[0].tobytes() != frame
        assert comp.frame(12)[0].tobytes() == frame
        isf = comp.layers[0].isf
        assert isf.persistent == ["trail"]
        assert isf.evidence["input_counts"]["sampler_slots"] == 1

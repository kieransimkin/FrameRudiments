"""A discarded sample preserves source, checking, binding and work accounting."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene, still

fixture = shared
SAMPLE = "IMG_NORM_PIXEL(inputImage, isf_FragNormCoord + vec2(.01,0.)).r;"


def source(body):
    data = {"ISFVSN":"2","INPUTS":[{"NAME":"inputImage","TYPE":"image"}]}
    return ("/*"+json.dumps(data)+"*/void main(){"+body+"}").encode()


def compile_body(body):
    raw = source(body)
    return compile_fragment(raw, shader_inputs(_metadata(raw)))


@pytest.mark.parametrize("sample", [
    SAMPLE, "IMG_THIS_NORM_PIXEL(inputImage);", "IMG_THIS_PIXEL(inputImage).rb;",
    "IMG_PIXEL(inputImage,gl_FragCoord.xy);",
])
def test_samples_are_preserved_and_charged(sample):
    emitted,guard = compile_body(sample+"gl_FragColor=vec4(1.);")
    assert sample in emitted
    assert guard["discarded_image_reads"] == 1
    _, plain = compile_body("gl_FragColor=vec4(1.);")
    assert guard["whole_source_calls"] > plain["whole_source_calls"]


@pytest.mark.parametrize("sample,problem", [
    (SAMPLE.replace("inputImage","TIME"),"declared image or pass"),
    (SAMPLE.replace("inputImage","notDeclared"),"declared image or pass"),
    (SAMPLE.replace(".r;",".r += 1.;"),"standalone lookup"),
    (SAMPLE.replace(".r;",".xg;"),"one naming family"),
    (SAMPLE.replace("isf_FragNormCoord + vec2(.01,0.)","undefined"),"unknown or inaccessible"),
    (SAMPLE.replace("vec2(.01,0.)","vec2(texture(inputImage,vec2(.4)))"),"unsupported function"),
    ("IMG_THIS_PIXEL(inputImage,vec2(0.));","argument list"),
])
def test_invalid_or_effectful_expression_is_not_admitted(sample, problem):
    with pytest.raises(ValueError,match=problem):
        compile_body(sample+"gl_FragColor=vec4(1.);")


def test_unused_samples_cannot_bypass_work_gate():
    loop = f"for(int i=0;i<16;++i){{for(int j=0;j<16;++j){{{SAMPLE}{SAMPLE}}}}}"
    with pytest.raises(ValueError,match="static budget"):
        compile_body(loop+"gl_FragColor=vec4(1.);")


@pytest.mark.isf_gl
def test_lone_sample_is_visually_a_noop_but_still_present(fixture):
    need_context()
    root = fixture[3]
    ref = {"file":still(root)}
    images = []
    for variant in (SAMPLE, ""):
        path = root / "tap.fs"
        path.write_bytes(source(variant+"gl_FragColor=IMG_THIS_NORM_PIXEL(inputImage);"))
        p = scene(fixture,ref,changes=lambda o:o.update(shader=pin(root,path)))
        with closing(Compositor(p,layer_cache=False)) as comp:
            images.append(comp.frame(0)[0].tobytes())
            assert comp.layers[0].isf.evidence["guard"]["discarded_image_reads"] == bool(variant)
    assert images[0] == images[1]

"""Continuous shader controls may bound exact unit steps, not arbitrary loops."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still

fixture = shared
CONTROL = dict(NAME="radius", TYPE="float", MIN=0, MAX=6, DEFAULT=4)
POSITIVE = """
float v;
for(float i=0.;i<=radius;++i) {
    if(i==0.) v=.2;
    else v+=.02;
}
gl_FragColor=vec4(v);
"""
SYMMETRIC = """
float r=float(int(radius));
float center;
for(float i=-1.*r;i<=r;++i) {
    if(0.==i) center=.25;
}
gl_FragColor=vec4(center);
"""


def checked(body, control=CONTROL):
    raw = ("/*" + json.dumps({"ISFVSN": "2", "INPUTS": [control]}) + "*/void main(){"+body+"}").encode()
    return compile_fragment(raw, shader_inputs(_metadata(raw)))[1]


@pytest.mark.parametrize("body", [POSITIVE, POSITIVE.replace("<=radius", "<=float(int(radius))"), SYMMETRIC])
def test_bounded_radius_and_zero_proof(body):
    receipt = checked(body)
    assert receipt["bounded_float_loops"] == receipt["zero_witnesses"] == 1


@pytest.mark.parametrize("body", [
    POSITIVE.replace("if(i==0.)", "if(i==0. && TIME>0.)"),
    POSITIVE.replace("if(i==0.)", "if(i==0. && radius>0.)"),
    POSITIVE.replace("if(i==0.)", "if(i==1.)"),
    POSITIVE.replace("if(i==0.)", "if(TIME>0.) break; if(i==0.)"),
    POSITIVE.replace("if(i==0.)", "if(TIME>0.) continue; if(i==0.)"),
    POSITIVE.replace("if(i==0.) v=.2;", "if(TIME>0.){if(i==0.) v=.2;}"),
    POSITIVE.replace("float v;\n", "").replace("if(i==0.) v=.2;", "float v; if(i==0.) v=.2;"),
    SYMMETRIC.replace("if(0.==i) center=.25;", "if(0.==i) center=.25; else center+=.1;"),
    SYMMETRIC.replace("if(0.==i) center=.25;", "if(TIME>0.) break; if(0.==i) center=.25;"),
])
def test_unguaranteed_assignment_is_rejected(body):
    with pytest.raises(ValueError, match="uninitialized components|compound writes"):
        checked(body)


@pytest.mark.parametrize(("body", "control", "message"), [
    (POSITIVE, dict(CONTROL, MAX=6.5), "whole-number float bounds"),
    (POSITIVE.replace("<=radius", "<radius"), CONTROL, "whole-number float bounds"),
    (POSITIVE.replace("float i=0.", "float i=1."), CONTROL, "1..16 iterations"),
    (SYMMETRIC, dict(CONTROL, MAX=8), "1..16 iterations"),
    (SYMMETRIC.replace("i<=r", "i<=radius"), CONTROL, "same checked radius"),
    (SYMMETRIC.replace("float center;", "r+=1.; float center;"), CONTROL, "expected ';'"),
    (SYMMETRIC.replace("for(float", "float radius=100.; float r2=float(int(radius)); for(float")
     .replace("-1.*r", "-1.*r2").replace("i<=r", "i<=r2"), CONTROL, "expected ';'"),
])
def test_bounds_do_not_come_from_unproved_values_or_exceed_trip_limit(body, control, message):
    with pytest.raises(ValueError, match=message):
        checked(body, control)


def test_same_radius_name_in_sibling_branches_is_still_lexical():
    result = checked(f"if(TIME>0.){{{SYMMETRIC}}}else{{{SYMMETRIC}}}")
    assert result["bounded_float_loops"] == result["zero_witnesses"] == 2


@pytest.mark.isf_gl
def test_native_silhouette_at_zero_fractional_and_maximum_radius(fixture):
    need_context()
    image = {"file": still(fixture[3])}
    outputs = {}
    for radius in [0, 4.9, 4, 6]:
        p = scene(fixture,image,key="silhouette-bloom",changes=lambda opts:opts.update(controls={"radius":radius}))
        with closing(Compositor(p, layer_cache=False)) as comp:
            outputs[radius] = comp.frame(7)[0].tobytes()
            assert comp.frame(37)[0].tobytes() == outputs[radius]
    assert outputs[4] == outputs[4.9]
    assert len({outputs[0], outputs[4], outputs[6]}) == 3

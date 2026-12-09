"""Exhaustiveness only follows a closed, read-only integer choice domain."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still


fixture = shared
MODE = dict(NAME="mode", TYPE="long", VALUES=[-2, 1, 4], LABELS=["A", "B", "C"], DEFAULT=1)
BODY = """
vec3 colour;
if (mode == -2) { colour = vec3(1.,0.,0.); }
else if (1 == mode) { colour = vec3(0.,1.,0.); }
else if (mode == 4) { colour = vec3(0.,0.,1.); }
gl_FragColor = vec4(colour,1.);
"""


def shader(body, *controls):
    raw = ("/*" + json.dumps({"ISFVSN": "2", "INPUTS": controls}) + "*/ void main() {" + body + "}").encode()
    return compile_fragment(raw, _metadata(raw)["inputs"])


def test_sparse_signed_choice_domain_is_exhaustive_without_rewriting_glsl():
    source, receipt = shader(BODY, MODE)
    assert BODY.strip() in source.replace("isf_host_colour", "gl_FragColor")
    assert receipt["exhaustive_choice_chains"] == 1
    assert receipt["branches"] == 3


@pytest.mark.parametrize(
    ("body", "controls"), [
        (BODY, [dict(MODE, VALUES=[-2, 1, 5])]),
        (BODY, [dict(NAME="mode", TYPE="long", MIN=-2, MAX=4, DEFAULT=1)]),
        (BODY.replace("mode == 4", "mode == 4 && TIME > 0."), [MODE]),
        (BODY.replace("mode == 4", "mode == 04"), [MODE]),
        (BODY.replace("mode == 4", "mode == 4."), [MODE]),
        (BODY.replace("mode == 4", "other == 4"), [MODE, dict(MODE, NAME="other")]),
        ("int mode = 6;\n" + BODY, [MODE]),
        (BODY.replace("colour = vec3(0.,0.,1.);", "colour.b = 1.;"), [MODE]),
    ],
)
def test_no_proof_from_missing_choice_noninteger_or_shadowed_value(body, controls):
    with pytest.raises(ValueError, match="uninitialized components"):
        shader(body, *controls)


def test_invalid_arm_still_checked_after_all_required_choices():
    advanced = BODY.replace("gl_FragColor", "else if (mode == 7) {colour = unknown();} gl_FragColor")
    with pytest.raises(ValueError, match="unsupported function"):
        shader(advanced, MODE)

def test_exhaustive_chain_does_not_waive_the_arm_work_budget():
    expensive = "for(int i=0;i<16;++i){for(int j=0;j<16;++j){x+=.1;}}"
    advanced = BODY.replace(
        "gl_FragColor", f"else if (mode == 7) {{float x=0.; {expensive} colour=vec3(x);}} gl_FragColor"
    )
    with pytest.raises(ValueError, match="static budget"):
        shader(advanced, MODE)


@pytest.mark.isf_gl
def test_print_stocks_render_three_distinct_images_and_reject_an_unlisted_value(fixture):
    need_context()
    source = {"file": still(fixture[3])}
    output = {}
    for stock in (-2, 1, 4, 0):
        p = scene(fixture, source, key="split-dye-print", changes=lambda o: o.update(controls={"stock": stock}))
        if stock == 0:
            with pytest.raises(ValueError, match="not in declared choices"):
                Compositor(p)
        else:
            with closing(Compositor(p, layer_cache=False)) as comp:
                output[stock] = comp.frame(0)[0].tobytes()
                assert comp.layers[0].isf.evidence["guard"]["exhaustive_choice_chains"] == 1
    assert len(set(output.values())) == 3

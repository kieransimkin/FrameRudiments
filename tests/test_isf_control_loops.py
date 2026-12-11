"""Prove control-bounded loop limits and maintain deterministic output."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor
from framerudiments.isf_metadata import _metadata
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene


fixture = shared
CHOICES = dict(NAME="taps", TYPE="long", DEFAULT=10, VALUES=[5, 10, 25], LABELS=["Low", "Mid", "High"])
BODY = """
    int count = taps;
    float gain = 0.0;
    for (int i=0; i<count; ++i) {gain += 0.04;}
    gl_FragColor = vec4(vec3(gain), 1.);
"""


def shader(body, control=CHOICES):
    return ("/*" + json.dumps({"ISFVSN":"2","INPUTS":[control]}) + "*/ void main() {" + body + "}").encode()


def report(body=BODY, control=CHOICES):
    raw = shader(body, control)
    return compile_fragment(raw, _metadata(raw)["inputs"])[1]


def test_direct_bound_and_stable_local_copy_charge_the_same_largest_choice():
    copy = report()
    direct = report(BODY.replace("int count = taps;", "").replace("i<count", "i<taps"))
    assert copy["control_loops"] == direct["control_loops"] == 1
    assert copy["expanded_steps"] == direct["expanded_steps"] + 1
    lower_cap = report(control=dict(CHOICES, VALUES=[5, 10, 15]))
    assert copy["expanded_steps"] == lower_cap["expanded_steps"] + 20


def test_bounded_long_without_choices_can_bound_a_countdown():
    result = report("float v=0.; for(int i=7; i>=taps; --i){v+=.04;} gl_FragColor=vec4(v);",
                    dict(NAME="taps", TYPE="long", MIN=2, MAX=7, DEFAULT=3))
    assert result["control_loops"] == 1


@pytest.mark.parametrize(("body", "control", "message"), [
    (BODY, dict(CHOICES, VALUES=[0, 10, 25]), "1..32 iterations"),
    (BODY, dict(CHOICES, VALUES=[5, 10, 33]), "1..32 iterations"),
    (BODY, dict(NAME="taps", TYPE="long", DEFAULT=10), "fixed decimal"),
    (BODY.replace("float gain =", "if(TIME>=0.){count+=1;} float gain ="), CHOICES, "fixed decimal"),
    (BODY.replace("gain += 0.04;", "count=1; gain += 0.04;"), CHOICES, "fixed decimal"),
    (BODY.replace("int count = taps;", "{int count = taps;} int count;"), CHOICES, "fixed decimal"),
    (BODY.replace("int count = taps;", "int taps=40; int count=taps;"), CHOICES, "fixed decimal"),
    ("vec4 col=vec4(0.25);float outp=0.;"
     "for(int i=0;i<taps;++i){outp+=col[i];} gl_FragColor=vec4(outp);", CHOICES, "outside the vector"),
    ("float v=0.;for(int i=0;i<taps;++i){for(int j=0;j<16;++j){v+=0.001;}}"
     "gl_FragColor=vec4(v);", CHOICES, "static budget"),
])
def test_control_limits_preserve_immutability_scope_indexing_and_work_caps(body, control, message):
    with pytest.raises(ValueError, match=message):
        report(body, control)


@pytest.mark.isf_gl
def test_controlled_loop_matches_low_mid_high_counts_on_gpu(fixture):
    need_context()
    root = fixture[3]
    raw = root / "quality.fs"
    raw.write_bytes(shader(BODY))
    for taps, expected in [(5, 51), (10, 102), (25, 255)]:
        def change(opts):
            opts.update(shader=pin(root, raw), controls={"taps": taps})
        p = scene(fixture, None, changes=change)
        with closing(Compositor(p, layer_cache=False)) as c:
            assert c.frame(0)[0].getpixel((16, 16)) == (expected, expected, expected)
            assert c.layers[0].isf.evidence["guard"]["control_loops"] == 1

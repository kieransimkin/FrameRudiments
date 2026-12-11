"""Exact integer loop visits can prove flow without changing authored GLSL."""

from contextlib import closing
from hashlib import sha256

import pytest

from framerudiments import Compositor
from test_isf_choice_chains import shader
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, scene, still

fixture = shared
BODY = """
vec3 colour;
for (int i=-1; i<=1; ++i) {
    float value;
    if (i == -1) value = .25;
    else if (0 == i) value = .5;
    else if (i == 1) value = .75;
    if (i == -1) colour.r = value;
    else if (0 == i) colour.g = value;
    else if (i == 1) colour.b = value;
}
gl_FragColor = vec4(colour,1.);
"""


@pytest.mark.parametrize("header", ["int i=-1; i<=1; ++i", "int i=1; i>=-1; i--"])
def test_coverage_and_cumulative_components_in_both_directions(header):
    body = BODY.replace("int i=-1; i<=1; ++i", header)
    emitted, guard = shader(body)
    assert body.strip() in emitted.replace("isf_host_colour", "gl_FragColor")
    assert guard["exhaustive_choice_chains"] == 2
    assert guard["counted_witnesses"] == 1


@pytest.mark.parametrize("alter", [
    lambda b: b.replace("i<=1", "i<=2"),
    lambda b: b.replace("i<=1", "i<1"),
    lambda b: b.replace("if (i == -1) colour.r", "if(TIME>0.) { if (i == -1) colour.r").replace(
        "colour.b = value;", "colour.b = value; }"
    ),
    lambda b: b.replace("if (i == -1) colour.r", "if(TIME>0.) break; if (i == -1) colour.r"),
    lambda b: b.replace("if (i == -1) colour.r", "if(TIME>0.) continue; if (i == -1) colour.r"),
    lambda b: b.replace("i == 1) colour.b", "i == 1 && TIME>0.) colour.b"),
    lambda b: b.replace("i == 1) colour.b", "i == -1) colour.b"),
    lambda b: b.replace(
        "if (i == -1) colour.r", "float unsafe = colour.r; if (i == -1) colour.r"
    ),
])
def test_no_witness_for_unvisited_cases_guards_or_early_reads(alter):
    with pytest.raises(ValueError, match="uninitialized components"):
        shader(alter(BODY))


def test_uniform_loop_bounds_use_only_the_shared_guaranteed_prefix():
    bound = dict(NAME="last", TYPE="long", MIN=0, MAX=1, DEFAULT=1)
    body = BODY.replace("i<=1", "i<=last")
    with pytest.raises(ValueError, match="uninitialized components"):
        shader(body, bound)
    _, guard = shader(body.replace("else if (i == 1) colour.b = value;", "colour.b = value;"), bound)
    assert guard["counted_witnesses"] == 1


def test_out_of_range_arm_still_checked():
    with pytest.raises(ValueError, match="unsupported function"):
        shader(BODY.replace("colour.b = value;", "colour.b = value; else if(i==2) colour.b=unlisted();"))


@pytest.mark.isf_gl
def test_render_counted_component_result_and_deterministic_ink(fixture):
    need_context()
    root = fixture[3]
    path = root / "counted.fs"
    content = ('/*{"ISFVSN":"2"}*/void main(){' + BODY + "}").encode()
    path.write_bytes(content)
    p = scene(fixture, None, changes=lambda o: o.update(shader=dict(path=path.name, sha256=sha256(content).hexdigest())))
    with closing(Compositor(p, layer_cache=False)) as comp:
        pixel = comp.frame(0)[0].getpixel((16,16))
        assert all(abs(a-b) <= 1 for a,b in zip(pixel,(64,128,191),strict=True))
    p = scene(fixture, {"file": still(root)}, key="three-ink-register")
    with closing(Compositor(p, layer_cache=False)) as comp:
        first = comp.frame(0)[0].tobytes()
        assert comp.frame(11)[0].tobytes() != first
        assert comp.frame(0)[0].tobytes() == first

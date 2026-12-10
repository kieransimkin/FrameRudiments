"""Long scans require an immutable tiny raster, a host arm, and bounded work."""

import json

import pytest

from framerudiments.isf_metadata import _metadata, shader_inputs
from framerudiments.sonic_isf import compile_fragment, micro_pass_sizes

SCAN = """
    float sum = 0.;
    for (int i=0; i<256; ++i) { sum += IMG_PIXEL(inputImage,vec2(float(i),.5)).r; }
    gl_FragColor = vec4(sum);
"""


def checked(*, width="2", height="1", scan=SCAN, branch=None):
    head = dict(ISFVSN="2", INPUTS=[dict(NAME="inputImage", TYPE="image")], PASSES=[
        dict(TARGET="stats", WIDTH=width, HEIGHT=height, FLOAT=True), {},
    ])
    raw = ("/*" + json.dumps(head) + "*/\nvoid main() {" + (
        branch if branch is not None else f"if (PASSINDEX == 0) {{ {scan} }} else {{ gl_FragColor=vec4(.1); }}"
    ) + "}").encode()
    meta = _metadata(raw)
    return compile_fragment(raw, shader_inputs(meta), ["stats"], pass_count=2,
                            micro_passes=micro_pass_sizes(meta["pass_plan"]))


def test_long_scan_is_charged_separately_only_on_two_pixel_pass():
    source, report = checked()
    micro = report["micro_pass_work"]["0"]
    assert micro["pixels"] == 2
    assert micro["calls"] >= 256 and micro["steps"] > 256
    assert report["expanded_steps"] < 20
    assert "i<256" in source


@pytest.mark.parametrize(("width", "height"), [("$WIDTH", "1"), ("3", "1"), ("2", "2"), ("$WIDTH/128", "1")])
def test_larger_or_dynamic_sizes_do_not_get_the_micro_budget(width, height):
    with pytest.raises(ValueError, match="1..16 fixed"):
        checked(width=width, height=height)


def test_screen_and_non_host_branches_do_not_inherit_a_micro_budget():
    for branch in (
        f"if (PASSINDEX==0) {{ gl_FragColor=vec4(0.); }} else {{ {SCAN} }}",
        f"if (TIME==0.) {{ {SCAN} }} else {{ gl_FragColor=vec4(0.); }}",
    ):
        with pytest.raises(ValueError, match="1..16 fixed"):
            checked(branch=branch)


def test_micro_scan_still_has_fixed_trip_and_aggregate_work_limits():
    with pytest.raises(ValueError, match="1..16 fixed"):
        checked(scan=SCAN.replace("i<256", "i<257"))
    with pytest.raises(ValueError, match="static budget"):
        checked(scan=SCAN.replace("sum += IMG_PIXEL", ("sum += .1; " * 35) + "sum += IMG_PIXEL"))
    branch = f"if (PASSINDEX == 0) {{ {SCAN} }} else {{ gl_FragColor=vec4(.1); }}"
    with pytest.raises(ValueError, match="shared work budget"):
        checked(branch=branch * 18)

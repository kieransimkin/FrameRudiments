"""Static limits and actual shader branches, loop output and scope semantics."""

from contextlib import closing
import os

import pytest

if not os.environ.get("FRAMERUDIMENTS_REQUIRE_ISF_GL"):
    pytest.importorskip("soundfile")

from framerudiments import Compositor  # noqa: E402
from framerudiments.isf_metadata import _metadata  # noqa: E402
from framerudiments.sonic_isf import compile_fragment  # noqa: E402
from test_isf_feedback_bank import need_context  # noqa: E402
from test_sonic_isf import fixture  # noqa: E402


def check(code):
    raw = (
        '/*{"ISFVSN":"2.0","INPUTS":[{"NAME":"wave","TYPE":"audio"}]}*/ void main(){' + code + "}"
    ).encode()
    return compile_fragment(raw, _metadata(raw)["inputs"])[1]


def test_branches_fixed_loops_and_compound_assignments_are_bounded():
    result = check("""
       vec2 v = vec2(0.0);
       for (int i = 1; i <= 4; ++i) {
           v.x += float(i) * 0.02;
           if (i < 3) { v.y += 0.01; } else { v.y += 0.02; }
       }
       if (v.x > 0.1) { gl_FragColor = vec4(v, 0.2, 1.0); }
       else if (v.y > 0.1) { gl_FragColor = vec4(0.7); }
       else { gl_FragColor = vec4(0.0); }
    """)
    assert result["loops"] == 1 and result["branches"] == 3
    assert 12 < result["expanded_steps"] < 40


@pytest.mark.parametrize(
    ("code", "match"),
    [
        ("for(int i=0; i<FRAMEINDEX; i++){} gl_FragColor=vec4(1);", "literal|decimal"),
        ("for(int i=0; i<17; i++){} gl_FragColor=vec4(1);", "fixed iterations"),
        ("for(int i=3; i>0; i++){} gl_FragColor=vec4(1);", "expected '--'"),
        ("for(int i=3; i>=4; --i){} gl_FragColor=vec4(1);", "fixed iterations"),
        ("for(int i=16; i>=0; --i){} gl_FragColor=vec4(1);", "fixed iterations"),
        ("for(int i=0; i<2; i++){ i += 1; } gl_FragColor=vec4(1);", "mutable local"),
        ("for(int i=0; i<2; i++){ break; } gl_FragColor=vec4(1);", "mutable local"),
        ("for(int i=0; i<2; i++){ continue; } gl_FragColor=vec4(1);", "mutable local"),
        ("while(TIME>0.0){} gl_FragColor=vec4(1);", "mutable local"),
        ("for(int i=0; i<16; i++){for(int j=0; j<16; j++){float p=1.0;}} gl_FragColor=vec4(1);", "budget"),
        ("if(TIME>0.0) float tmp=1.0; gl_FragColor=vec4(1);", "require braces"),
        ("if(TIME>0.0) { float x=1.0; } gl_FragColor=vec4(x);", "identifier"),
        ("const float x=1.0; x=0.0; gl_FragColor=vec4(x);", "mutable local"),
        ("TIME += 1.0; gl_FragColor=vec4(0);", "mutable local"),
        ("if(TIME>0.0){return;} gl_FragColor=vec4(0);", "early return"),
        ("vec4 c=vec4(0); c.xx=vec2(1); gl_FragColor=c;", "swizzle"),
    ],
)
def test_bad_or_unbounded_controls_fail_static_admission(code, match):
    with pytest.raises(ValueError, match=match):
        check(code)


@pytest.mark.isf_gl
def test_native_branches_and_sampled_loop_known_pixels(tmp_path):
    need_context()
    scene, _ = fixture(
        tmp_path,
        body="""void main(){
       float total = 0.0;
       vec3 rgb = vec3(0.0);
       for(int i=0; i<4; ++i){
           total += float(i + 1) * 0.01;
       }
       if (TIME >= 0.25) {
           rgb.r = total * 2.0;
           gl_FragColor = vec4(rgb, 1.0);
       } else {
           rgb.b = total;
           gl_FragColor = vec4(rgb, 1.0);
       }
    }""",
    )
    with closing(Compositor(scene, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((58, 58)) == pytest.approx((0, 0, 26), abs=1)
        assert comp.frame(18)[0].getpixel((58, 58)) == pytest.approx((51, 0, 0), abs=1)
        assert comp.frame(60)[0].getpixel((58, 58)) == pytest.approx((0, 0, 26), abs=1)

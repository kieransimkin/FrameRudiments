"""Qualify deferred assignment and native per-pass pixel coordinates."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from test_isf_helpers import compile_code
from test_isf_image_filters import fixture as sprite_fixture, scene, still

fixture = sprite_fixture


def main(code):
    return compile_code("void main() {" + code + "}")


def test_deferred_value_joins_all_branches_and_flows_out_of_fixed_loops():
    fragment, report = main("""
        vec4 tint;
        float strength;
        if (TIME < 1.0) {
            tint = vec4(0.1);
        } else if (TIME < 2.0) {
            tint = vec4(0.3);
        } else {
            tint = vec4(0.5);
        }
        for (int i = 0; i < 3; ++i) {
            strength = tint.r;
        }
        tint.r += strength;
        gl_FragColor = vec4(tint.rgb, gl_FragCoord.w);
    """)
    assert report["deferred_locals"] == 2
    assert report["loops"] == 1 and report["branches"] == 2
    assert "uniform vec4 gl_FragCoord" not in fragment


@pytest.mark.parametrize(
    "code",
    [
        "float x; gl_FragColor = vec4(x);",
        "float x; x = x + 1.0; gl_FragColor = vec4(x);",
        "float x; if (TIME > 0.0){x=1.0;} gl_FragColor = vec4(x);",
        "float x; if (TIME > 0.0){x=1.0;} else if (TIME < 0.0){x=2.0;} gl_FragColor=vec4(x);",
        "float x; for(int i=0;i<2;i++){if(TIME>0.0){x=1.0;}} gl_FragColor=vec4(x);",
        "if (TIME > 0.0){float x; x=1.0;} gl_FragColor = vec4(x);",
        "float x; if (x > 0.0){x=1.0;} gl_FragColor = vec4(0.0);",
    ],
)
def test_maybe_uninitialized_reads_are_rejected(code):
    with pytest.raises(ValueError, match="inaccessible identifier"):
        main(code)


@pytest.mark.parametrize(
    ("code", "match"),
    [
        ("vec4 tint; tint.r = 1.0; gl_FragColor = tint;", "uninitialized components"),
        ("float x; x+=1.0; gl_FragColor = vec4(x);", "compound writes require initialized"),
        ("const float x; gl_FragColor = vec4(x);", "expected '='"),
        ("gl_FragCoord.x = 0.0; gl_FragColor = vec4(1.0);", "mutable local"),
        ("float gl_FragCoord=0.0; gl_FragColor = vec4(1.0);", "reserved"),
    ],
)
def test_deferred_assignment_rules_remain_fail_closed(code, match):
    with pytest.raises(ValueError, match=match):
        main(code)


def test_deferred_locals_in_helpers_use_same_checks():
    _, report = compile_code("""
        float ramp(float x) {
            float v;
            if (x > 0.5) { v = 0.6; } else { v = x; }
            return v;
        }
        void main() { gl_FragColor = vec4(ramp(0.5)); }
    """)
    assert report["helpers"] == report["deferred_locals"] == 1


@pytest.mark.isf_gl
def test_gallery_afterimage_uses_deferred_locals_on_native_passes(fixture):
    from test_isf_feedback_bank import need_context

    need_context()
    root = fixture[3]
    p = scene(fixture, {"file": still(root)}, key="footage-afterimage")
    with closing(Compositor(p, layer_cache=False)) as comp:
        expected = comp.frame(12)[0].tobytes()
        assert comp.layers[0].isf.evidence["guard"]["deferred_locals"] == 1
        assert expected != comp.frame(0)[0].tobytes()
        assert comp.frame(12)[0].tobytes() == expected
    with closing(Compositor(p, layer_cache=False)) as replay:
        assert replay.frame(12)[0].tobytes() == expected

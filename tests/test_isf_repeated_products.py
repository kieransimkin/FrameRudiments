"""The restricted unary product macros preserve preprocessor token semantics."""

from contextlib import closing
import re

import pytest

from framerudiments import Compositor
from framerudiments.isf_compat import desktop_fragment
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene

fixture = shared
DEFINES = "#define SQUARE(x) x*x\n#define CUBE(x) x*x*x\n"
HEADER = b'/*{"ISFVSN":"2"}*/\n'


def test_orders_definitions_and_preserves_nonparenthesised_arithmetic():
    text, evidence = desktop_fragment(
        "float a = SQUARE(1);\n" + DEFINES
        + "float b = SQUARE(2. + 3.);\nfloat c = CUBE(\nSQUARE(vec2(1.,2.).x)\n);",
        reserved=set(),
    )
    assert evidence["product_macros"] == 2
    close = re.sub(r"\s+", "", text)
    assert "floata=SQUARE(1);" in close
    assert "floatb=2.+3.*2.+3.;" in close
    assert close.count("vec2(1.,2.).x") == 6


@pytest.mark.parametrize("body,reason", [
    ("#define M(x) x*x*x*x\n", "general macros"),
    ("#define M(x) y*y\n", "general macros"),
    ("#define M(x,y) x*y\n", "general macros"),
    ("#define M(x) x##x\n", "own line"),
    ("#define M(x) x*x\n#define M 2\n", "duplicate alias"),
    ("#define TIME(x) x*x\n", "reserved name"),
    ("#define gl_FragCoord(x) x*x\n", "reserved name"),
    (DEFINES + "float a = SQUARE();", "balanced expression"),
    (DEFINES + "float a = SQUARE(1.,2.);", "balanced expression"),
    (DEFINES + "float a = SQUARE(1.;", "balanced expression"),
    (DEFINES + "float a = SQUARE;", "followed by an argument"),
    (DEFINES + "float a = CUBE(CUBE(CUBE(CUBE(CUBE(1.)))));", "nesting exceeds"),
    (DEFINES + "float a = CUBE(CUBE(CUBE(CUBE(" + "0.+ "*15000 + "1.))));", "source size limit"),
])
def test_rejects_unchecked_macros_and_over_expansion(body, reason):
    with pytest.raises(ValueError, match=reason):
        desktop_fragment(body, reserved={"TIME"})


def test_expanded_arms_still_consume_full_shader_work():
    body = DEFINES + "void main(){float x=0.;for(int i=0;i<16;++i){for(int j=0;j<16;++j){x+=CUBE(.1);}}"
    with pytest.raises(ValueError, match="static budget"):
        compile_fragment(HEADER + (body + "gl_FragColor=vec4(x);}").encode(), [])


@pytest.mark.isf_gl
def test_native_product_preserves_the_authored_operator_precedence(fixture):
    need_context()
    body = "void main(){gl_FragColor=vec4(SQUARE(.1 + .2),CUBE(.5),SQUARE((.1 + .2)),1.);}"
    path = fixture[3] / "product.fs"
    path.write_bytes(HEADER + (DEFINES + body).encode())
    p = scene(fixture,None,changes=lambda o:o.update(shader=pin(fixture[3],path)))
    with closing(Compositor(p,layer_cache=False)) as comp:
        frame = comp.frame(0)[0]
        assert all(abs(a-b) <= 1 for a,b in zip(frame.getpixel((16,16)),(82,32,23),strict=True))
        assert comp.layers[0].isf.evidence["guard"]["product_macros"] == 2

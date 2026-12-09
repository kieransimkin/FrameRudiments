"""Legacy helper calls are never executed if their single scalar result is unused."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as shared, pin, scene


fixture = shared
HEADER = '/*{"ISFVSN":"2"}*/\n'
KERNEL = "float kernel(float p){for(int i=0;i<16;++i){p+=.02;p*=.99;}return p;}"
HELPER = "float piece(float p){float spare=kernel(p);return p;}"
MAIN = "void main(){gl_FragColor=vec4(piece(.2),0.,0.,1.);}"


def checked(source):
    return compile_fragment((HEADER+source).encode(), [])


def test_unused_value_stays_in_glsl_but_does_not_count_as_executed():
    src, report = checked(KERNEL + HELPER + MAIN)
    assert "if (false) { float spare=kernel(p);" in src
    assert report["unevaluated_initializers"] == 1
    assert report["expanded_steps"] < 10


@pytest.mark.parametrize("variant", [
    HELPER.replace("return p;", "return p+spare;"),
    HELPER.replace("return p;", "spare=0.;return p;"),
    HELPER.replace("kernel(p);", "kernel(p), other=.1;"),
    HELPER.replace("float spare", "const float spare"),
])
def test_used_grouped_and_const_locals_keep_their_original_work(variant):
    _, report = checked(KERNEL + variant + MAIN)
    assert report["unevaluated_initializers"] == 0
    assert report["expanded_steps"] > 40


def test_unused_expression_still_checks_names_and_resources():
    with pytest.raises(ValueError, match="unknown or inaccessible"):
        checked(KERNEL + HELPER.replace("kernel(p)", "kernel(missing)") + MAIN)


def test_unused_initializers_cannot_hide_expanded_compiler_work():
    initializers = "".join(f"float unused{i}=kernel(p);" for i in range(15))
    helper = f"float piece(float p){{{initializers}return p;}}"
    heavy = KERNEL.replace("p*=.99;", "p*=.99;p+=.04;p*=.97;")
    with pytest.raises(ValueError, match="whole-source work budget"):
        checked(heavy + helper + MAIN)


def test_missing_statement_after_if_reports_a_checked_error():
    with pytest.raises(ValueError, match="incomplete statement"):
        checked("void main(){gl_FragColor=vec4(1.); if (TIME>0.)}")


@pytest.mark.isf_gl
def test_native_compiler_still_rejects_bad_type_inside_disabled_block(fixture):
    need_context()
    root = fixture[3]
    path = root / "bad.fs"
    invalid = KERNEL + HELPER.replace("kernel(p)", "kernel(vec2(p))") + MAIN
    path.write_text(HEADER + invalid, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts:opts.update(shader=pin(root,path)))
    with closing(Compositor(p, layer_cache=False)) as comp:
        import moderngl
        with pytest.raises(moderngl.Error, match="GLSL Compiler failed"):
            comp.frame(0)

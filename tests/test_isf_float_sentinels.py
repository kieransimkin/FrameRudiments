"""Keep float sentinels in ISF independent of integer and transition limits."""

import pytest

from framerudiments.gl_shader_guard import inspect_restricted_gl_transition
from framerudiments.sonic_isf import compile_fragment


def fragment(statement):
    raw = '/*{"ISFVSN":"2"}*/\nvoid main() {' + statement + '}'
    return compile_fragment(raw.encode(), {})


@pytest.mark.parametrize("literal", ["1e10", "10000000000.0", "-1.0E+10"])
def test_isf_float_distance_sentinel_preserved(literal):
    source, receipt = fragment(f"float d = {literal}; gl_FragColor = vec4(min(d, 1.0));")
    assert literal in source
    assert receipt["expanded_steps"] == 2


@pytest.mark.parametrize("literal", ["1000000001", "10000000001.0", "1e11", "-1e11", "1e500"])
def test_isf_rejects_large_integers_and_larger_or_nonfinite_floats(literal):
    with pytest.raises(ValueError, match="numeric literal is outside"):
        fragment(f"gl_FragColor = vec4({literal});")


def test_sentinel_is_not_an_index_or_loop_bound():
    with pytest.raises(ValueError, match="whole-number"):
        fragment("for (float i = 0.; i < 1e10; ++i) {} gl_FragColor = vec4(0.);")
    with pytest.raises(ValueError, match="literal component"):
        fragment("vec2 v = vec2(0.); gl_FragColor = vec4(v[1e10]);")


def test_general_gl_transition_keeps_original_float_limit():
    with pytest.raises(ValueError, match="numeric literal is outside"):
        inspect_restricted_gl_transition("vec4 transition(vec2 uv) { return vec4(1e10); }")


def test_preprocessor_alias_limit_is_unchanged():
    source = b'/*{"ISFVSN":"2"}*/\n#define BIG 1e10\nvoid main(){gl_FragColor=vec4(BIG);}'
    with pytest.raises(ValueError, match="numeric alias"):
        compile_fragment(source, {})

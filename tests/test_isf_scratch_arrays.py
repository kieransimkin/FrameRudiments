"""Check private legacy scratch storage and existing integer loop counters."""

from contextlib import closing

import pytest

from framerudiments import Compositor
from framerudiments.sonic_isf import compile_fragment
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, pin, scene


fixture = sprite_fixture
HEADER = '/*{"ISFVSN":"2"}*/\n'
SCRATCH = """
vec2 palette[2];
vec2 samplePalette(bool clipped) {
    palette[0] = vec2(.125, .25);
    palette[1] = vec2(.375, .5);
    vec2 total = vec2(0.0);
    int i;
    for (i=0; i<2; ++i) {
        total += palette[i];
        if (clipped) break;
    }
    // A legacy counter retains its actual value after the loop.
    return vec2(total.x, float(i) * .25);
}
void main() {
    vec2 full = samplePalette(false);
    vec2 cropped = samplePalette(true);
    gl_FragColor = vec4(full, cropped.x, 1.0);
}
"""


def shader(source):
    return compile_fragment((HEADER + source).encode(), {})


def test_single_owner_scratch_array_becomes_checked_local_storage():
    source, report = shader(SCRATCH)
    assert "vec2 samplePalette(bool clipped) { vec2 palette[2];" in source
    assert source.count("vec2 palette[2];") == 1
    assert report["array_elements"] == 2 and report["counted_indices"] == 1


@pytest.mark.parametrize(("source", "reason"), [
    ("vec2 buf[2]; float f(){buf[0]=vec2(1.);return 0.;}"
     "void main(){gl_FragColor=vec4(buf[0], f(), 1.);}", "only one function"),
    ("float buf[2]; float f(float buf){return buf;}"
     "void main(){gl_FragColor=vec4(f(0.));}", "collide"),
    ("float buf[2]; float f(){return buf[1];}"
     "void main(){gl_FragColor=vec4(f());}", "uninitialized"),
    ("float buf[2]; void main(){if(TIME>0.){buf[1]=1.;}"
     "gl_FragColor=vec4(buf[1]);}", "uninitialized"),
    ("float buf[2]; void main(){buf[2]=1.;gl_FragColor=vec4(0.);}", "outside"),
    ("float buf[2]; void main(){buf[0]=0.;buf[1]=1.;float a=0.;int i;"
     "for(i=0;i<3;++i){a+=buf[i];}gl_FragColor=vec4(a);}", "outside"),
    ("float buf[17]; void main(){gl_FragColor=vec4(0.);}", "1..16"),
    ("float buf[1]; void main(){gl_FragColor=vec4(0.);}", "single function owner"),
    ("float a[16]; float b[16]; float c[16]; float d[16]; float e[1];"
     "void main(){gl_FragColor=vec4(0.);}", "64 declared elements"),
    ("void main(){const int i=0; for(i=0;i<2;++i){}gl_FragColor=vec4(0.);}", "writable local int"),
    ("void main(){int i; for(i=0;i<2;++i){i=2;}gl_FragColor=vec4(0.);}", "mutable local"),
    ("void main(){int i; for(i=0;i<2;++i){for(i=0;i<2;++i){} }"
     "gl_FragColor=vec4(0.);}", "writable local int"),
    ("void main(){int i; for(i=0;i<17;++i){}gl_FragColor=vec4(0.);}", "1..16 fixed"),
])
def test_legacy_storage_and_counters_still_reject_unsafe_operations(source, reason):
    with pytest.raises(ValueError, match=reason):
        shader(source)


@pytest.mark.isf_gl
def test_scratch_values_reset_per_call_and_legacy_loop_keeps_exit_value(fixture):
    need_context()
    root = fixture[3]
    raw = root / "scratch-palette.fs"
    raw.write_text(HEADER + SCRATCH, encoding="utf-8")
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, raw)))
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert comp.frame(0)[0].getpixel((16, 16)) == (128, 128, 32)

"""Check bounded pass dimensions and many-pass feedback against native rendering."""

from contextlib import closing
import json

import pytest

from framerudiments import Compositor, Project
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.isf_metadata import _passes
from framerudiments.isf_pass_size import pass_dimension
from framerudiments.sonic_isf import _working_texture_bytes, compile_fragment, plans
from test_isf_feedback_bank import need_context
from test_isf_image_filters import fixture as sprite_fixture, footage, pin, scene

fixture = sprite_fixture


@pytest.mark.parametrize(
    ("dimension", "output"),
    [
        ("2", 2),
        ("1.0", 1),
        (" $WIDTH ", 127),
        ("$WIDTH/3", 42),
        ("floor($WIDTH/3.0)", 42),
        ("max($WIDTH/100.0,1.0)", 1),
        ("max(floor($WIDTH*0.02),2.0)", 2),
        ("floor($WIDTH*min((0.3),1.0))", 38),
        ("$WIDTH*0.125", 15),
        ("max($WIDTH/486.0,8.0)", 8),
    ],
)
def test_static_resize_arithmetic(dimension, output):
    assert pass_dimension(dimension, "WIDTH", 127) == output


@pytest.mark.parametrize(
    "dimension",
    [
        True,
        0,
        2049,
        1.5,
        "2.5",
        "$HEIGHT",
        "$WIDTH + 4",
        "$WIDTH / 0",
        "$WIDTH*1.1",
        "$WIDTH/0.25",
        "max($WIDTH/2,2049)",
        "$WIDTH*$user",
        "$WIDTH / 2049",
        "floor(floor($WIDTH))",
        "1e2",
        "$WIDTH\n/2",
    ],
)
def test_unknown_or_expanding_size_expressions_fail_closed(dimension):
    with pytest.raises(ValueError, match="bounded scale"):
        pass_dimension(dimension, "WIDTH", 512)


def test_named_and_output_pass_descriptions_and_sampler_cap():
    meta = _passes(
        [
            {"TARGET": "state", "DESCRIPTION": "tiny", "WIDTH": "1.0", "HEIGHT": "1"},
            {"DESCRIPTION": "present"},
        ],
        [],
    )
    p = plans({"pass_plan": meta}, (128, 61))
    assert [(x["size"], x["description"]) for x in p] == [((1, 1), "tiny"), ((128, 61), "present")]
    long = _passes([dict(TARGET=f"b{i}", WIDTH=1, HEIGHT=1) for i in range(12)], [])
    with pytest.raises(ValueError, match="16 sampler"):
        plans({"pass_plan": long, "inputs": [{"type": "audio"}] * 4 + [{"type": "image"}]}, (128, 61))
    with pytest.raises(ValueError, match="DESCRIPTION"):
        _passes([{"DESCRIPTION": 4}], [])


def test_catalogue_probes_exact_size_and_reports_large_allocations(tmp_path):
    shader = tmp_path / "candidate.fs"
    meta = {
        "ISFVSN": "2",
        "PASSES": [{"TARGET": f"big{i}", "FLOAT": True, "PERSISTENT": True} for i in range(7)] + [{}],
    }
    shader.write_text("/*" + json.dumps(meta) + "*/ void main(){gl_FragColor=vec4(1.0);}", encoding="utf-8")
    small = inspect_bank(tmp_path)
    assert small["matches"] == 1 and small["probe_size"] == (512, 512)
    assert small["files"][0]["pass_layout"][0]["size"] == (512, 512)
    large = inspect_bank(tmp_path, size=(1920, 1080))
    assert large["matches"] == 1
    assert large["files"][0]["working_texture_bytes"] > 64 * 1024**2


@pytest.mark.isf_gl
def test_ten_pass_feedback_retains_prior_footage_and_replays_exactly(fixture):
    need_context()
    p = scene(fixture, {"footage": {"manifest": footage(fixture[3]), "edge": "error"}}, key="feedback-prism")
    with closing(Compositor(p, layer_cache=False)) as comp:
        early = comp.frame(0)[0].tobytes()
        later = comp.frame(16)[0].tobytes()
        assert early != later and comp.frame(30)[0].tobytes() == early
        assert comp.frame(46)[0].tobytes() == later
        e = comp.layers[0].isf.evidence["passes"]
        assert len(e) == 10 and e[0]["size"] == (1, 1) and e[1]["size"] == (21, 16)
        assert sum(p["persistent"] for p in e) == 9
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(16)[0].tobytes() == later
    root = fixture[3]
    bypass = root / "feedback-hidden.fs"
    shader = (root / "filter.fs").read_text(encoding="utf-8")
    bypass.write_text(shader.replace("echoes * tint", "echoes * tint * 0.0"), encoding="utf-8")
    layer = p.data["layers"][0]
    opts = dict(layer["isf_audio"], shader=pin(root, bypass))
    comparison = Project(dict(p.data, layers=[dict(layer, isf_audio=opts)]), root)
    with closing(Compositor(comparison, layer_cache=False)) as clean:
        assert clean.frame(0)[0].tobytes() == early
        assert clean.frame(16)[0].tobytes() != later


SCALE = {"name": "quality", "type": "float", "minimum": 0, "maximum": 1}
COUNT = {"name": "entries", "type": "long", "minimum": 1, "maximum": 256}


@pytest.mark.parametrize("expr", [
    "max(8.0,floor($WIDTH*$quality))", "max(floor($WIDTH*$quality),8.0)",
])
def test_exact_scale_is_fixed_by_configuration(expr):
    declarations = [SCALE]
    assert pass_dimension(expr, "WIDTH", 127, declarations=declarations) == 127
    assert pass_dimension(expr, "WIDTH", 127, declarations=declarations, values={"quality": .25}) == 31
    assert pass_dimension(expr, "WIDTH", 127, declarations=declarations, values={"quality": 0}) == 8
    assert pass_dimension("$WIDTH*$quality", "WIDTH", 100, declarations=declarations,
                          values={"quality": .29}) == 29


def test_control_sized_strip_checks_range_and_type():
    bounds = {"declarations": [COUNT]}
    assert pass_dimension("$entries", "WIDTH", 32, **bounds) == 256
    assert pass_dimension("$entries", "WIDTH", 32, values={"entries": 128}, **bounds) == 128
    for value in (None, True, 0, 257, 12.5, float("nan")):
        with pytest.raises(ValueError, match="configured value"):
            pass_dimension("$entries", "WIDTH", 32, values={"entries": value}, **bounds)


@pytest.mark.parametrize("control", [
    {"name": "quality", "type": "float", "maximum": 1},
    dict(SCALE, minimum=-.1),
    dict(SCALE, maximum=1.1),
    dict(SCALE, type="audioFFT"),
    dict(SCALE, name="progress"),
])
def test_unbounded_or_timed_controls_cannot_set_pass_dimensions(control):
    with pytest.raises(ValueError, match="non-timed float/long"):
        pass_dimension(f"$WIDTH*${control['name']}", "WIDTH", 64, declarations=[control])


def test_catalogue_estimate_uses_maximum_and_runtime_uses_selected_value():
    state = dict(TARGET="store", PERSISTENT=True, FLOAT=True, WIDTH="$WIDTH*$quality", HEIGHT="$HEIGHT*$quality")
    meta = {"inputs": [SCALE], "pass_plan": _passes([state, {}], [SCALE])}
    size = (1920, 1080)
    maximum = plans(meta, size)
    selected = plans(meta, size, controls={"quality": .25})
    assert [p["size"] for p in selected] == [(480, 270), size]
    assert maximum == plans(meta, size, controls={"quality": 1})
    assert _working_texture_bytes(selected, size, 0) < 64 * 1024**2 < _working_texture_bytes(maximum, size, 0)


def test_legacy_persistence_alias_remains_strict():
    assert _passes([{"TARGET": "state", "persistent": True}], [])[0]["persistent"] is True
    with pytest.raises(ValueError, match="both persistent and PERSISTENT"):
        _passes([{"TARGET": "state", "persistent": True, "PERSISTENT": True}], [])
    with pytest.raises(ValueError, match="must be boolean"):
        _passes([{"TARGET": "state", "persistent": 1}], [])


@pytest.mark.isf_gl
def test_configured_history_resolution_reaches_gpu_and_survives_replay(fixture):
    need_context()
    root = fixture[3]
    sequence = {"footage": {"manifest": footage(root)}}

    def build(scale):
        def change(opts):
            opts.update(images={"maskImage": sequence}, controls={"historyScale": scale})
        return scene(fixture, sequence, key="mask-afterglow", changes=change)

    p = build(.25)
    with closing(Compositor(p, layer_cache=False)) as c:
        first = c.frame(0)[0].tobytes()
        sample = c.frame(17)[0].tobytes()
        assert c.layers[0].isf.passes[0]["size"] == (16, 12)
        assert sample != first and c.frame(47)[0].tobytes() == sample
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(17)[0].tobytes() == sample
    with closing(Compositor(build(.5), layer_cache=False)) as c:
        assert c.layers[0].isf.passes[0]["size"] == (32, 24)
        assert c.frame(17)[0].tobytes() != sample


SNAPSHOT = (
    "vec4 state = IMG_PIXEL(state, vec2(.5));"
    "gl_FragColor = vec4(1. - state.r, .25, .5, 1.);"
)


def snapshot_shader(body):
    meta = {"ISFVSN": "2", "PASSES": [{"TARGET": "state", "PERSISTENT": True, "WIDTH": 1, "HEIGHT": 1}, {}]}
    return ("/*" + json.dumps(meta) + "*/ void main() {" + body + "}").encode()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("vec4 state = vec4(1); gl_FragColor = state;", "same pass target"),
        ("vec4 state = IMG_PIXEL(state, vec2(.5)) + vec4(.2); gl_FragColor = state;", "single image sample"),
        ("vec4 state = IMG_PIXEL(state, vec2(.5)); state.r = 0.; gl_FragColor = state;", "mutable local"),
        ("vec4 state = IMG_PIXEL(state, vec2(.5)); gl_FragColor = IMG_PIXEL(state, vec2(.5));", "not a sampler"),
        ("float state = 1.; gl_FragColor = vec4(state);", "reserved local name"),
        ("vec4 state; gl_FragColor = state;", "expected '='"),
        ("if (PASSINDEX == 0) {vec4 state = IMG_PIXEL(state,vec2(.5));} gl_FragColor = vec4(state.r);",
         "swizzle"),
    ],
)
def test_snapshot_is_checked_and_does_not_change_other_bindings(body, message):
    with pytest.raises(ValueError, match=message):
        compile_fragment(snapshot_shader(body), [], ["state"])


def test_snapshot_syntax_does_not_shadow_input_samplers():
    with pytest.raises(ValueError, match="reserved local name"):
        compile_fragment(snapshot_shader(SNAPSHOT), [{"name": "state", "type": "image"}])


@pytest.mark.isf_gl
def test_feedback_snapshot_uses_prior_pixel_and_does_not_escape_its_pass_branch(fixture):
    need_context()
    root = fixture[3]
    path = root / "snapshot.fs"
    path.write_bytes(snapshot_shader(
        f"if(PASSINDEX==0) {{{SNAPSHOT}}}"
        "else {gl_FragColor = IMG_PIXEL(state, vec2(.5));}"
    ))
    p = scene(fixture, None, changes=lambda opts: opts.update(shader=pin(root, path)))
    with closing(Compositor(p, layer_cache=False)) as c:
        first = c.frame(0)[0].getpixel((16, 16))
        second = c.frame(1)[0].getpixel((16, 16))
        assert first == (255, 64, 128) and second == (0, 64, 128)
        assert c.frame(31)[0].getpixel((16, 16)) == second
        assert c.layers[0].isf.evidence["guard"]["feedback_snapshots"] == 1
    with closing(Compositor(p, layer_cache=False)) as c:
        assert c.frame(13)[0].getpixel((16, 16)) == second

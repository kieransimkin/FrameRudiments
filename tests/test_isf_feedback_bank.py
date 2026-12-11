"""Multipass texture order, feedback lifetime, seek/repeat and bank inventory."""

from contextlib import closing
import json
import os
from pathlib import Path

import pytest

from framerudiments import Compositor, Project
from framerudiments.io import sha256
from framerudiments.isf_metadata import inspect_isf
import test_sonic_scope as scope

if not os.environ.get("FRAMERUDIMENTS_REQUIRE_ISF_GL"):
    pytest.importorskip("soundfile")

from framerudiments.isf_catalogue import inspect_bank  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def project(tmp_path, passes, body, *, seconds=1, event_inputs=(), extras=None):
    import numpy as np

    raw = scope.make_project(
        tmp_path, np.tile(scope.periodic(), (2, 1)), end=2000 + 8000 * seconds, repeats=2
    )
    path = tmp_path / "feedback.fs"
    inputs = [dict(NAME="wave", TYPE="audio"), *(dict(NAME=name, TYPE="event") for name in event_inputs)]
    meta = dict(ISFVSN="2.0", INPUTS=inputs, PASSES=passes)
    path.write_text("/*" + json.dumps(meta) + "*/\nvoid main() {" + body + "}", encoding="utf-8")
    layer = dict(
        id="effect",
        type="sonic-visualiser",
        mode="isf-audio",
        bounds=[0, 0, 128, 96],
        isf_audio=dict(trusted_shader=True, shader=dict(path=path.name, sha256=sha256(path)), **(extras or {})),
    )
    return Project(dict(raw.data, layers=[layer]), tmp_path), path


def pixel(comp, index):
    return comp.frame(index)[0].getpixel((30, 26))


def need_context():
    if os.environ.get("FRAMERUDIMENTS_REQUIRE_ISF_GL"):
        return
    gl = pytest.importorskip("moderngl")
    from framerudiments.effect_graph_gpu import GLMatteBackend

    try:
        context = GLMatteBackend._make_context(gl, None)
        context.release()
    except RuntimeError as exc:
        pytest.skip(f"OpenGL unavailable: {exc}")


@pytest.mark.isf_gl
def test_rgba_pingpong_and_order_reset_seek_repeat(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [
            dict(TARGET="remember", PERSISTENT=True, FLOAT=True, WIDTH="$WIDTH/2.0", HEIGHT="$HEIGHT/4"),
            dict(TARGET="transient"),
            {},
        ],
        """vec4 previous = IMG_THIS_NORM_PIXEL(remember);
          vec4 current = IMG_THIS_NORM_PIXEL(transient);
          vec4 created = vec4(min(0.95, previous.r + 0.08), 0.0, 0.13, 1.0);
          vec4 coloured = vec4(previous.r, previous.b * 2.0, 0.3, 1.0);
          gl_FragColor = PASSINDEX == 0 ? created : PASSINDEX == 1 ? coloured : current;
       """,
    )
    with closing(Compositor(p)) as c:
        values = [pixel(c, i) for i in range(6)]
        assert values[0] == pytest.approx((20, 66, 76), abs=1)
        assert values[5] == pytest.approx((122, 66, 76), abs=1)
        assert pixel(c, 2) == values[2]
        assert pixel(c, 5) == values[5]
        assert pixel(c, 62) == values[2]
        info = c.layers[0].isf.evidence
        assert info["passes"][0]["size"] == (64, 24)
        assert c.frame_reports()["effect"]["isf_audio"]["feedback_index"] == 2
    with closing(Compositor(p, layer_cache=False)) as fresh:
        assert pixel(fresh, 5) == values[5]


@pytest.mark.isf_gl
def test_final_named_pass_displays_and_nonpersistent_does_not_accumulate(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [dict(TARGET="transient", WIDTH="$WIDTH/2", HEIGHT="$HEIGHT/2")],
        "vec4 p = IMG_THIS_NORM_PIXEL(transient); gl_FragColor = vec4(p.r + 0.25, 0.0, 0.5, 1.0);",
    )
    with closing(Compositor(p)) as c:
        initial = pixel(c, 0)
        assert initial == pytest.approx((64, 0, 128), abs=1)
        assert pixel(c, 8) == initial
        assert pixel(c, 1) == initial


@pytest.mark.parametrize(
    ("passes", "match"),
    [
        ([{}, {}], "unique non-reserved"),
        ([dict(TARGET="wave"), {}], "non-reserved"),
        ([dict(TARGET="trail", WIDTH="$WIDTH + 4"), {}], "fixed integer"),
        ([dict(TARGET="trail", PERSISTENT=1), {}], "boolean"),
        ([dict(TARGET=f"trail{i}") for i in range(13)], "one to 12"),
        ([dict(TARGET="trail")] * 2, "unique"),
    ],
)
def test_pass_plan_is_validated_before_gl(tmp_path, passes, match):
    _, path = project(tmp_path, passes, "gl_FragColor = vec4(1.0);")
    with pytest.raises(ValueError, match=match):
        inspect_isf(path)


def test_catalogue_reports_supported_and_does_not_trust_files(tmp_path):
    path = tmp_path / "candidate.fs"
    path.write_bytes((ROOT / "examples/isf-feedback/afterglow-orbit.fs").read_bytes())
    (tmp_path / "unsupported.fs").write_text("Not ISF", encoding="utf-8")
    result = inspect_bank(tmp_path)
    assert result["total"] == 2 and result["matches"] == 1
    matched, bad = result["files"]
    assert matched["sha256"] == sha256(path) and matched["persistent"]
    assert bad["status"] == "not-supported"
    assert "never executes" in result["scope"]


def test_bundled_bank_is_native_and_supported():
    report = inspect_bank(ROOT / "examples" / "isf-bank")
    assert report["matches"] == report["total"] >= 10
    feedback = inspect_bank(ROOT / "examples" / "isf-feedback")
    assert feedback["matches"] == feedback["total"] >= 2
    assert all(row["persistent"] for row in feedback["files"])


@pytest.mark.isf_gl
def test_restores_actual_feedback_checkpoint(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [dict(TARGET="historyTex", PERSISTENT=True, FLOAT=True)],
        """
        vec4 last = IMG_THIS_NORM_PIXEL(historyTex);
        float v = 0.8 * last.r + 0.17 * (0.5 + 0.5 * sin(TIME * 12.0));
        gl_FragColor = vec4(v, last.r, 0.25, 1.0);
    """,
        seconds=3,
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        target = c.frame(123)[0].tobytes()
        later = c.frame(161)[0].tobytes()
        assert later != target and 120 in c.layers[0].isf.saved
        assert c.frame(123)[0].tobytes() == target
        assert c.frame(180)[0].tobytes() == c.frame(0)[0].tobytes()
    with closing(Compositor(p, layer_cache=False)) as fresh:
        assert fresh.frame(123)[0].tobytes() == target


@pytest.mark.parametrize(
    ("extras", "match"),
    [
        ({"events": {"notDeclared": [1]}}, "Unknown ISF events"),
        ({"controls": {"hit": True}}, "Unknown ISF controls"),
        ({"events": {"hit": True}}, "list of source frame indices"),
        ({"events": {"hit": [True]}}, "must be an integer"),
        ({"events": {"hit": [1.0]}}, "must be an integer"),
        ({"events": {"hit": [-1]}}, "must be an integer"),
        ({"events": {"hit": [60]}}, "must be an integer"),
        ({"events": {"hit": [3, 3]}}, "strictly increasing"),
        ({"events": {"hit": [4, 3]}}, "strictly increasing"),
        ({"events": {"hit": [1] * 4097}}, "at most 4096 pulses"),
    ],
)
def test_isf_event_schedule_is_bounded_before_gl(tmp_path, extras, match):
    p, _ = project(tmp_path, [{}], "gl_FragColor = vec4(1.0);", event_inputs=("hit",), extras=extras)
    with pytest.raises(ValueError, match=match):
        Compositor(p)


@pytest.mark.isf_gl
def test_source_frame_events_are_one_frame_on_all_passes_and_replay(tmp_path):
    need_context()
    p, path = project(
        tmp_path,
        [dict(TARGET="remember", PERSISTENT=True, FLOAT=True), {}],
        """
        float oldValue = IMG_THIS_NORM_PIXEL(remember).r;
        if (PASSINDEX == 0) {
            gl_FragColor = vec4(restart ? 0.25 : min(1.0, oldValue + 0.125), 0, 0, 1);
        } else {
            gl_FragColor = vec4(oldValue, mark ? 1.0 : 0.0, restart ? 1.0 : 0.0, 1.0);
        }
        """,
        event_inputs=("restart", "mark", "unscheduled"),
        extras={"events": {"restart": [0, 121], "mark": [121, 123]}},
        seconds=3,
    )
    static = inspect_bank(path.parent)["files"][0]
    assert static["event_inputs"] == ["restart", "mark", "unscheduled"]
    assert static["requires_controls"] == []
    with closing(Compositor(p, layer_cache=False)) as c:
        assert pixel(c, 0) == (64, 0, 255)
        assert pixel(c, 1) == (96, 0, 0)
        assert pixel(c, 120) == (255, 0, 0)
        assert pixel(c, 121) == (64, 255, 255)
        assert c.frame_reports()["effect"]["isf_audio"]["active_events"] == ["restart", "mark"]
        assert pixel(c, 122) == (96, 0, 0)
        assert pixel(c, 123) == (128, 255, 0)
        assert pixel(c, 145) == (255, 0, 0)
        assert 120 in c.layers[0].isf.saved
        assert pixel(c, 121) == (64, 255, 255)
        assert pixel(c, 301) == (64, 255, 255)
        assert c.layers[0].isf.evidence["event_frames"] == {"restart": [0, 121], "mark": [121, 123], "unscheduled": []}
    with closing(Compositor(p, layer_cache=False)) as c:
        assert pixel(c, 123) == (128, 255, 0)


@pytest.mark.isf_gl
def test_stateless_event_order_and_unmapped_event_defaults_false(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [{}],
        "gl_FragColor = vec4(hit ? 1.0 : 0.0, idle ? 1.0 : 0.0, 0.0, 1.0);",
        event_inputs=("hit", "idle"),
        extras={"events": {"hit": [6, 59]}},
    )
    with closing(Compositor(p, layer_cache=False)) as c:
        for frame, value in ((59, 255), (5, 0), (6, 255), (7, 0), (60, 0), (66, 255)):
            assert pixel(c, frame) == (value, 0, 0)

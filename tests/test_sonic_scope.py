"""PCM geometry, source-window placement, compositing and repeat/cold seek."""

from contextlib import closing
from hashlib import sha256

import numpy as np
import pytest

from framerudiments import Compositor, Project

sf = pytest.importorskip("soundfile")
from framerudiments.sonic_scope import PhosphorScope, coordinates  # noqa: E402


def make_project(root, channels, *, sample_rate=8000, start=2000, end=10000, repeats=1, settings=None):
    p = root / "scope.wav"
    sf.write(p, channels, 8000, subtype="FLOAT")
    ref = dict(path=p.name, sha256=sha256(p.read_bytes()).hexdigest())
    return Project(
        dict(
            schema="framerudiments.project.v1",
            width=240,
            height=180,
            fps=60,
            purpose="visualiser",
            audio=dict(
                source=ref,
                sample_rate=sample_rate,
                start_sample=start,
                end_sample=end,
                repeats=repeats,
                fade_seconds=0,
            ),
            clock=dict(bpm=120, authority="synthetic", status="synthetic"),
            background=dict(colour="#000000"),
            render_quality=dict(enabled=False),
            layers=[
                dict(
                    type="sonic-visualiser",
                    id="scope",
                    mode="phosphor-scope",
                    bounds=[20, 10, 220, 170],
                    scope=settings or {},
                )
            ],
        ),
        root,
    )


def periodic(phase=0):
    t = np.arange(16000) * (2 * np.pi * 200 / 8000)
    return (np.column_stack((np.sin(t), np.sin(t + phase))) * 0.5).astype("float32")


@pytest.mark.parametrize(("phase", "expected"), [(0, 1), (np.pi, -1), (np.pi / 2, 0)])
def test_known_phase_geometry(phase, expected):
    pcm = periodic(phase)
    assert np.corrcoef(coordinates(pcm, "stereo").T)[0, 1] == pytest.approx(expected, abs=1e-6)
    fold = coordinates(pcm, "mono-fold")
    assert np.array_equal(fold[:, 0], fold[:, 1])
    mid_side = coordinates(pcm, "mid-side")
    np.testing.assert_allclose(mid_side[:, 0] + mid_side[:, 1], pcm[:, 0], atol=1e-7)
    np.testing.assert_allclose(mid_side[:, 0] - mid_side[:, 1], pcm[:, 1], atol=1e-7)
    if expected == -1:
        assert np.max(np.abs(fold)) < 1e-6


def test_native_clip_windows_reverse_seek_and_repeats(tmp_path):
    pcm = periodic(np.pi / 2)
    project = make_project(tmp_path, pcm, repeats=2)
    with closing(Compositor(project, layer_cache=False)) as comp:
        assert comp.layers[0].scope.pcm is PhosphorScope(project, {}).pcm
        assert not comp.layers[0].scope.pcm.flags.writeable
        np.testing.assert_array_equal(comp.layers[0].scope.pcm, pcm[2000:10000])
        first = comp.frame(0)[0].tobytes()
        assert comp.frame_reports()["scope"]["scope"]["active_source_samples"] == [2000, 2000]
        after = comp.frame(19)[0].tobytes()
        assert after != first
        report = comp.frame_reports()["scope"]["scope"]
        end = 2000 + 19 * 8000 // 60
        assert report["active_source_samples"] == [end - 192, end]
        assert comp.frame(60)[0].tobytes() == first
        assert comp.frame(79)[0].tobytes() == after
        comp.frame(1)
        assert comp.frame(19)[0].tobytes() == after
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(19)[0].tobytes() == after


def test_persistence_is_only_past_samples_and_resets(tmp_path):
    pcm = np.zeros((16000, 2), dtype=np.float32)
    pcm[2480:2510] = periodic(np.pi / 2)[:30]
    project = make_project(tmp_path, pcm, repeats=2, settings={"grid": False, "persistence_ms": 150})
    with closing(Compositor(project)) as comp:
        black = comp.frame(0)[0].tobytes()
        assert comp.frame(3)[0].tobytes() == black  # just before the impulse
        assert comp.frame(9)[0].tobytes() != black  # active window has passed over it
        assert comp.frame(17)[0].tobytes() == black
        assert comp.frame(60)[0].tobytes() == black


@pytest.mark.parametrize(
    ("settings", "match"),
    [
        ({"channels": "left"}, "channels"),
        ({"window_ms": 200}, "window_ms"),
        ({"persistence_ms": -1}, "persistence_ms"),
        ({"grid": 1}, "boolean"),
        ({"gain": 13}, "gain"),
        ({"trace_width": 0}, "width"),
    ],
)
def test_bound_controls(tmp_path, settings, match):
    with pytest.raises(ValueError, match=match):
        Compositor(make_project(tmp_path, periodic(), settings=settings))


@pytest.mark.parametrize(
    ("data", "options", "match"),
    [
        (periodic()[:, 0], {}, "genuine two-channel"),
        (periodic(), {"sample_rate": 16000}, "configured sample rate"),
        (periodic(), {"end": 16001}, "exceeds the source"),
        (periodic(), {"end": 20_000_000}, "128 MiB"),
    ],
)
def test_invalid_pcm_rejected(tmp_path, data, options, match):
    with pytest.raises(ValueError, match=match):
        Compositor(make_project(tmp_path, data, **options))


def test_rejects_float_nan_pcm(tmp_path):
    pcm = periodic()
    pcm[3000, 0] = float("nan")
    with pytest.raises(ValueError, match="non-finite"):
        Compositor(make_project(tmp_path, pcm))


@pytest.mark.parametrize(("phase", "shape"), [(0, "ascending"), (np.pi, "descending"), (np.pi / 2, "round")])
def test_native_rendered_pixel_axes_match_known_phase(tmp_path, phase, shape):
    project = make_project(tmp_path, periodic(phase), settings={"grid": False, "persistence_ms": 0})
    with closing(Compositor(project)) as comp:
        im = np.asarray(comp.frame(20)[0].convert("RGB"))
    ys, xs = np.where(im[:, :, 1] > 175)
    assert len(xs) > 24
    correlation = float(np.corrcoef(xs, ys)[0, 1])  # image Y is down
    if shape == "round":
        assert abs(correlation) < 0.1
        assert 0.93 < np.ptp(xs) / np.ptp(ys) < 1.07
    else:
        assert correlation == pytest.approx(-1 if shape == "ascending" else 1, abs=0.005)

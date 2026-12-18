"""Default locked zoom keeps exact parents, full coverage and frame cadence."""

from contextlib import closing
from importlib.util import find_spec
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_integration import evaluate_effect_graph
from framerudiments.raster_detail import RasterMovesSession, validate_detail
from framerudiments.raster_locked_zoom import FullScreenCadence, exact_strategy
from framerudiments.raster_parent_exact import exact_parent_detail


@pytest.mark.parametrize("factor", [2, 3, 4])
@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_exact_projection_preserves_all_parent_channels(factor, mode):
    rng = np.random.default_rng(271)
    p = Image.fromarray(rng.integers(0, 256, (23, 37, len(mode)), dtype=np.uint8))
    size = tuple(n * factor for n in p.size)
    baseline = p.resize(size, Image.Resampling.BICUBIC)
    candidate = Image.fromarray(rng.integers(0, 256, (size[1], size[0], len(mode)), dtype=np.uint8))
    out = exact_parent_detail(p, baseline, candidate)
    assert out.size == size
    totals = np.asarray(out).reshape(p.height, factor, p.width, factor, len(mode)).sum(axis=(1, 3))
    assert np.array_equal(totals, np.asarray(p, dtype=np.uint32) * factor**2)
    assert out.tobytes() != exact_parent_detail(p, baseline, baseline).tobytes()


def test_exact_cadence_matches_next_first_coverage_and_is_seek_safe():
    poses = [2 ** (frame / 16) for frame in range(75)]
    t = FullScreenCadence(2, 2, len(poses) - 1)

    def at(n):
        return t.sample(n, poses.__getitem__)

    assert at(47) == (2, 1, 16)
    assert at(32) == (2, 0, 16)
    assert 0.9 < at(40)[1] < 0.92
    assert at(48) == (3, 0, 16)
    assert at(63) == (3, 1, 16)
    assert at(74) == (4, 1, 11)
    assert at(14)[0] == 0
    assert at(40)[1] == FullScreenCadence(2, 2, len(poses) - 1).sample(40, poses.__getitem__)[1]


def test_backward_zoom_cannot_draw_a_too_small_new_layer():
    poses = [1, 2, 4, 5, 2.8, 1.3]
    t = FullScreenCadence(2, 2, len(poses) - 1)
    assert t.sample(4, poses.__getitem__) == (1, 1, 1)
    assert t.sample(5, poses.__getitem__) == (0, 1, 1)


def spec(detail=None, **cam):
    return {
        "nodes": [
            {"id": "frame", "type": "source"},
            dict(id="camera", type="viewport_camera", inputs=["frame"], rastermoves_zoom=detail or {}, **cam),
        ],
        "output": "camera",
    }


def test_legacy_cadence_keeps_uncropped_prepass_and_exact_child_sizes(monkeypatch):
    rng = np.random.default_rng(281)
    frame = Image.fromarray(rng.integers(20, 230, (24, 40, 4), dtype=np.uint8))
    calls = []

    def engine(self, parent, _mask=None, *, refine=True, full_frame=False, exact_gain=None, coordinates=None):
        calls.append((parent.copy(), refine, full_frame, exact_gain, dict(self.config)))
        self.generated_tiles += 1
        base = parent.resize((parent.width * 2, parent.height * 2), Image.Resampling.BICUBIC)
        if full_frame:
            assert exact_gain is None
            return base
        candidate = Image.fromarray(rng.integers(10, 245, (base.height, base.width, 4), dtype=np.uint8))
        return exact_parent_detail(parent, base, candidate, gain=exact_gain)

    monkeypatch.setattr(RasterMovesSession, "tile", engine)
    opts = {"lod_reveal": "cadence",
            "refinement": {"refiner": "sd15-tile", "options": {"prompt": "engraved texture"}}}
    row = spec(opts, field_camera_anchor=[-0.12, 0.18])
    row["nodes"][1]["field_camera_timeline"] = dict(
        clock="output_seconds", easing="linear", keyframes=[dict(at=0, zoom=1), dict(at=64 / 30, zoom=16)]
    )

    def context(n):
        return SimpleNamespace(frame=n, output_seconds=n / 30)

    def render(g, n):
        return evaluate_effect_graph(
            g, None, context(n), frame, {}, context_at=context, sampled_frame_count=65
        )

    with closing(EffectGraph(row)) as g:
        at_zero = render(g, 0)
        assert at_zero.tobytes() == frame.tobytes()
        assert len(calls) == 1
        assert calls[0][0].tobytes() == frame.tobytes()
        assert calls[0][1:4] == (False, True, None)
        before = render(g, 15)
        assert len(calls) == 1
        assert before.size == frame.size
        at_threshold = render(g, 16)
        assert len(calls) == 2 and calls[1][0].size == frame.size
        assert calls[1][1:4] == (True, False, 1.35)
        assert calls[1][4]["refinement"]["options"]["prompt_strength"] == 0.5
        report = g.rastermoves_reports()["camera"]
        assert report["strategy"] == "exact"
        assert report["visible_depth_opacity"] == {1: 0}
        assert report["lod_blend_frames"] == 16
        assert report["generated_depth_size"] == report["whole_frame_size"] == [80, 48]
        assert at_threshold.size == frame.size
        later = render(g, 31)
        assert g.rastermoves_reports()["camera"]["visible_depth_opacity"] == {1: 1}
        render(g, 36)
        assert len(calls) == 3
        assert render(g, 31).tobytes() == later.tobytes()


def test_legacy_selection_keeps_pan_and_fractional_zoom_options():
    source = Image.new("RGBA", (24, 16))
    row = {"rastermoves_zoom": {}}
    assert exact_strategy(source, source.size, row, row)
    for config in (
        {"strategy": "tiled"},
        {"depth_step": 1.5},
        {"lod_region_pixels": 512},
        {"lod_composite": "overlay", "lod_feedback_mode": "full"},
    ):
        row = {"rastermoves_zoom": config}
        assert not exact_strategy(source, source.size, row, row)
    moving = {"rastermoves_zoom": {}, "field_camera_pan": [0.1, 0]}
    assert not exact_strategy(source, source.size, moving, moving)
    moving["rastermoves_zoom"]["strategy"] = "exact"
    with pytest.raises(ValueError, match="locked camera"):
        exact_strategy(source, source.size, moving, moving)
    with pytest.raises(ValueError, match="strategy"):
        validate_detail({"strategy": "invalid"})


@pytest.mark.live_raster_weights
def test_real_rastermoves_exact_default_if_span_weights_available(monkeypatch):
    import os

    model = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not model:
        pytest.skip("optional native backend")
    pytest.importorskip("onnxruntime")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    config = dict(
        lod_depth_count=2,
        session=dict(
            model="4x-SPANkendata", model_file=model, backend="onnx", device="cpu", strict_checksums=True
        )
    )
    src = Image.new("RGBA", (32, 24), "#8f385e")
    with closing(EffectGraph(spec(config, field_camera_zoom=3.0))) as g:
        im = g.render({"frame": src})
        assert im.size == src.size
        report = g.rastermoves_reports()["camera"]
        assert report["model_calls"] == 2 and report["strategy"] == "exact"
        if find_spec("cv2") is not None:
            assert report["lod_reveal"] == "integrated"
        assert report["upscale"]["native_scale"] == 4
        assert report["parent_recovery"] == "exact area"

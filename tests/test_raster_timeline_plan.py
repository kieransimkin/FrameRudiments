from contextlib import closing
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.fractal_camera import CameraTimeline, render_viewport_camera
from framerudiments.raster_detail import DetailPyramid, RasterMovesSession
from framerudiments.raster_lod_fade import depth_for_zoom
from framerudiments.raster_timeline_plan import compile_timeline_depth_plan
from framerudiments.timeline import BeatClock


def camera(rows, **options):
    return {
        "field_camera_timeline": {"clock": "output_seconds", "easing": "linear", "keyframes": rows, **options}
    }


ROWS = [
    {"at": 0, "zoom": 1, "center": [0.5, 0.5]},
    {"at": 2, "zoom": 8},
    {"at": 3, "center": [0.28, 0.36]},
    {"at": 4, "zoom": 32},
    {"at": 5, "center": [0.75, 0.36]},
    {"at": 7, "center": [0.75, 0.7]},
]


def test_independent_center_and_zoom_tracks_and_default_pose():
    t = CameraTimeline(camera(ROWS))
    assert t.path_at(3)[0] == (0.28, 0.36)
    assert t.path_at(3)[1] == pytest.approx(16)
    assert t.path_at(4)[0] == pytest.approx((0.515, 0.36))
    first = t.values(None)
    assert first["field_camera_pan.x"] == 0 and first["field_camera_zoom"] == 1
    assert t.values(SimpleNamespace(output_seconds=5))["field_camera_pan.x"] == 0.25
    assert t.values(SimpleNamespace(output_seconds=5))["field_camera_anchor.x"] == 0


def test_absolute_center_ignores_legacy_anchor_and_survives_ping_pong():
    t = CameraTimeline({**camera(ROWS, mode="ping_pong"), "field_camera_anchor": [0.4, -0.3]})
    a = t.values(SimpleNamespace(output_seconds=5))
    b = t.values(SimpleNamespace(output_seconds=9))
    assert a == b and a["field_camera_pan.x"] == 0.25 and a["field_camera_anchor.x"] == 0


def test_mixed_center_and_relative_pan_is_not_ambiguous():
    with pytest.raises(ValueError, match="cannot be mixed"):
        CameraTimeline(camera([{"at": 0, "pan": [0.1, 0]}, {"at": 1, "center": [0.7, 0.4]}]))


def test_center_at_native_moves_to_the_exact_source_coordinate():
    pic = Image.fromarray(np.tile(np.arange(64, dtype=np.uint8), (64, 1))).convert("RGBA")
    t = CameraTimeline(
        camera([{"at": 0, "center": [0.25, 0.5], "zoom": 2}, {"at": 1, "center": [0.75, 0.5]}])
    )
    pan, z = t._pose_at(0)
    out, _ = render_viewport_camera(pic, {"field_camera_pan": pan, "field_camera_zoom": z})
    assert out.getpixel((32, 32))[0] == 16


def test_every_camera_view_fits_planned_level_including_subframes_and_fade_layers():
    t = CameraTimeline(camera(ROWS))
    src = (713, 415)
    view = (112, 72)
    native = max(src[0] / view[0], src[1] / view[1])
    plan = compile_timeline_depth_plan(t, src, view, native, 1.5, all_coarser=True)
    regions = dict(plan.boxes_by_depth)
    for now in np.linspace(0, 7, 803):
        p, z = t.path_at(now)
        depth = depth_for_zoom(z, native, 1.5)
        x, y = p[0] * src[0], p[1] * src[1]
        w, h = view[0] * native / (2 * z), view[1] * native / (2 * z)
        rect = (max(0, x - w), max(0, y - h), min(src[0], x + w), min(src[1], y + h))
        for i in range(1, depth + 1):
            assert any(
                b[0] <= rect[0] and b[1] <= rect[1] and b[2] >= rect[2] and b[3] >= rect[3]
                for b in regions[i]
            ), (now, z, i, rect)


def test_step_does_not_allocate_across_the_gap_or_unused_zoom_octaves():
    t = CameraTimeline(
        camera(
            [
                {"at": 0, "center": [0.2, 0.2], "zoom": 2, "easing": "step"},
                {"at": 1, "center": [0.8, 0.8], "zoom": 32, "easing": "step"},
                {"at": 2, "center": [0.75, 0.75], "zoom": 32},
            ]
        )
    )
    p = compile_timeline_depth_plan(t, (100, 100), (100, 100), 1, 2)
    assert set(dict(p.boxes_by_depth)) == {1, 4, 5}
    assert all(box[0] > 60 and box[1] > 60 for box in dict(p.boxes_by_depth)[5])


def test_long_diagonal_keeps_regions_separate_not_an_entire_bounding_rectangle():
    t = CameraTimeline(
        camera(
            [
                {"at": 0, "center": [0.1, 0.1], "zoom": 16},
                {"at": 2, "center": [0.9, 0.9]},
            ]
        )
    )
    p = compile_timeline_depth_plan(t, (100, 100), (100, 100), 1, 2)
    rects = dict(p.boxes_by_depth)[4]
    assert not any(x0 < 20 < x1 and y0 < 80 < y1 for x0, y0, x1, y1 in rects)
    assert any(x0 <= 50 <= x1 and y0 <= 50 <= y1 for x0, y0, x1, y1 in rects)


def _graph(detail):
    return {
        "nodes": [
            {"id": "art", "type": "source"},
            {
                "id": "camera",
                "type": "viewport_camera",
                "inputs": ["art"],
                "rastermoves_zoom": detail,
                **camera(ROWS),
            },
        ],
        "output": "camera",
    }


def test_graph_prebuilds_the_planned_tiles_once_and_seeks_in_any_order(monkeypatch):
    def fast_tile(self, parent, mask=None, **kwargs):
        self.generated_tiles += 1
        return parent.resize((parent.width * 2, parent.height * 2), Image.Resampling.BICUBIC)

    monkeypatch.setattr(RasterMovesSession, "tile", fast_tile)
    rng = np.random.default_rng(22)
    frame = Image.fromarray(rng.integers(0, 255, (32, 32, 3), dtype=np.uint8)).convert("RGBA")
    with closing(
        EffectGraph(
            _graph({"lod_prebuild": True, "tile_size": 64, "cache_tiles": 2, "lod_feedback_mode": "full"})
        )
    ) as graph:

        def at(t):
            return graph.render({"art": frame}, context=SimpleNamespace(output_seconds=t))

        assert at(0).tobytes() == frame.tobytes()
        first = graph.rastermoves_reports()["camera"]
        assert first["strategy"] == "timeline" and set(first["timeline_depth_coverage"]) == {1, 2, 3, 4, 5}
        assert first["timeline_prebuilt_tiles"] == first["model_calls"] > 2
        end = at(7)
        assert end.getchannel("A").getextrema() == (255, 255)
        at(4.3)
        assert at(7).tobytes() == end.tobytes()
        assert graph.rastermoves_reports()["camera"]["model_calls"] == 0


def test_planned_geometry_is_not_overridden_by_a_separate_motion():
    with closing(EffectGraph(_graph({}))) as graph:
        with pytest.raises(ValueError, match="authored keyframes"):
            graph.render(
                {"art": Image.new("RGBA", (8, 8))}, parameter_values={("camera", "field_camera_pan.x"): 0.3}
            )


def test_native_camera_motion_follows_saved_beat_grid_and_continuous_clock(monkeypatch):
    def fast_tile(self, parent, mask=None, **kwargs):
        self.generated_tiles += 1
        return parent.resize((parent.width * 2, parent.height * 2), Image.Resampling.BICUBIC)

    monkeypatch.setattr(RasterMovesSession, "tile", fast_tile)
    spec = _graph({"lod_prebuild": True, "tile_size": 64})
    spec["nodes"][1].update(camera(
        [{"at": 0, "center": [.5, .5], "zoom": 4}, {"at": 4, "zoom": 4}],
        clock="source_beat",
        motions=[
            {"target": "pan_x", "amount": .2, "motion": {"pattern": "sway"}},
            {"target": "zoom", "amount": .5, "axis": "y", "clock": "beat",
             "motion": {"pattern": "beat_four_floor_bounce"}},
        ],
    ))
    source = Image.fromarray(np.tile(np.arange(64, dtype=np.uint8) * 4, (64, 1))).convert("RGBA")
    clock = BeatClock(beats=[.25, .75, 1.5, 2.])
    with closing(EffectGraph(spec)) as graph:
        timeline = graph.raster_camera_timelines["camera"]

        def context(seconds, elapsed_beats=0):
            beat = clock.beat_at(seconds)
            return SimpleNamespace(source_beat=beat, beat=beat + elapsed_beats)

        downbeat = context(.25)
        offbeat = context(.5)
        assert timeline.values(downbeat)["field_camera_zoom"] == pytest.approx(4 * 2 ** .275)
        assert timeline.values(offbeat)["field_camera_zoom"] == 4
        assert timeline.values(offbeat)["field_camera_pan.x"] == pytest.approx(.2 / 4)
        # The next beat is longer, but the same source-beat fraction
        # produces the opposite sway. Continuous zoom can advance separately.
        assert timeline.values(context(1.125))["field_camera_pan.x"] == pytest.approx(-.2 / 4)
        repeated = timeline.values(context(.5, elapsed_beats=.5))
        assert repeated["field_camera_pan.x"] == pytest.approx(.2 / 4)
        assert repeated["field_camera_zoom"] == pytest.approx(4 * 2 ** .275)

        first = graph.render({"art": source}, context=downbeat)
        later = graph.render({"art": source}, context=offbeat)
        assert later.getpixel((32, 32))[0] > first.getpixel((32, 32))[0]
        assert graph.render({"art": source}, context=downbeat).tobytes() == first.tobytes()
        report = graph.rastermoves_reports()["camera"]
        assert 3 in report["timeline_depth_coverage"]
        assert report["model_calls"] == 0


def test_modulated_depth_plan_contains_interpolated_pan_and_zoom():
    timeline = CameraTimeline({
        **camera(ROWS, motions=[
            {"target": "pan_x", "amount": -.2, "motion": {"pattern": "sway", "rate": 1.7}},
            {"target": "pan_y", "axis": "y", "amount": .1, "motion": {"pattern": "bounce"}},
            {"target": "zoom", "amount": .4, "motion": {"pattern": "sway", "phase_beats": .2}},
        ]),
        "rastermoves_zoom": {},
    })
    size = (128, 128)
    plan = compile_timeline_depth_plan(timeline, size, size, 1, 2)
    regions = dict(plan.boxes_by_depth)
    for frame in range(420):
        ctx = SimpleNamespace(output_seconds=frame / 60, source_beat=frame / 31)
        values = timeline.values(ctx)
        z = values["field_camera_zoom"]
        x = (.5 + values["field_camera_pan.x"]) * 128
        y = (.5 + values["field_camera_pan.y"]) * 128
        r = 64 / z
        level = depth_for_zoom(z, 1, 2)
        if level:
            assert any(x0 <= max(0, x-r) and y0 <= max(0, y-r)
                       and x1 >= min(128, x+r) and y1 >= min(128, y+r)
                       for x0, y0, x1, y1 in regions[level])


def test_parent_region_calculation_used_by_plan_includes_overlap_and_halo():
    p = DetailPyramid(
        Image.new("RGBA", (40, 32)), {"tile_size": 64, "context_pad": 11, "seam_blend": 8}, None, {}, "test"
    )
    assert p.parent_box(2, 1, 1) == (17, 17, 79, 64)
    assert set(p.region_tiles(2, (64, 64, 70, 74))) == {(2, 0, 0), (2, 1, 0), (2, 0, 1), (2, 1, 1)}


def test_tile_stages_inherit_unblended_parent_and_per_depth_prompt(monkeypatch):
    calls = []

    def stage(engine, parent, cfg, options, mask, coords, *, gain):
        calls.append((parent.getpixel((0, 0))[0], dict(options), coords))
        engine.generated_tiles += 1
        return Image.new(
            "RGBA", (2 * parent.width, 2 * parent.height), (parent.getpixel((0, 0))[0] + 20, 0, 0, 255)
        )

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", stage)
    spec = _graph(
        {
            "tile_size": 64,
            "lod_prebuild": True,
            "seed_scope": "spatial",
            "lod_depth_settings": {
                "1": {"structure_prompt": "shape", "seed": 35},
                "2": {"detail_prompt": "grain", "detail_strength": 0.6},
            },
        }
    )
    spec["nodes"][1].update(camera([{"at": 0, "center": [0.5, 0.5], "zoom": 1}, {"at": 2, "zoom": 4}]))
    with closing(EffectGraph(spec)) as graph:
        source = Image.new("RGBA", (16, 16), (0, 0, 0, 255))
        assert graph.render({"art": source}).tobytes() == source.tobytes()
        assert calls[0][0] == 0 and calls[0][1]["structure_prompt"] == "shape"
        assert calls[0][1]["seed"] == 35 and calls[0][2] is None
        assert calls[1][0] == 20 and calls[1][1]["detail_prompt"] == "grain"
        assert calls[1][1]["detail_strength"] == 0.6 and calls[1][2] == (2, 0, 0)
        assert len(calls) == 2


@pytest.mark.live_raster_weights
def test_keyframed_pan_and_zoom_with_native_span(monkeypatch):
    import os

    model = os.environ.get("FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL")
    if not model:
        pytest.skip("optional pinned SPAN weights")
    pytest.importorskip("onnxruntime")
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    spec = _graph(
        {
            "lod_prebuild": True,
            "tile_size": 64,
            "session": {
                "model": "4x-SPANkendata",
                "model_file": model,
                "backend": "onnx",
                "device": "cpu",
                "strict_checksums": True,
            },
            "upscale": {"tile": 0, "force_tiling": False},
        }
    )
    spec["nodes"][1].update(
        camera(
            [
                {"at": 0, "center": [0.5, 0.5], "zoom": 1},
                {"at": 1, "zoom": 4},
                {"at": 1.3, "center": [0.5, 0.5]},
                {"at": 2, "center": [0.25, 0.5], "zoom": 4},
                {"at": 3, "center": [0.25, 0.75]},
                {"at": 4, "zoom": 2},
            ]
        )
    )
    rng = np.random.default_rng(314)
    frame = Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype=np.uint8)).convert("RGBA")
    with closing(EffectGraph(spec)) as graph:

        def at(seconds):
            return graph.render({"art": frame}, context=SimpleNamespace(output_seconds=seconds))

        assert at(0).tobytes() == frame.tobytes()
        report = graph.rastermoves_reports()["camera"]
        assert report["timeline_prebuilt_tiles"] == report["model_calls"] > 1
        assert report["upscale"]["publisher_verified"]
        end_zoom, left, down = at(1.3), at(2), at(3)
        assert len({pic.tobytes() for pic in (end_zoom, left, down)}) == 3
        assert all(pic.getchannel("A").getextrema() == (255, 255) for pic in (end_zoom, left, down))
        at(4)
        assert at(1.3).tobytes() == end_zoom.tobytes()
        assert graph.rastermoves_reports()["camera"]["model_calls"] == 0

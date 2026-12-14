"""Project, seek, and temporal-sampling coverage for RasterMoves depth reveals."""
from contextlib import closing
from types import SimpleNamespace

from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_integration import evaluate_effect_graph
from framerudiments.raster_lod_fade import blend_depth_views, frame_depth_weights
from test_raster_detail_motion import engine, graph, project

__all__ = ["engine", "project"]


def at_frame(n):
    return SimpleNamespace(frame=n, output_seconds=n / 60)


def scene_graph(opts):
    spec = graph(opts, zoom=1)
    spec["nodes"][1]["field_camera_timeline"] = dict(
        clock="output_seconds", keyframes=[dict(at=0, zoom=1), dict(at=1 / 60, zoom=1.7)]
    )
    return spec


def test_four_frame_step_reaches_full_on_fourth_and_fast_zoom_overlaps_depths():
    assert frame_depth_weights(2, 1, 4, [1, 1, 1]) == {0: .84375, 1: .15625}
    assert frame_depth_weights(2, 1, 4, [2, 1, 1]) == {0: .5, 1: .5}
    assert frame_depth_weights(2, 1, 4, [2, 2, 1]) == {0: .15625, 1: .84375}
    assert frame_depth_weights(2, 1, 4, [2, 2, 2]) == {1: 1}
    assert frame_depth_weights(14, 1, 4, [6, 3, 1]) == {0: .15625, 2: .34375, 3: .34375, 4: .15625}
    assert frame_depth_weights(1.8, 1, 4, [18, 12, 10]) == {1: 1}


def test_alpha_and_color_mix_in_premultiplied_space():
    layers = [Image.new("RGBA", (2, 2), (255, 0, 0, 0)),
              Image.new("RGBA", (2, 2), (0, 255, 0, 255))]
    assert blend_depth_views({0: .5, 1: .5}, layers.__getitem__).getpixel((0, 0)) == (0, 255, 0, 128)


def test_fade_uses_encoded_frames_even_with_subframes_and_is_seek_safe(engine):
    canvas = Image.new("RGBA", (64, 64), "navy")

    def at_120(n):
        return SimpleNamespace(frame=n, output_seconds=n / 120)

    with closing(EffectGraph(scene_graph({}), lod_blend_frames=4)) as g:
        assert evaluate_effect_graph(g, None, at_frame(0), canvas, {}, context_at=at_frame).tobytes() == canvas.tobytes()
        assert not engine and not g.rastermoves_reports()
        images = {}
        for f, weights in [(3, {0: .15625, 1: .84375}), (1, {0: .84375, 1: .15625}), (4, {1: 1}), (2, {0: .5, 1: .5})]:
            images[f] = evaluate_effect_graph(g, None, at_frame(f), canvas, {}, context_at=at_frame).tobytes()
            assert g.rastermoves_reports()["cam"]["visible_depth_weights"] == weights
        assert len(set(images.values())) == 4
        r = evaluate_effect_graph(g, None, at_frame(3), canvas, {}, context_at=at_frame)
        assert r.tobytes() == images[3]
        r = evaluate_effect_graph(g, None, at_120(6), canvas, {}, context_at=at_120, encoded_frame_stride=2)
        assert r.tobytes() == images[3]


def test_project_default_and_override_are_wired_into_compositor(project, engine):
    data = dict(project.data, effect_graph=scene_graph({}), rastermoves_lod_blend_frames=4)
    with closing(Compositor(Project(data, project.base))) as comp:
        comp.frame(1, apply_quality=False)
        assert comp.effect_graph.rastermoves_reports()["cam"]["lod_blend_frames"] == 4
    data["effect_graph"] = scene_graph(dict(lod_blend_frames=1))
    with closing(Compositor(Project(data, project.base))) as comp:
        comp.frame(1, apply_quality=False)
        assert comp.effect_graph.rastermoves_reports()["cam"]["visible_depth_weights"] == {1: 1}


def test_no_missing_history_is_silently_accepted_for_direct_graph_caller(engine):
    with closing(EffectGraph(scene_graph(dict(lod_blend_frames=5)))) as g:
        with pytest.raises(ValueError, match="requires a frame history"):
            g.render({"frame": Image.new("RGBA", (64, 64))}, context=at_frame(2))
        assert not engine


def test_bitmap_camera_uses_its_source_pixel_cutoff(tmp_path, engine):
    from test_bitmap_camera import make_pyramid

    make_pyramid(tmp_path, size=(96, 96))
    spec = scene_graph(dict(lod_blend_frames=4))
    cam = spec["nodes"][1]
    cam.update(type="bitmap_camera", bitmap_manifest="mosaic.dzi")
    cam["field_camera_timeline"]["keyframes"][-1]["zoom"] = 1.6
    with closing(EffectGraph(spec, asset_base=tmp_path)) as g:
        canvas = Image.new("RGBA", (64, 64))
        evaluate_effect_graph(g, None, at_frame(1), canvas, {}, context_at=at_frame)
        assert g.rastermoves_reports()["cam"]["visible_depth_weights"] == {0: .84375, 1: .15625}


def test_each_depth_uses_the_previous_visible_mix_even_when_another_fade_is_incomplete(monkeypatch):
    from framerudiments.raster_detail import RasterMovesSession

    trace = []

    def tile(self, image, source_mask, *, coordinates):
        depth, _, _ = coordinates
        trace.append((depth, image.getpixel((image.width // 2, image.height // 2))[0]))
        self.generated_tiles += 1
        return Image.new("RGBA", (image.width * 2, image.height * 2), (depth * 70, 0, 0, 255))

    monkeypatch.setattr(RasterMovesSession, "tile", tile)
    spec = graph(dict(lod_blend_frames=4, seed_scope="spatial"), zoom=1)
    spec["nodes"][1]["field_camera_timeline"] = dict(
        clock="output_seconds",
        keyframes=[dict(at=n/60, zoom=z) for n, z in enumerate((1, 1.8, 3.5, 7.5, 7.5, 7.5))],
    )
    canvas = Image.new("RGBA", (32, 32), "black")

    def render(g, n):
        return evaluate_effect_graph(g, None, at_frame(n), canvas, {}, context_at=at_frame)

    with closing(EffectGraph(spec)) as g, closing(EffectGraph(spec)) as cold:
        for n in range(6):
            warm = render(g, n)
        assert trace
        # At frame 1 depth 1 has only 15.625% influence. Actual RGB inputs
        # to level 2 must see 11, not the unfaded 70.
        assert all(a == 11 for d, a in trace if d == 2)
        # At frame 2 both earlier reveals overlap: 0*.5 + 70*.34375 + 140*.15625.
        assert all(a == 46 for d, a in trace if d == 3)
        assert {d for d, _ in trace} == {1, 2, 3}
        report = g.rastermoves_reports()["cam"]
        assert report["lod_feedback_depth_weights"] == {
            1: {0: 1.0}, 2: {0: .84375, 1: .15625}, 3: {0: .5, 1: .34375, 2: .15625},
        }
        assert render(cold, 5).tobytes() == warm.tobytes()
        assert cold.rastermoves_reports()["cam"]["lod_feedback_depth_weights"] == report["lod_feedback_depth_weights"]
        assert render(cold, 2).tobytes() == render(g, 2).tobytes()


def test_regional_depth_starts_as_small_patch_then_overlapping_fades_feed_next_depth(monkeypatch):
    from framerudiments.raster_detail import RasterMovesSession

    inputs = []
    def tile(self, image, source_mask, *, coordinates):
        depth, _, _ = coordinates
        if depth == 2:
            inputs.append(image.getchannel("R").getextrema())
        self.generated_tiles += 1
        return Image.new("RGBA", (image.width * 2, image.height * 2), (depth * 90, 0, 0, 255))

    monkeypatch.setattr(RasterMovesSession, "tile", tile)
    opts = dict(lod_blend_frames=4, lod_region_pixels=64, tile_size=64, seed_scope="spatial")
    spec = graph(opts, zoom=1)
    spec["nodes"][1]["field_camera_timeline"] = dict(
        clock="output_seconds",
        keyframes=[dict(at=n/60, zoom=z) for n, z in enumerate((1, 1.05, 1.3, 1.75, 1.75, 2.0, 2.1))],
    )
    canvas = Image.new("RGBA", (64, 64), "black")
    def render(g, n):
        return evaluate_effect_graph(g, None, at_frame(n), canvas, {}, context_at=at_frame)

    with closing(EffectGraph(spec)) as g, closing(EffectGraph(spec)) as cold:
        assert render(g, 0).tobytes() == canvas.tobytes()
        assert not g.rastermoves_reports()
        first = render(g, 1)
        assert first.getpixel((0, 0)) == (0, 0, 0, 255)
        assert first.getpixel((32, 32))[0] == 14  # new square is ~52.5% of the view width
        assert g.rastermoves_reports()["cam"]["visible_depth_opacity"] == {1: .15625}
        before = render(g, 2)
        assert before.getpixel((32, 32))[0] == 45
        next_patch = render(g, 3)
        assert next_patch.getpixel((32, 32))[0] > before.getpixel((32, 32))[0]
        report = g.rastermoves_reports()["cam"]
        assert report["visible_depth_opacity"] == {1: .84375, 2: .15625}
        assert report["lod_feedback_depth_weights"][2] == {1: .5}
        assert inputs and max(mx for _, mx in inputs) == 45  # render saw 50% of 90, not unfaded 90
        assert render(cold, 3).tobytes() == next_patch.tobytes()
        assert render(cold, 1).tobytes() == first.tobytes()

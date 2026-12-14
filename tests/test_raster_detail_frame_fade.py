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

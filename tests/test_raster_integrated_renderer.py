"""Exercise integrated zoom through the native viewport, including the old display mode."""

from contextlib import closing
from types import SimpleNamespace
import sys

import numpy as np
from PIL import Image
import pytest

from framerudiments.effect_graph import EffectGraph
from framerudiments.raster_detail import validate_detail
from framerudiments.raster_pan_atlas import AtlasCompositor, viewport


def scene(config, *, timeline=False):
    camera = dict(id="zoom", type="viewport_camera", inputs=["src"], rastermoves_zoom=config,
                  field_camera_zoom=3, field_camera_anchor=[-.25, .28])
    if timeline:
        camera["field_camera_timeline"] = {
            "clock": "output_seconds", "keyframes": [
                {"at": i, "zoom": z} for i, z in enumerate((1, 4, 4, 16, 4, 4, 16, 4))
            ],
        }
    return {"nodes": [{"id": "src", "type": "source"}, camera], "output": "zoom"}


@pytest.fixture
def levels(monkeypatch):
    calls = []

    def generate(engine, parent, cfg, settings, mask, coordinates, *, gain):
        tone = {"amber": 180, "jade": 30}.get(settings.get("detail_prompt"), 80)
        alpha = parent.getpixel((0, 0))[3]
        size = tuple(d * cfg["upscale"]["scale"] for d in parent.size)
        image = Image.new("RGBA", size, (tone, 255 - tone, (len(calls) + 1) * 20, alpha))
        calls.append(image)
        return image

    monkeypatch.setattr("framerudiments.raster_detail.make_zoom_depth", generate)
    return calls


def render(graph, t=0, alpha=255):
    frame = Image.new("RGBA", (80, 48), (22, 140, 29, alpha))
    return graph.render({"src": frame}, context=SimpleNamespace(output_seconds=t))


def test_default_renderer_matches_native_atlas_and_reuses_display_pixels(levels, monkeypatch):
    pytest.importorskip("cv2")
    config = {"lod_depth_count": 4}
    with closing(EffectGraph(scene(config))) as graph:
        output = render(graph)
        report = graph.rastermoves_reports()["zoom"]
        assert report["lod_reveal"] == "integrated"
        assert len(levels) == 4
        anchor = .25, .78
        atlas = AtlasCompositor.integrated_zoom([im.convert("RGB") for im in levels], anchor)
        center = tuple(c + (.5 - c) / 3 for c in anchor)
        view = atlas.draw(viewport(center, 3), output.size, 3, lambda: pytest.fail("missing root"))
        np.testing.assert_array_equal(np.array(output)[:, :, :3], np.rint(view))
        assert output.getchannel("A").getextrema() == (255, 255)
        assert report["visible_depth_opacity"] == dict(enumerate(atlas.depth_opacities(3).values()))
        with monkeypatch.context() as patch:
            patch.setattr("framerudiments.raster_integrated_zoom.locked_atlas", lambda *_: pytest.fail("rebuilt"))
            assert render(graph).tobytes() == output.tobytes()
    for mode in ("coverage", "integrated"):
        levels.clear()
        with closing(EffectGraph(scene(dict(config, lod_reveal=mode)))) as graph:
            image = render(graph)
            selected = graph.rastermoves_reports()["zoom"]
            assert selected["lod_reveal"] == mode
            assert selected["stack_sha256"] == report["stack_sha256"]
            assert (image.tobytes() == output.tobytes()) == (mode == "integrated")


def test_model_changes_and_backward_seeks_share_the_same_visible_prefix(levels):
    pytest.importorskip("cv2")
    detail = {"refinement": {"refiner": "example", "options": {"prompt": "glass"}},
              "depth_tree": {"clock": "output_seconds", "keyframes": [
                  {"at": at, "set": {"refinement": {"options": {"prompt": word}}}}
                  for at, word in ((1.5, "amber"), (4.5, "jade"))
              ]}}
    with closing(EffectGraph(scene(detail, timeline=True))) as graph:
        prefix = render(graph, 1).tobytes()
        assert graph.rastermoves_reports()["zoom"]["lod_reveal"] == "integrated"
        for t in (1.5, 2, 4, 4.5, 5, 7):
            assert render(graph, t).tobytes() == prefix
        jade = render(graph, 6)
        amber = render(graph, 3)
        assert jade.getpixel((20, 37))[0] == 30
        assert amber.getpixel((20, 37))[0] == 180
        assert render(graph, 6).tobytes() == jade.tobytes()
        assert render(graph, 1.25).tobytes() == prefix


def test_alpha_and_missing_optional_dependency_keep_the_old_path(levels, monkeypatch):
    for alpha in (120, 255):
        if alpha == 255:
            monkeypatch.setitem(sys.modules, "cv2", None)
        with closing(EffectGraph(scene({"lod_depth_count": 3}))) as graph:
            image = render(graph, alpha=alpha)
            receipt = graph.rastermoves_reports()["zoom"]
            assert receipt["lod_reveal"] == "coverage"
            assert receipt["lod_reveal_fallback"]
            assert image.getchannel("A").getextrema() == (alpha, alpha)
        with closing(EffectGraph(scene({"lod_depth_count": 3, "lod_reveal": "integrated"}))) as graph:
            with pytest.raises(ValueError, match="integrated reveal unavailable"):
                render(graph, alpha=alpha)


@pytest.mark.parametrize("config", [{}, {"lod_depth_count": 1}, {"lod_first_zoom": 1.5, "lod_depth_count": 3}])
def test_unplanned_or_incompatible_geometry_keeps_area_coverage(config, levels):
    with closing(EffectGraph(scene(config))) as graph:
        render(graph)
        assert graph.rastermoves_reports()["zoom"]["lod_reveal"] == "coverage"
    if config:
        with pytest.raises(ValueError, match="integrated"):
            validate_detail(dict(config, lod_reveal="integrated"))
    else:
        with closing(EffectGraph(scene({"lod_reveal": "integrated"}))) as graph:
            with pytest.raises(ValueError, match="planned"):
                render(graph)

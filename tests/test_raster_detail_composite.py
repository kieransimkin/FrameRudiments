from contextlib import closing

import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_integration import evaluate_effect_graph
from framerudiments.raster_detail import RasterMovesSession, _stack_identity, validate_detail
from framerudiments.raster_detail_composite import add_detail, detail_plane, overlay_colour
from test_raster_detail_frame_fade import at_frame
from test_raster_detail_motion import graph


def test_detail_only_keeps_flat_input_neutral_and_existing_edges_intact():
    base = Image.new("RGBA", (9, 9), (23, 86, 125, 225))
    base.putpixel((4, 4), (231, 180, 147, 31))
    flat = Image.new("RGBA", (9, 9), (200, 150, 248, 255))
    assert add_detail(base, detail_plane(flat)).tobytes() == base.tobytes()
    patch = Image.new("RGBA", (9, 9), (150, 150, 150, 0))
    patch.putpixel((2, 2), (150, 150, 150, 255))
    patch.putpixel((4, 4), (12, 12, 12, 255))
    out = add_detail(base, patch)
    assert out.getpixel((2, 2))[0] > base.getpixel((2, 2))[0]
    assert out.getchannel("A").tobytes() == base.getchannel("A").tobytes()
    assert out.getpixel((4, 4)) == base.getpixel((4, 4))
    assert out.getpixel((0, 0)) == base.getpixel((0, 0))


def test_overlay_math_and_fade_are_applied_to_existing_alpha():
    base = Image.new("RGBA", (3, 1), (64, 192, 128, 77))
    patch = Image.new("RGBA", (3, 1), (192, 64, 128, 255))
    patch.putpixel((1, 0), (192, 64, 128, 128))
    patch.putpixel((2, 0), (192, 64, 128, 0))
    out = overlay_colour(base, patch)
    assert all(abs(v - expected) <= 1 for v, expected in zip(out.getpixel((0, 0)), (96, 161, 128, 77)))
    assert all(abs(v - expected) <= 1 for v, expected in zip(out.getpixel((1, 0)), (80, 177, 128, 77)))
    assert out.getpixel((2, 0)) == base.getpixel((2, 0))


@pytest.mark.parametrize("mode", ["detail_only", "overlay"])
def test_non_replacing_modes_require_full_feedback_and_do_not_change_tiles(mode):
    with pytest.raises(ValueError, match="requires lod_feedback_mode"):
        validate_detail({"lod_composite": mode})
    full = {"lod_feedback_mode": "full"}
    validate_detail(dict(full, lod_composite=mode))
    assert _stack_identity(full) == _stack_identity(dict(full, lod_composite=mode))


@pytest.mark.parametrize("mode", ["detail_only", "overlay"])
@pytest.mark.parametrize("region", [False, True])
def test_graph_compositing_is_seek_safe_and_inert_before_cutoff(monkeypatch, mode, region):
    calls = []

    def tile(self, parent, source_mask):
        calls.append(parent.tobytes())
        self.generated_tiles += 1
        im = Image.new("RGBA", (2 * parent.width, 2 * parent.height), (170, 85, 203, 255))
        for x in range(0, im.width, 4):
            for y in range(im.height):
                im.putpixel((x, y), (94, 81, 147, 255))
        return im

    monkeypatch.setattr(RasterMovesSession, "tile", tile)
    cfg = dict(lod_composite=mode, lod_feedback_mode="full", lod_blend_frames=4)
    if region:
        cfg["lod_region_pixels"] = 64
    row = graph(cfg, zoom=1)
    row["nodes"][1]["field_camera_timeline"] = dict(
        clock="output_seconds",
        keyframes=[dict(at=i / 60, zoom=z) for i, z in enumerate((1, 1.3, 1.55, 2.1, 2.8, 3.2, 4.2))],
    )
    frame = Image.new("RGBA", (64, 64), (82, 111, 141, 240))

    def at(g, n):
        return evaluate_effect_graph(g, None, at_frame(n), frame, {}, context_at=at_frame)

    with closing(EffectGraph(row)) as warm, closing(EffectGraph(row)) as cold:
        assert at(warm, 0).tobytes() == frame.tobytes() and not calls
        for i in range(1, 7):
            out = at(warm, i)
        assert calls and out.tobytes() != frame.tobytes()
        assert at(cold, 6).tobytes() == out.tobytes()
        assert out.getchannel("A").getextrema() == (240, 240)
        assert warm.rastermoves_reports()["cam"]["lod_composite"] == mode


def test_optional_detail_overlay_controls_are_display_only():
    common = {"lod_feedback_mode": "full", "lod_composite": "overlay"}
    mask = dict(common, lod_overlay_detail=True, lod_overlay_opacity=0.25, lod_detail_gain=1.25)
    validate_detail(mask)
    assert _stack_identity(mask) == _stack_identity(common)
    with pytest.raises(ValueError, match="lod_overlay_detail"):
        validate_detail(dict(common, lod_overlay_detail=1))
    with pytest.raises(ValueError, match="lod_overlay_opacity"):
        validate_detail(dict(common, lod_overlay_opacity=1.1))
    with pytest.raises(ValueError, match="lod_detail_gain"):
        validate_detail(dict(common, lod_detail_gain=1.25))

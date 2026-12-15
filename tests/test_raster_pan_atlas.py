import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import (
    AtlasCompositor,
    Rect,
    RegisteredTile,
    plan_atlases,
    projected_tile_opacity,
    swept_pan_tile_opacity,
    viewport,
)


def test_tile_half_offscreen_is_still_opaque_at_its_design_zoom():
    tile = RegisteredTile(Rect(0.0, 0.0, 1 / 32, 1 / 32), 32, Image.new("RGB", (24, 24), (255, 0, 0)))
    camera = Rect(1 / 64, 0.0, 3 / 64, 1 / 32)

    def base():
        return np.zeros((32, 32, 3), np.uint8)

    out = AtlasCompositor([tile]).draw(camera, (32, 32), 32, base)
    assert np.all(out[:, :16, 0] == 255)
    assert np.all(out[:, 16:, 0] == 0)


def test_atlas_size_and_same_depth_overlap_do_not_change_nominal_opacity():
    a = RegisteredTile(Rect(0, 0, 0.5, 0.5), 32, Image.new("RGB", (64, 64), "red"))
    b = RegisteredTile(Rect(0.1, 0.1, 0.6, 0.6), 32, Image.new("RGB", (64, 64), "red"))
    camera = viewport((0.25, 0.25), 16)

    def base():
        return np.zeros((24, 24, 3), np.uint8)

    assert projected_tile_opacity(16, 32) == 0.25
    one = AtlasCompositor([a]).draw(camera, (24, 24), 16, base)
    both = AtlasCompositor([a, b]).draw(camera, (24, 24), 16, base)
    assert np.all(one[:, :, 0] == 63.75)
    np.testing.assert_allclose(one, both, atol=1e-4)


def test_same_projected_opacity_in_both_directions_and_deep_visits_stay_separate():
    frames = [
        ((0.36, 0.31), 32),
        ((0.398, 0.29), 24),
        ((0.433, 0.27), 17),
        ((0.52, 0.21), 8),
        ((0.67, 0.15), 12),
        ((0.71, 0.14), 18),
        ((0.754, 0.108), 32),
    ]
    plan = plan_atlases(frames, region_limit=5)
    assert len(plan[32]) == 2
    assert plan[32][0].x1 < plan[32][1].x0
    for d, atlas in plan.items():
        assert atlas
        for point, z in frames:
            if z > d / 2:
                assert any(b.contains(viewport(point, z, clip=True)) for b in atlas)
    assert projected_tile_opacity(2, 32768) > 0


def test_swept_pan_holds_the_finer_level_to_half_scale():
    zooms = np.linspace(1, 40, 1000)
    alphas = [swept_pan_tile_opacity(z, 32) for z in zooms]
    assert np.all(np.diff(alphas) >= -1e-12)
    assert alphas == [swept_pan_tile_opacity(z, 32) for z in zooms[::-1]][::-1]
    assert swept_pan_tile_opacity(16, 32) == swept_pan_tile_opacity(21.73, 32) == 1
    assert swept_pan_tile_opacity(8, 32) == projected_tile_opacity(8, 32)
    assert 0.14 < swept_pan_tile_opacity(12, 32) < 1
    assert swept_pan_tile_opacity(2, 4) == projected_tile_opacity(2, 4)


def test_swept_pan_does_not_fade_a_clipped_tile_or_change_the_default():
    tile = RegisteredTile(Rect(0, 0, 1 / 32, 1 / 32), 32, Image.new("RGB", (32, 32), "red"))
    camera = Rect(1 / 64, 0, 5 / 64, 1 / 16)

    def base():
        return np.zeros((32, 32, 3), np.uint8)

    legacy = AtlasCompositor([tile]).draw(camera, (32, 32), 16, base)
    swept = AtlasCompositor([tile], opacity=swept_pan_tile_opacity).draw(camera, (32, 32), 16, base)
    assert np.all(legacy[:16, :8, 0] == 63.75)
    assert np.all(swept[:16, :8, 0] == 255)
    assert not np.any(swept[:, 8:])
    assert not np.any(swept[16:])


def test_example_plan_covers_every_shutter_sample_with_prompted_detail(monkeypatch):
    import json
    from pathlib import Path
    import runpy

    example = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(example))
    flight = runpy.run_path(str(example / "render_smooth.py"))["SmoothFlight"]
    config = json.loads((example / "timeline.json").read_text())
    move = flight(config)
    fps = config["fps"]
    total = config["frame_count"]
    poses = [
        move.at(min((total - 1) / fps, max(0.0, (i + o) / fps)))[:2]
        for i in range(total)
        for o in (-0.3, 0.0, 0.3)
    ]
    plan = plan_atlases(poses)
    for point, z in poses:
        for d, regions in plan.items():
            if z > d / 2:
                assert any(b.contains(viewport(point, z, clip=True)) for b in regions), (point, z, d)
    assert all(rect.x1 < 0.57 or rect.x0 > 0.57 for rect in plan[32])

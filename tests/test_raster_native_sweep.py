import importlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from framerudiments.raster_native_sweep import native_crop_sweep, verify_stitched_atlases
from framerudiments.raster_pan_atlas import Rect, RegisteredTile


def test_native_windows_crop_actual_parent_and_cover_whole_canvas():
    parent = Image.fromarray(np.arange(24 * 15 * 3, dtype=np.uint8).reshape(15, 24, 3))
    calls = []

    def model(crop, box):
        assert crop.size == (12, 12)
        assert crop.getpixel((0, 0)) == parent.getpixel(box[:2])
        calls.append(box)
        return crop.resize((24, 24), Image.Resampling.NEAREST)

    joined = native_crop_sweep(parent, model, window=12, overlap=4, band_height=5)
    assert len(calls) > 1
    np.testing.assert_array_equal(
        np.asarray(joined), np.asarray(parent.resize((48, 30), Image.Resampling.NEAREST))
    )


def test_holes_and_disagreeing_pixels_cannot_pass_as_shared_atlases():
    bounds = Rect(0, 0, 1, 1)
    image = Image.new("RGB", (32, 32), "red")
    a = RegisteredTile(Rect(0, 0, 0.625, 1), 2, image.crop((0, 0, 20, 32)))
    b = RegisteredTile(Rect(0.375, 0, 1, 1), 2, image.crop((12, 0, 32, 32)))
    verify_stitched_atlases([a, b], bounds, [2], 16)
    with pytest.raises(ValueError, match="gap"):
        verify_stitched_atlases([a], bounds, [2], 16)
    with pytest.raises(ValueError, match="missing"):
        verify_stitched_atlases([a, b], bounds, [2, 4], 16)
    b.image.putpixel((0, 0), (0, 0, 0))
    with pytest.raises(ValueError, match="does not match"):
        verify_stitched_atlases([a, b], bounds, [2], 16)


def test_example_emits_all_depths_from_recursive_native_parents(monkeypatch, tmp_path):
    here = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(here))
    module = importlib.import_module("native_pan_sweep")
    camera = importlib.import_module("ping_pong").PingPongFlight
    cfg = json.loads((here / "ping-pong.json").read_text(encoding="utf8"))
    monkeypatch.setattr(module, "SIDE", 24)
    monkeypatch.setattr(
        module,
        "partition_swept_plan",
        lambda plan, side: importlib.import_module("framerudiments.raster_swept_detail").partition_swept_plan(
            plan, side=side, atlas_pixels=30000, overlap_pixels=12
        ),
    )
    flight = camera(cfg)
    anchors = [
        RegisteredTile(Rect(0, 0, 1 / z, 1 / z), z, Image.new("RGB", (24, 24), "red"), core=True)
        for z in (1, 2, 4, 8, 16, 32)
    ]
    seen = []

    class Model:
        identity = {"fake": True}

        def __call__(self, crop, depth, prompt):
            assert crop.size == (12, 12) and prompt == cfg["prompt"]
            seen.append(depth.zoom)
            return crop.resize((24, 24), Image.Resampling.NEAREST), {}

    manifest = module.build_native_sweep(flight.project(cfg), flight, anchors, tmp_path / "out", Model())
    data = json.loads(manifest.read_text(encoding="utf8"))
    assert sorted(set(seen)) == [2, 4, 8, 16, 32]
    assert {r["zoom"] for r in data["atlases"]} == {8, 16, 32}
    assert importlib.import_module("generate_atlases").load_atlases(manifest)

    if __import__("shutil").which("ffmpeg") is None:
        return
    from types import SimpleNamespace
    from subprocess import check_output

    render = importlib.import_module("render")
    smooth = importlib.import_module("render_smooth")
    output = tmp_path / "persistent.mp4"
    args = SimpleNamespace(
        output=output, underlay=None, atlas_manifest=manifest, allow_structure_draft=True,
    )
    layers = [render.Layer(str(t.zoom), render.Bounds(t.bounds.x0, t.bounds.y0, t.bounds.width), t.image)
              for t in anchors]
    cfg = flight.project(cfg)
    cfg["width"] = 32
    smooth.render(args, cfg, flight, layers)
    result = check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "rawvideo",
                           "-pix_fmt", "gray", "-threads", "1", "-"])
    assert len(result) == cfg["frame_count"] * 32 * 32
    assert np.ptp(np.frombuffer(result, np.uint8).reshape(-1, 32, 32), axis=(1, 2)).max() <= 1


def test_persistent_opening_and_reversals_use_the_same_full_depth(monkeypatch):
    here = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(here))
    m = importlib.import_module("native_pan_sweep")
    flight = importlib.import_module("ping_pong").PingPongFlight(
        json.loads((here / "ping-pong.json").read_text(encoding="utf8"))
    )
    from framerudiments.raster_pan_atlas import AtlasCompositor, viewport

    anchors = [(z, Rect(0, 0, 1 / z, 1 / z)) for z in (1, 2, 4, 8, 16, 32)]
    project = {"frame_count": flight.last_frame + 1, "fps": flight.fps}
    plan, poses = m.persistent_plan(project, flight, anchors)
    assert plan.output_depths == (8, 16, 32)
    assert min(z for _, z in poses) < 8
    assert all(plan.bounds.contains(viewport(p, z)) for p, z in poses)
    b = plan.bounds
    mid = (b.x0 + b.x1) / 2
    # Same image across a stitched edge, with enough overlap for both filters.
    split = [Rect(b.x0, b.y0, mid + .015, b.y1), Rect(mid - .015, b.y0, b.x1, b.y1)]
    tiles = [RegisteredTile(Rect(0, 0, 1, 1), 1, Image.new("RGB", (128, 128), "black"), core=True)]
    for bounds in split:
        tiles.append(RegisteredTile(bounds, 32, Image.new("RGB", (256, 128), (200, 40, 100))))
    compositor = AtlasCompositor(
        tiles, opacity=lambda z, d: m.reveal_opacity(z, d, 8) if d == 32 else 1,
        soft_core_edges=True, continuous_sampling=True,
    )

    def draw(t):
        p, z, _ = flight.at(t)
        return compositor.draw(
            viewport(p, z), (32, 32), z, lambda: pytest.fail("unexpected backdrop"),
            detail_zoom=m.detail_zoom_at(flight, t, z),
        )

    frames = np.array([draw(i / 60) for i in range(flight.last_frame + 1)])
    assert np.ptp(frames[..., 0], axis=(1, 2)).max() < 0.01  # never a sharp rectangle or border
    opening = frames[:round(flight.start * 60), 0, 0, 0]
    assert np.diff(opening).min() >= -0.01
    assert np.count_nonzero((opening > 1) & (opening < 199)) > 20
    assert np.diff(opening).max() < 10
    np.testing.assert_allclose(frames[round(flight.start * 60):, 0, 0, 0], 200, atol=.01)

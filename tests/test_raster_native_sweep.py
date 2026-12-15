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

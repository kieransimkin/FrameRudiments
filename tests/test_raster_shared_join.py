import importlib
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile
from framerudiments.raster_shared_join import reunite_shared_join, split_shared_join


def test_shared_pixels_are_identical_and_loader_refuses_a_bad_seam():
    image = Image.fromarray(np.arange(24 * 16 * 3, dtype=np.uint8).reshape(16, 24, 3))
    left, right = split_shared_join(image, 8)
    np.testing.assert_array_equal(np.asarray(reunite_shared_join(left, right, 8)), np.asarray(image))
    right.putpixel((0, 0), (0, 0, 0))
    with pytest.raises(ValueError, match="overlap differs"):
        reunite_shared_join(left, right, 8)


def test_shared_join_replaces_both_sides_without_changing_holds():
    view = Rect(0, 0, 1/32, 1/32)
    anchor = RegisteredTile(view, 32, Image.new("RGB", (32, 32), "red"), core=True)
    join = RegisteredTile(view, 32, Image.new("RGB", (32, 32), "green"), join_feather=0.15)
    atlas = AtlasCompositor([join, anchor])

    def forbidden():
        raise AssertionError("The anchor covers the whole view.")

    moving = atlas.draw(view, (32,32), 32, forbidden)
    hold = atlas.draw(view, (32,32), 32, forbidden, join_strength=0)
    assert np.all(moving[16, 12:21, :] == (0,128,0))
    assert moving[0,0,0] > 200
    assert np.all(hold == (255,0,0))


def test_detail_only_generator_uses_one_parent_crop_per_join(monkeypatch, tmp_path):
    example = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(example))
    module = importlib.import_module("shared_pan_joins")
    flight_cls = importlib.import_module("ping_pong").PingPongFlight
    cfg = json.loads((example / "ping-pong.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(module, "SIDE", 32)
    monkeypatch.setattr(module, "load_atlases", lambda *args, **kwargs: [
        RegisteredTile(Rect(0,0,1,1), 8, Image.new("RGB", (32,32), "purple"))
    ])
    calls = []

    def model(image, depth, prompt):
        calls.append((image.size,depth.zoom,prompt,depth.seed))
        return image.resize((32,32)), {}

    manifest = module.build_shared_joins(cfg, flight_cls(cfg), [], tmp_path/"atlas.json", tmp_path/"joins", model)
    assert [c[1] for c in calls] == [16,32,16,32]
    assert all(c[0] == (16,16) and c[2] == cfg["prompt"] for c in calls)
    tiles = module.load_shared_joins(manifest)
    assert len(tiles) == 2 and all(t.join_feather and t.zoom == 32 for t in tiles)

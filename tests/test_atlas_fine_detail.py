from pathlib import Path
import json
import runpy

import numpy as np
from PIL import Image
import pytest


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"


def detail_module(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    return runpy.run_path(str(EXAMPLE / "refine_atlases.py"))


def test_world_grid_stitches_the_same_detail_across_different_windows(monkeypatch):
    guide = detail_module(monkeypatch)
    chip, stride = guide["CHIP"], guide["STRIDE"]

    def tile(i, j):
        x = (np.arange(chip, dtype=np.float32) + i * stride) % 31
        y = (np.arange(chip, dtype=np.float32) + j * stride) % 17
        return np.repeat((x[None, :] + y[:, None])[..., None], 3, axis=2)

    a = guide["stitch"]((550, 550, 950, 950), tile)
    b = guide["stitch"]((650, 650, 1050, 1050), tile)
    np.testing.assert_allclose(a[100:, 100:], b[:300, :300], atol=1e-5)
    assert len(guide["intersecting_cells"]((930, 930, 1130, 1130))) == 1
    assert len(guide["intersecting_cells"]((750, 750, 810, 810))) == 4


def test_fine_pass_preserves_coarse_tones_and_keeps_new_detail(monkeypatch):
    module = detail_module(monkeypatch)
    x = np.arange(256)
    base = Image.new("RGB", (256, 256), (128, 100, 80))
    # 1/4 of a cycle is the parent sampling boundary; 0.32 lies inside
    # the same detail band used by the original 1536px anchor crop.
    mix = 14 * np.sin(2 * np.pi * x * 0.06) + 14 * np.sin(2 * np.pi * x * 0.32)
    edited = Image.fromarray(np.uint8(np.clip(np.asarray(base) + mix[None, :, None], 0, 255)))
    detail = module["band_residual"](base, edited)
    line = detail[128][16:-16, 0]
    k = np.arange(len(line))

    def amplitude(f):
        return abs(np.mean(line * np.exp(-2j * np.pi * f * k)))

    assert amplitude(0.32) > 5 and amplitude(0.06) < 0.5


def test_normal_render_rejects_structure_only_atlases_and_bad_density(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    module = runpy.run_path(str(EXAMPLE / "generate_atlases.py"))
    manifest = tmp_path / "atlases.json"
    manifest.write_text(json.dumps({"pixels_per_normal_tile": 1024, "atlases": []}))
    with pytest.raises(ValueError, match="Structure-only"):
        module["load_atlases"](manifest, require_matched_detail=True)
    assert module["load_atlases"](manifest) == []
    p = tmp_path / "atlas.png"
    Image.new("RGB", (100, 100)).save(p)
    manifest.write_text(
        json.dumps(
            {
                "pixels_per_normal_tile": 1536,
                "detail_strength": 0.50,
                "detail_pass": "anchor-detail-world-grid-v1",
                "atlases": [
                    dict(zoom=32, file=p.name, world_xywh=[0, 0, 1 / 32, 1 / 32], sha256=module["digest"](p))
                ],
            }
        )
    )
    with pytest.raises(ValueError, match="rescaled"):
        module["load_atlases"](manifest, require_matched_detail=True)


def test_exported_detail_manifest_preserves_native_world_grid(tmp_path, monkeypatch):
    from framerudiments.raster_pan_atlas import Rect, RegisteredTile

    module = detail_module(monkeypatch)

    class Engine:
        prompt = "knot"
        crossing = False
        version = module["VERSION"]

        def region(self, depth, box):
            x0, y0, x1, y1 = box
            assert depth == 32
            image = Image.new("RGB", (x1 - x0, y1 - y0), (120, 30, 70))
            return image, image

    bounds = Rect(0.711, 0.096, 0.717, 0.103)
    tile = RegisteredTile(bounds, 32, Image.new("RGB", (88, 88)))
    (tmp_path / "out").mkdir()
    module["refine_all"](Engine(), [tile], tmp_path / "out")
    atlas = runpy.run_path(str(EXAMPLE / "generate_atlases.py"))
    layers = atlas["load_atlases"](tmp_path / "out/atlases.json", require_matched_detail=True)
    assert layers[0].bounds.contains(bounds)
    d = 1536 * 32
    assert abs(layers[0].bounds.width * d - layers[0].image.width) < 1e-6
    assert abs(layers[0].bounds.height * d - layers[0].image.height) < 1e-6

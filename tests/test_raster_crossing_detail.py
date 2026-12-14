"""Offline coverage for the registered crossing pass."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

pytest.importorskip("scipy")

from framerudiments.raster_crossing_detail import apply_crossing_luma, crossing_residual, extension_weight
from framerudiments.raster_pan_atlas import Rect, RegisteredTile


def test_rejects_lighting_and_keeps_woven_scale():
    y, x = np.mgrid[:256, :256]
    reference = np.full((256, 256, 3), 100, dtype=np.uint8)
    edited = reference.astype(np.float32) + (34 * np.sin(x / 3) + 25)[..., None]
    residual = crossing_residual(reference, edited)
    assert residual.shape == (256, 256, 1)
    assert residual[45:-45, 45:-45].std() > 15
    assert np.allclose(residual, crossing_residual(reference, edited - 25), atol=1e-4)
    assert np.max(np.abs(crossing_residual(reference, reference + 20))) < 1e-4


def test_shared_headroom_preserves_colour_and_anchor_pixels():
    rgb = np.empty((40, 52, 3), np.uint8)
    rgb[...] = [230, 28, 150]
    weights = extension_weight((20, 10, 72, 50), [(29.5, 18.5, 42.5, 24.5)], feather=12)
    assert np.all(weights[8:15, 9:23] == 0)
    assert 0 < weights[12, 26] < 1
    changed = apply_crossing_luma(rgb, 80 * weights)
    assert np.array_equal(changed[8:15, 9:23], rgb[8:15, 9:23])
    delta = changed.astype(np.int16) - rgb.astype(np.int16)
    assert np.array_equal(delta[..., 0], delta[..., 2])
    assert np.array_equal(delta[..., 1], delta[..., 2])
    assert np.max(changed) == 255


def test_default_model_parameters_overlap_and_cache(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"
    monkeypatch.syspath_prepend(str(example))
    spec = spec_from_file_location("crossing_example_refiner", example / "refine_atlases.py")
    refiner = module_from_spec(spec)
    spec.loader.exec_module(refiner)
    assert refiner.CROSSING_CHIP == 1536
    assert refiner.CROSSING_OVERLAP > refiner.OVERLAP
    calls = []

    def edit(image, seed, steps, strength, *, prompt):
        calls.append((image.size, steps, strength, prompt))
        return image

    def upscale(image, factor):
        calls.append((image.size, factor))
        return image.resize((1536, 1536))

    model = SimpleNamespace(identity={"fake": 1}, edit=edit, upscale=upscale)
    root = RegisteredTile(Rect(0, 0, 1, 1), 1, Image.new("RGB", (32, 32), (35, 80, 120)))
    box = Rect(0, 0, .75, .75)
    draft = RegisteredTile(box, 2, Image.new("RGB", (32, 32), (35, 80, 120)))
    engine = refiner.AlignedDetail(model, [root], [draft], "rope", tmp_path)
    assert engine.version == refiner.CROSSING_VERSION
    assert refiner.AlignedDetail(model, [root], [draft], "rope", tmp_path, fine_detail_only=True).version == refiner.VERSION
    assert refiner.AlignedDetail(model, [root], [draft], "rope", tmp_path, strand_detail=True).version == refiner.STRAND_VERSION
    engine.residual(2, 1, 1)
    assert calls == [((768, 768), 6, 0.67, "rope"), ((768, 768), 2)]
    engine.residual.cache_clear()
    engine.residual(2, 1, 1)
    assert len(calls) == 2
    assert list(tmp_path.glob("crossing-v1-*.npy"))

    limits = (1116, 1116, 1124, 1124)
    synthetic = np.broadcast_to(np.float32(3), (1536, 1536, 1))
    actual = refiner.stitch(limits, lambda x, y: synthetic, chip=1536, overlap=416)
    assert np.allclose(actual, 3)

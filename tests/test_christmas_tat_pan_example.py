"""Check the shipped camera curve and the full-opacity 32× endpoint poses."""

import json
from pathlib import Path
import runpy

import numpy as np
from PIL import Image

from framerudiments.fractal_camera import CameraTimeline


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"


def test_example_never_keeps_zoom_constant_during_transit():
    project = json.loads((EXAMPLE / "timeline.json").read_text())
    camera = CameraTimeline(project)
    example = runpy.run_path(str(EXAMPLE / "render.py"))
    poses = example["chart"](project, camera)
    a, m, b = (poses[round(project[k] * project["fps"])] for k in ("pan_start", "pan_midpoint", "pan_end"))
    assert len(poses) == 799
    assert [p["zoom"] for p in (a, m, b)] == [32, 8, 32]
    assert [p["source_window"] for p in (a, b)] == [[64, 64], [64, 64]]
    assert b["center"] == [0.754, 0.108]


def test_two_separate_prompt_tiles_each_fill_their_32x_endpoint_without_underlay():
    project = json.loads((EXAMPLE / "timeline.json").read_text())
    camera = CameraTimeline(project)
    example = runpy.run_path(str(EXAMPLE / "render.py"))
    layers = [
        example["Layer"](
            key, example["world_bounds"](project[f"{key}_anchor"], 32), Image.new("RGB", (48, 48), colour)
        )
        for key, colour in (("left", (224, 70, 86)), ("right", (167, 155, 239)))
    ]
    fill = np.zeros((32, 32, 3), np.uint8)
    for key, colour in (("pan_start", (224, 70, 86)), ("pan_end", (167, 155, 239))):
        pose, zoom = camera.path_at(project[key])
        out = example["compose"](layers, pose, zoom, 32, fill)
        assert np.all(out == np.array(colour))
    assert not example["compose"](layers, *camera.path_at(project["pan_midpoint"]), 32, fill).any()


def test_smooth_variant_retimes_apparent_speed_and_keeps_exact_landmarks(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    smooth = runpy.run_path(str(EXAMPLE / "render_smooth.py"))
    config = json.loads((EXAMPLE / "timeline.json").read_text())
    shot = smooth["SmoothFlight"](config)
    smooth["verify"](config, shot)
    for t in [shot.start, shot.middle, shot.end]:
        actual, zoom, _ = shot.at(t)
        keyframed, keyed_zoom = shot.before.path_at(t)
        np.testing.assert_allclose(actual, keyframed, atol=1e-12)
        assert zoom == keyed_zoom

    ts = np.linspace(shot.start + 1.5, shot.end - 1.5, 180)
    velocities = []
    for fn in (shot.before.path_at, lambda t: shot.at(t)[:2]):
        poses, zooms = zip(*(fn(t) for t in ts))
        z = np.array(zooms)
        v = np.hypot(np.linalg.norm(np.diff(poses, axis=0), axis=1) * z[:-1], 0.32 * np.diff(np.log(z)))
        velocities.append(np.std(v) / np.mean(v))
    assert velocities[1] < velocities[0] / 10


def test_smooth_sampler_keeps_registration_when_roi_moves(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    smooth = runpy.run_path(str(EXAMPLE / "render_smooth.py"))
    a = np.uint8(np.indices((64, 64))[1] * 3)
    texture = smooth["StableTexture"](Image.fromarray(a).convert("RGB"))
    rect = (1.28, 2.23, 31.74, 31.74)
    first = texture.sample(rect, (1, 2, 33, 34))
    shifted = texture.sample(rect, (2, 3, 32, 33))
    np.testing.assert_allclose(first[1:-1, 1:-1], shifted, atol=1)


def test_full_depth_generator_crops_each_own_parent_and_checkpoints(tmp_path):
    import pytest

    generate = runpy.run_path(str(EXAMPLE / "generate_depths.py"))
    config = json.loads((EXAMPLE / "timeline.json").read_text())
    plan = generate["depth_plan"](config)
    assert [(row.branch, row.zoom) for row in plan] == [
        ("left", 1),
        *[(branch, zoom) for zoom in (2, 4, 8, 16, 32) for branch in ("left", "right")],
    ]
    assert [row.detail_strength for row in plan if row.branch == "right"] == [0, 0, 0, 0, 0.50]
    assert [row.structure_strength for row in plan if row.branch == "left"] == [
        0.05,
        0.175,
        0.30,
        0.425,
        0.55,
        0.60,
    ]
    cover = Image.new("RGB", (2048, 2048))
    calls, tiles = [], {}

    def fake_recipe(parent, row, prompt):
        assert prompt == "snails"
        assert parent.size == (768, 768)
        if row.zoom == 1:
            assert parent.tobytes() == cover.resize(parent.size, Image.Resampling.LANCZOS).tobytes()
        else:
            key = ("left", 1) if row.zoom == 2 else (row.branch, row.zoom // 2)
            expected = generate["crop_parent"](tiles[key], row.anchor)
            assert parent.tobytes() == expected.tobytes()
        calls.append((row.branch, row.zoom))
        # A coordinate ramp reveals which part of the preceding tile was used.
        rgb = np.empty((1536, 1536, 3), dtype=np.uint8)
        rgb[..., 0] = np.arange(1536, dtype=np.uint16) // 6
        rgb[..., 1] = np.arange(1536, dtype=np.uint16)[:, None] // 6
        rgb[..., 2] = len(calls)
        im = Image.fromarray(rgb)
        tiles[calls[-1]] = im
        return im, {"fake": True}

    fake_recipe.identity = {"test": "no model"}
    manifest = generate["build_depths"](cover, "cover-a", plan, "snails", tmp_path, fake_recipe)
    assert len(calls) == 11
    assert manifest.name == "manifest.json"
    rows = json.loads(manifest.read_text())["layers"]
    assert rows[-1]["source_xywh"][-2:] == [1 / 32, 1 / 32]
    renderer = runpy.run_path(str(EXAMPLE / "render.py"))
    assert len(renderer["registered_layers"](config, manifest)) == 11
    generate["build_depths"](cover, "cover-a", plan, "snails", tmp_path, fake_recipe)
    assert len(calls) == 11
    with pytest.raises(ValueError, match="Checkpoint"):
        generate["build_depths"](cover, "cover-b", plan, "snails", tmp_path, fake_recipe)


def test_source_cover_transit_builds_a_real_deep_zoom_pyramid(tmp_path, monkeypatch):
    from framerudiments.bitmap_camera import DeepZoomBitmap

    monkeypatch.syspath_prepend(str(EXAMPLE))
    example = runpy.run_path(str(EXAMPLE / "render_transit.py"))
    project = json.loads((EXAMPLE / "timeline.json").read_text())
    x = np.broadcast_to(np.arange(513) % 251, (511, 513))
    pixels = np.stack((x, np.flip(x, axis=1), x // 3), axis=-1).astype(np.uint8)
    cover = Image.fromarray(pixels)
    manifest = tmp_path / "cover.dzi"
    example["build_pyramid"](cover, manifest)
    bitmap = DeepZoomBitmap(manifest)
    r = (240, 234, 290, 289)
    assert bitmap.read_region(bitmap.max_level, r).convert("RGB").tobytes() == cover.crop(r).tobytes()
    spec = example["graph_spec"](project, manifest, tmp_path / "model.onnx")
    camera = spec["nodes"][1]
    assert camera["field_camera_timeline"] == project["field_camera_timeline"]
    assert camera["rastermoves_zoom"]["strategy"] == "timeline"
    assert camera["rastermoves_zoom"]["lod_prebuild"]

"""Cover-to-movie orchestration and reversible camera regression tests."""

from hashlib import sha256
import importlib
import io
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image
import pytest

from framerudiments.raster_pan_atlas import Rect, viewport


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "christmas-tat-continuous-pan"


@pytest.fixture
def example(monkeypatch):
    monkeypatch.syspath_prepend(str(EXAMPLE))
    return importlib.import_module("build_flight"), json.loads((EXAMPLE / "ping-pong.json").read_text())


def test_full_size_flight_keeps_approved_intro_and_mirrors_each_leg(example):
    build, config = example
    legacy = importlib.import_module("render_smooth").SmoothFlight(
        json.loads((EXAMPLE / "timeline.json").read_text())
    )
    flight = build.PingPongFlight(config)
    fps = flight.fps
    start = round(flight.start * fps)
    step = flight.leg_frames
    assert flight.project(config)["frame_count"] == 1972
    assert flight.sharp_frames == {0, 296, 333, 735, 1137, 1539, 1941}
    for i in range(start + step + 1):
        p, z, _ = flight.at(i / fps)
        old, old_z, _ = legacy.at(i / fps)
        np.testing.assert_allclose(p, old, atol=2e-10)
        assert z == pytest.approx(old_z)
    for leg in range(config["ping_pong"]["legs"]):
        views = [flight.at((start + leg * step + i) / fps)[:2] for i in range(step + 1)]
        assert [views[i][1] for i in (0, step // 2, step)] == [32, 8, 32]
        x = np.asarray([p[0] for p, _ in views])
        zoom = np.asarray([z for _, z in views])
        assert (np.diff(x) * (-1 if leg % 2 else 1) > 0).all()
        assert (np.diff(zoom[: step // 2 + 1]) < 0).all()
        assert (np.diff(zoom[step // 2 :]) > 0).all()
        for i, (p, z) in enumerate(views):
            j = step - i if leg % 2 else i
            q, w, _ = flight.at((start + j) / fps)
            np.testing.assert_allclose(p, q, atol=1e-12)
            assert z == pytest.approx(w, abs=1e-10)
    np.testing.assert_array_equal(flight.at(flight.last_frame / fps)[0], flight.first)


def test_repeated_trips_reuse_the_swept_regions_at_every_depth(example):
    build, config = example
    flight = build.PingPongFlight(config)
    project = flight.project(config)
    regions = build.atlas_rows(project, 3.15, flight)
    once = build.atlas_rows({**project, "frame_count": flight.forward_last_frame + 1}, 3.15, flight)
    assert regions == once
    for i in range(project["frame_count"]):
        for offset in (-0.30, 0, 0.30):
            t = np.clip(i + offset, 0, project["frame_count"] - 1) / flight.fps
            centre, zoom, _ = flight.at(t)
            for level, boxes in regions.items():
                if zoom > level / 2:
                    assert any(r.contains(viewport(centre, zoom, clip=True)) for r in boxes)


def test_centres_are_derived_from_authored_keys_and_out_of_cover_paths_rejected(example):
    build, config = example
    config["keyframes"][-1]["center"] = [0.73, 0.13]
    flight = build.PingPongFlight(config)
    assert flight.at(12.25)[0].tolist() == [0.73, 0.13]
    assert build.depth_plan(flight.project(config))[-1].world_bounds() == pytest.approx(
        viewport((0.73, 0.13), 32).xywh()
    )
    config["keyframes"][-1]["center"] = [0.999, 0.01]
    with pytest.raises(ValueError, match="inside the cover"):
        build.PingPongFlight(config)


def test_model_cache_verifies_before_installing_download(example, monkeypatch, tmp_path):
    build, _ = example
    dest = tmp_path / "weights"
    want = b"pinned model bytes"
    expected = sha256(want).hexdigest()
    with pytest.raises(FileNotFoundError, match="Offline"):
        build.fetch_verified(dest, "https://example.invalid/model", expected, True)
    monkeypatch.setattr(build, "urlopen", lambda *a, **kw: io.BytesIO(b"unverified bytes"))
    with pytest.raises(ValueError, match="pinned checksum"):
        build.fetch_verified(dest, "https://example.invalid/model", expected, False)
    assert not dest.exists()
    monkeypatch.setattr(build, "urlopen", lambda *a, **kw: io.BytesIO(want))
    build.fetch_verified(dest, "https://example.invalid/model", expected, False)
    assert dest.read_bytes() == want
    build.fetch_verified(dest, "https://example.invalid/model", expected, True)


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg with libx264"
)
def test_cover_only_pipeline_encodes_all_return_frames(example, monkeypatch, tmp_path):
    build, config = example
    generate_atlases = importlib.import_module("generate_atlases")
    gen_depth = importlib.import_module("generate_depths")
    source, output = tmp_path / "cover.png", tmp_path / "out.mp4"
    colour = np.full((64, 64, 3), (130, 30, 110), np.uint8)
    colour[:, 32:] = (33, 121, 66)
    Image.fromarray(colour).save(source)
    # Small encoding fixture; reuse the real anchors/manifest/cache/compositor
    # paths but run one small atlas window and stub only the expensive model.
    config["fps"], config["width"] = 10, 32
    config["ping_pong"] = {"legs": 2, "final_hold": 0.2}
    for k, t in zip(config["keyframes"], (0, 0.1, 0.5, 0.6, 1.1, 1.6), strict=True):
        k["at"] = t
    calls = []

    class Model:
        identity = {"fixture": True}

        def __init__(self, *_, device=None):
            assert device == "cpu"
            self.up = self

        def __call__(self, parent, depth, prompt):
            calls.append((depth.branch, depth.zoom, prompt))
            return parent.resize((gen_depth.SIDE, gen_depth.SIDE)), {}

        def upscale_image(self, image, *, scale, **kwargs):
            return image.resize((image.width * scale, image.height * scale))

        def edit(self, image, *args, **kwargs):
            return image.copy()

        def embedding(self, _):
            return self

        def lerp(self, *_):
            return self

    monkeypatch.setattr(build, "model_files", lambda *a, **kw: (None, None))
    monkeypatch.setattr(build, "ModelRecipe", Model)
    monkeypatch.setattr(
        generate_atlases, "atlas_rows", lambda *a, **kw: {32: (Rect(0.375, 0.3125, 0.3828125, 0.3203125),)}
    )
    work = tmp_path / "work"
    build.build(
        source, config, output, work, tmp_path / "models", 1, offline=True,
        legacy_regions=True, fine_detail_only=True, diffusion_device="cpu",
    )
    assert len(calls) == 11 and all(p == config["prompt"] for _, _, p in calls)
    assert (work / "matched-detail" / "atlases.json").is_file()
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=nb_read_frames,width,height",
            "-of",
            "json",
            str(output),
        ],
        text=True,
    )
    assert json.loads(probe)["streams"] == [{"width": 32, "height": 32, "nb_read_frames": "29"}]
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], check=True)

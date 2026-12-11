"""Required real GPU material modulation, source-clock, cache and encode checks."""
import json
import os
import subprocess

import numpy as np
import pytest

from framerudiments import Compositor, FireRenderer, HydroWeatherRenderer, Project, WeatherRenderer, render
from framerudiments.demo import create_demo
from framerudiments.io import sha256
from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording


def test_volume_explicit_palette_changes_colour_and_preserves_alpha():
    settings = dict(resolution=.5, glow=0, backend_settings={"steps": 16})
    original = FireRenderer((120, 120), "volume", **settings)
    blue = FireRenderer((120, 120), "volume", **settings,
                        palette=["#051256", "#234bc1", "#a7bfff"])
    try:
        a, b = np.asarray(original.render(.75)), np.asarray(blue.render(.75))
        assert np.array_equal(a[..., 3], b[..., 3])
        assert not np.array_equal(a[..., :3], b[..., :3])
    finally:
        original.close()
        blue.close()


@pytest.mark.parametrize("kind", ["rain", "fog", "snow", "volume"])
def test_each_exposed_control_changes_actual_pixels_and_restores_baseline(kind):
    if kind == "rain":
        material = HydroWeatherRenderer((240, 135), kind, density=1, shutter_seconds=1 / 30)
        examples = dict(density=0, shutter_seconds=.001, fall_speed=1, wind=-18)
    elif kind == "volume":
        material = FireRenderer((120, 120), kind, resolution=.5, backend_settings={"steps": 16})
        examples = dict(flame_height=.25, glow=2)
    else:
        material = WeatherRenderer((240, 135), kind, count=120)
        examples = dict(density=0, blur=8, contrast=.1)
        if kind == "snow":
            examples["particle_size"] = 3
    try:
        baseline = material.render(.75)
        for name, value in examples.items():
            assert material.render(.75, controls={name: value}).tobytes() != baseline.tobytes(), name
        material.render(2, controls=examples)
        assert material.render(.75).tobytes() == baseline.tobytes()
        assert material.render(.75, controls=material.control_defaults).tobytes() == baseline.tobytes()
        with pytest.raises(ValueError):
            material.render(.75, controls={"seed": 2})
    finally:
        material.close()
    assert material.evidence["cleanup_verified"]


def make_project(tmp_path):
    path = create_demo(tmp_path / "modulation", font=os.environ["FRAMERUDIMENTS_TEST_FONT"])
    controls = path.parent / "controls.json"
    samples = tuple((2 * (i % 64) / 63 - 1, 1.0 if i % 64 >= 32 else -1.0) for i in range(512))
    write_recording(controls, Recording("fft_peak_fixture", ("band_000", "peak"), samples,
        RecordingClock(120, "synthetic control fixture", "confirmed", 0, "supplied", 0)))
    motion = dict(kind="recording", file=dict(path="controls.json", sha256=sha256(controls)))
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(width=320, height=180, fps=60, identity=[], render_quality={"enabled": False})
    data.pop("captions", None)
    data["audio"].update(start_sample=24000, end_sample=48000, fade_seconds=0, repeats=2)
    data["background"] = {"colour": "#102033"}
    data["layers"] = []
    for kind, target, interval in (("rain", "density", [.1, 1]), ("fog", "density", [.1, 1]),
                                   ("snow", "particle_size", [.5, 3]), ("fire", "flame_height", [.15, .9])):
        data["layers"].append(dict(
            id=kind, type="material", kind=kind, bounds=[0, 0, 320, 180],
            **({"method": "volume", "style": {"resolution": .2}, "backend_settings": {"steps": 16}}
               if kind == "fire" else {}),
            modulations=[
                dict(id="fft", motion=motion, axis="band_000", target="style." + target,
                     curve="linear", range=interval),
                dict(id="peak", motion=motion, axis="peak", target="style.drive", range=[.25, 1]),
                dict(id="motion", motion=dict(kind="named", pattern="circle", rate=.25,
                                              repeat_clock="source"),
                     axis="x", target="style.opacity", range=[.2, .9]),
            ]))
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_all_materials_coexist_cache_backseek_excerpt_repeat_and_reports(tmp_path):
    path = make_project(tmp_path)
    project = Project.load(path)
    cached, uncached = Compositor(project), Compositor(project, layer_cache=False)
    try:
        first = cached.frame(9, apply_quality=False)[0]
        reports = cached.frame_reports()
        assert first.tobytes() == uncached.frame(9, apply_quality=False)[0].tobytes()
        cached.frame(20, apply_quality=False)
        assert cached.frame(9, apply_quality=False)[0].tobytes() == first.tobytes()
        assert cached.frame(39, apply_quality=False)[0].tobytes() == first.tobytes()
        for kind in ("rain", "fog", "snow", "fire"):
            assert reports[kind]["source_seconds"] == .65
            assert set(reports[kind]["modulations"]) == {"fft", "peak", "motion"}
            assert cached.frame_reports()[kind]["modulations"] == reports[kind]["modulations"]
        # The modulated intensity must not replace the existing weather drive
        # window or its replayed wind state.
        assert reports["fog"]["wind"] == reports["snow"]["wind"]
    finally:
        cached.close()
        uncached.close()
    for effect in cached.evidence()["natural_materials"].values():
        assert effect["cleanup_verified"]


def test_real_60fps_encode_retains_every_material_driver(tmp_path):
    project = Project.load(make_project(tmp_path))
    output = tmp_path / "encoded"
    render(project, output, ffmpeg=os.environ["FRAMERUDIMENTS_FFMPEG"], preset="ultrafast")
    decoded = subprocess.run([os.environ["FRAMERUDIMENTS_FFMPEG"], "-v", "error", "-i",
        str(output / "video.mp4"), "-an", "-f", "framemd5", "-"],
        capture_output=True, text=True, check=True)
    frames = [line.split(",")[-1].strip() for line in decoded.stdout.splitlines()
              if line and not line.startswith("#")]
    assert len(frames) == 60 and len(set(frames)) >= 30
    rows = [json.loads(line) for line in (output / "rudiment-analysis.jsonl").read_text().splitlines()]
    assert len(rows) == 60
    for row in rows:
        for kind in ("rain", "fog", "snow", "fire"):
            assert set(row["layers"][kind]["modulations"]) == {"fft", "peak", "motion"}

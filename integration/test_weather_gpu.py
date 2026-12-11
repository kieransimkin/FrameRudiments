"""Real native weather acceptance; GPU/decode failures are not replaced by skips."""

import json
import os

import numpy as np
import pytest

from framerudiments import Project, Compositor, render
from framerudiments.demo import create_demo
from framerudiments.weather_renderer import WeatherRenderer


@pytest.mark.parametrize("kind", ["fog", "snow"])
def test_original_shaders_native_motion_seek_alpha_and_cleanup(kind):
    material = WeatherRenderer((160, 90), kind, viewport=[320, 180], dpr=0.5, count=48)
    try:
        image = material.render(1.25)
        assert image.mode == "RGBA" and image.size == (160, 90)
        assert image.getchannel("A").getextrema()[1] > 0
        assert material.render(2.5).tobytes() != image.tobytes()
        assert material.render(1.25).tobytes() == image.tobytes()
        assert np.isfinite(np.asarray(image)).all()
        assert material.render(1.25, amount=0).getbbox() is None
        assert material.evidence["renderer"]
        assert material.frame_report["simulation_tick"] == 75
    finally:
        material.close()
    material.close()
    assert material.evidence["cleanup_verified"] and material.resources == []


def weather_project(tmp_path):
    path = create_demo(tmp_path / "weather", font=os.environ["FRAMERUDIMENTS_TEST_FONT"])
    data = json.loads(path.read_text(encoding="utf-8"))
    data["width"], data["height"] = 160, 90
    data["render_quality"] = {"enabled": False}
    data["identity"] = []
    data.pop("captions", None)
    data["background"] = {"colour": "#0a1320"}
    data["layers"] = [
        dict(
            id=kind,
            type="material",
            kind=kind,
            bounds=[0, 0, 160, 90],
            opacity=0.8 if kind == "fog" else 0.52,
            style=dict(seed=7, viewport=[320, 180], dpr=0.5, count=48, drive_windows=[[1, 3, 0.4, 0.2]]),
        )
        for kind in ("fog", "snow")
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_prefix_seek_matches_every_prior_weather_draw_with_real_shutter_samples(tmp_path):
    path = weather_project(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["render_quality"] = {"enabled": True, "spatial_scale": 2, "temporal_samples": 4}
    path.write_text(json.dumps(data), encoding="utf-8")
    sequential = Compositor(Project.load(path))
    direct = Compositor(Project.load(path))
    try:
        for frame in range(151):
            expected, _ = sequential.frame(frame)
        actual, context = direct.frame(150)
        assert context.source_seconds == 2.5
        assert actual.tobytes() == expected.tobytes()
        assert direct.frame_reports() == sequential.frame_reports()
    finally:
        sequential.close()
        direct.close()


def test_compositor_screen_blend_cache_two_contexts_and_original_clock(tmp_path):
    path = weather_project(tmp_path)
    project = Project.load(path)
    cached, uncached = Compositor(project), Compositor(project, layer_cache=False)
    try:
        image, context = cached.frame(75, apply_quality=False)
        expected, _ = uncached.frame(75, apply_quality=False)
        assert image.tobytes() == expected.tobytes()
        assert context.source_seconds == 1.25
        assert cached.frame(75, apply_quality=False)[0].tobytes() == image.tobytes()
        reports = cached.frame_reports()
        assert reports["fog"]["wind"] == reports["snow"]["wind"]
        assert reports["fog"]["drive"] == reports["snow"]["drive"]
        assert reports["fog"]["kind"] == "fog" and reports["snow"]["particles"] == 48
        assert cached.evidence()["natural_materials"]["snow"]["renderer"]
        cached.close()
        assert uncached.frame(75, apply_quality=False)[0].tobytes() == expected.tobytes()
    finally:
        cached.close()
        uncached.close()


def test_native_invalid_settings_fail_without_a_fallback():
    for settings in ({"count": 821}, {"unknown": True}, {"dpr": 0}, {"blur": float("nan")}):
        with pytest.raises(ValueError):
            WeatherRenderer((160, 90), "fog", **settings)
    with pytest.raises(ValueError, match="sixteen megapixels"):
        WeatherRenderer((7680, 7680), "fog", viewport=[320, 180])


@pytest.mark.parametrize("kind", ["fog", "snow"])
def test_native_4k_dpr_two_without_raster_resize(kind):
    material = WeatherRenderer((3840, 2160), kind, viewport=[1920, 1080], dpr=2, count=64)
    try:
        first = material.render(1.25)
        assert first.size == material.internal == (3840, 2160)
        assert material.evidence["native_canvas"] == (3840, 2160)
        assert material.evidence["maximum_texture_dimension"] >= 3840
        assert first.getchannel("A").getextrema()[1] > 0
        assert first.tobytes() != material.render(1.5).tobytes()
        assert material.render(1.25).tobytes() == first.tobytes()
    finally:
        material.close()
    assert material.evidence["cleanup_verified"]


def test_encoded_weather_preserves_source_offset_fps_and_distinct_frames(tmp_path):
    import subprocess

    path = weather_project(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["audio"]["end_sample"] = 24000  # Half a second, 30 distinct output frames.
    data["audio"]["fade_seconds"] = 0
    for layer in data["layers"]:
        layer["style"]["time_offset_seconds"] = 5
        layer["style"]["drive_windows"] = [[5, 8, 0.7, 0.3]]
    path.write_text(json.dumps(data), encoding="utf-8")
    project = Project.load(path)
    ffmpeg = os.environ["FRAMERUDIMENTS_FFMPEG"]
    render(project, tmp_path / "encoded", ffmpeg=ffmpeg, preset="veryfast", crf=16)
    video = tmp_path / "encoded/video.mp4"
    assert video.is_file()
    raw = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(video),
            "-map",
            "0:v:0",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    frames = np.frombuffer(raw, dtype="u1").reshape(30, 90, 160, 3)
    assert all(not np.array_equal(a, b) for a, b in zip(frames, frames[1:]))
    manifest = json.loads((tmp_path / "encoded/manifest.json").read_text(encoding="utf-8"))
    assert manifest["state"].startswith("technical-QA passed")
    video_stream = next(s for s in manifest["verification"]["probe"]["streams"] if s["codec_type"] == "video")
    assert video_stream["avg_frame_rate"] == "60/1"
    compositor = Compositor(project)
    try:
        expected, context = compositor.frame(15, apply_quality=False)
        assert context.source_seconds == 0.25
        assert compositor.frame_reports()["snow"]["weather_time_seconds"] == 5.25
        assert np.mean(np.abs(frames[15].astype(float) - np.asarray(expected))) < 4
    finally:
        compositor.close()


def test_snow_shader_animates_atlas_cells_with_independent_slot_offsets(tmp_path):
    from contextlib import closing
    from PIL import Image
    from framerudiments.io import sha256

    sheet = Image.new("RGBA", (80, 20))
    for i, colour in enumerate(("red", "lime", "blue", "yellow")):
        sheet.paste(colour, (i*20, 0, (i+1)*20, 20))
    path = tmp_path/"snow-atlas.png"
    sheet.save(path)
    ref = dict(path=str(path), sha256=sha256(path))
    with closing(WeatherRenderer((120, 90), "snow", count=160, particle_sprite=ref,
                                 sprite_animation=dict(columns=4, rows=1, cycle_beats=1))) as synchronous, closing(
        WeatherRenderer((120, 90), "snow", count=160, particle_sprite=ref,
                        sprite_animation=dict(columns=4, rows=1, cycle_beats=1, offset_step=1))
    ) as staggered:
        a = staggered.render(.4, beat=0)
        b = staggered.render(.4, beat=.5)
        red = np.asarray(synchronous.render(.4, beat=0))
        blue = np.asarray(synchronous.render(.4, beat=.5))
        assert red[..., 0].max() > 0 and red[..., 2].max() == 0
        assert blue[..., 2].max() > 0 and blue[..., 0].max() == 0
        assert a.getbbox() and b.getbbox()
        assert a.tobytes() != b.tobytes() and staggered.render(.4, beat=1).tobytes() == a.tobytes()
        assert a.tobytes() != Image.fromarray(red).tobytes()

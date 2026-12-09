"""Geometry, frame-clock admission, atomic export and decoded audio identity."""

from fractions import Fraction
import json
import shutil
import subprocess
from types import SimpleNamespace

from PIL import Image, ImageDraw
import pytest

from framerudiments.io import sha256
from framerudiments.stage_surfaces import SCHEMA, Layout, check_clock, export, pcm_hash
from framerudiments.video_adapters import VideoInput


def setup():
    return dict(
        schema=SCHEMA,
        preview=dict(size=[320, 180], background="#102030"),
        surfaces=[
            dict(
                id="wing",
                size=[80, 80],
                crop=[0, 0, 0.5, 1],
                mirror=True,
                quad=[[0.05, 0.25], [0.33, 0.15], [0.33, 0.86], [0.05, 0.72]],
            ),
            dict(id="centre", size=[144, 96], quad=[[0.37, 0.15], [0.92, 0.15], [0.92, 0.85], [0.37, 0.85]]),
        ],
    )


def test_crop_mirror_and_quad_transport_have_expected_pixels():
    scene = setup()
    layout = Layout(scene)
    image = Image.new("RGB", (120, 80), "#0011ff")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 28, 79), fill="#ff0000")
    draw.rectangle((29, 0, 59, 79), fill="#00ff00")
    preview, (wing, centre) = layout.draw(image, layout.background())
    assert wing.getpixel((9, 32)) == (0, 255, 0)
    assert wing.getpixel((64, 32)) == (255, 0, 0)
    assert centre.getpixel((120, 60)) == (0, 17, 255)
    assert preview.getpixel((98, 30)) == (255, 0, 0)
    assert preview.getpixel((21, 28)) == layout.background().getpixel((21, 28))[:3]
    assert layout.calibration().size == (320, 180)


@pytest.mark.parametrize(
    ("change", "match"),
    [
        (lambda p: p["surfaces"][0].update(crop=[0.5, 0, 0, 1]), "ordered"),
        (
            lambda p: p["surfaces"][0].update(quad=[[0.05, 0.2], [0.3, 0.8], [0.3, 0.15], [0.05, 0.85]]),
            "convex",
        ),
        (lambda p: p["surfaces"][1].update(id="wing"), "unique"),
        (lambda p: p["surfaces"][0].update(id="../escape"), "slug"),
        (lambda p: p["surfaces"][0].update(size=[81, 80]), "even"),
    ],
)
def test_reject_bad_layout(change, match):
    cfg = setup()
    change(cfg)
    with pytest.raises(ValueError, match=match):
        Layout(cfg)


def test_only_exact_zero_origin_cfr_is_accepted():
    rate = Fraction(30000, 1001)
    source = SimpleNamespace(
        pts=(0, 1001, 2002), nominal_rate=rate, frame_count=3, time_base=Fraction(1, 30000)
    )
    check_clock(source, rate)
    source.pts = (0, 1001, 2003)
    with pytest.raises(ValueError, match="CFR"):
        check_clock(source, rate)
    source.pts = (1001, 2002, 3003)
    with pytest.raises(ValueError, match="CFR"):
        check_clock(source, rate)


def test_native_export_audio_geometry_and_fractional_clock(tmp_path):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("Needs FFmpeg and ffprobe")
    source = tmp_path / "master.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=192x108:rate=30000/1001",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=330:sample_rate=48000:duration=1",
            "-t",
            "1",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    cfg = dict(setup(), source=dict(path=source.name, sha256=sha256(source)))
    doc = tmp_path / "scene.json"
    doc.write_text(json.dumps(cfg), encoding="utf-8")
    target = tmp_path / "export"
    result = export(doc, target, ffmpeg=ffmpeg, ffprobe=ffprobe)
    assert result["fps"] == "30000/1001" and result["frame_count"] == 30
    assert result["source_pcm_sha256"] == pcm_hash(ffmpeg, target / "preview.mp4")
    assert [v["soundtrack"] for v in result["outputs"].values()] == [True, False, False]
    for key, row in result["outputs"].items():
        video = VideoInput.open(target / f"{key}.mp4", sha256=row["sha256"], ffprobe=ffprobe)
        assert video.timestamps[-1] == Fraction(29 * 1001, 30000)
    assert (target / "calibration.png").exists()
    cfg["source"]["sha256"] = "0" * 64
    doc.write_text(json.dumps(cfg), encoding="utf-8")
    bad = tmp_path / "bad"
    with pytest.raises(ValueError, match="hash mismatch"):
        export(doc, bad, ffmpeg=ffmpeg, ffprobe=ffprobe)
    assert not bad.exists()

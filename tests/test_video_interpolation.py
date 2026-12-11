"""Exercise the preparation and output clocks with a translating target."""
import hashlib
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from PIL import Image, ImageDraw

from framerudiments.video_adapters import VideoInput, encode_manifest
from framerudiments.video_interpolation import interpolate_video


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg unavailable")
@pytest.mark.parametrize("source_rate,target_rate", [("15", "60"), ("24000/1001", "60000/1001")])
def test_interpolated_motion_and_duration(tmp_path, source_rate, target_rate):
    for i in range(8):
        frame = Image.new("RGB", (128, 96))
        draw = ImageDraw.Draw(frame)
        x = 24 + i * 4
        draw.rectangle((x, 30, x + 23, 61), fill="white")
        frame.save(tmp_path / f"src{i}.png")
    source = tmp_path / "source.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-framerate", source_rate, "-i", str(tmp_path / "src%d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)], check=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    prepared = interpolate_video(source, tmp_path / "smooth", sha256=digest, fps=target_rate)
    manifest = Path(prepared["path"])
    rows = json.loads(manifest.read_text())["frames"]

    def leading_edge(i):
        with Image.open(manifest.parent / rows[i]["path"]) as frame:
            return next(x for x in range(frame.width) if frame.getpixel((x, 45))[0] > 128)

    ratio = Fraction(target_rate) / Fraction(source_rate)
    assert len(rows) == 8 * ratio
    assert leading_edge(0) == 24
    assert 32 < leading_edge(int(2 * ratio) + 1) < 36
    assert leading_edge(-1) == 52
    output = tmp_path / "output.mp4"
    receipt = encode_manifest(manifest, output)
    decoded = VideoInput.open(output, sha256=receipt["output_sha256"])
    assert decoded.frame_count == len(rows)
    assert decoded.timestamps[-1] == (len(rows) - 1) / Fraction(target_rate)
    with pytest.raises(ValueError, match="new directory"):
        interpolate_video(source, tmp_path / "smooth", sha256=digest, fps=target_rate)

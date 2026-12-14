"""Render the prepared COSMOS flight with the project compositor, without a soundtrack."""

import argparse
from contextlib import closing
from pathlib import Path
import subprocess
import wave

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project
from framerudiments.io import read_json, sha256, write_json


def project_file(directory, font, width, height, fps):
    audio = directory / "silence.wav"
    # A real PCM timeline but no audio is muxed into the demonstration.
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(2 * 48000 * 20))
    data = dict(
        schema="framerudiments.project.v1",
        title="COSMOS / Across the Scale",
        artist="FrameRudiments",
        purpose="visualiser",
        width=width,
        height=height,
        fps=fps,
        fps_reason="Readability and bounded public survey preview.",
        audio=dict(
            source=dict(path=audio.name, sha256=sha256(audio)),
            sample_rate=48000,
            start_sample=0,
            end_sample=48000 * 20,
            fade_seconds=0,
        ),
        clock=dict(bpm=120, origin=0, authority="synthetic silent preview", status="synthetic"),
        font=dict(path=str(font.resolve()), sha256=sha256(font)),
        background=dict(colour="#000000"),
        render_quality=dict(enabled=False),
        effect_graph=read_json(directory / "cosmos-flight-graph.json"),
    )
    path = directory / "cosmos-project.json"
    write_json(path, data)
    return path


def typography(img, seconds, regular, title, stats, *, labels):
    if not labels:
        return img
    width, height = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    pad = round(width * 0.049)
    if seconds < 3.45:
        chapter, detail = "COSMOS", "JAMES WEBB SPACE TELESCOPE   /   NIRCAM"
    elif seconds < 9.15:
        chapter, detail = "Across the foreground", f"{stats['stars']} GAIA DR4 STARS   /   PARALLAX"
    elif seconds < 16.5:
        chapter, detail = (
            "Into the deep field",
            f"{stats['specz_galaxies']:,} GALAXIES   /   SPECTROSCOPIC REDSHIFT",
        )
    else:
        chapter, detail = (
            stats["hero"]["id"],
            f"SPECTROSCOPIC REDSHIFT   /   z = {stats['hero']['redshift']:.4f}",
        )
    draw.rounded_rectangle(
        (pad - 10, pad - 8, pad + round(width * 0.43), pad + round(height * 0.103)),
        radius=8,
        fill=(0, 0, 0, 163),
    )
    draw.text((pad, pad), detail, font=regular, fill="#9ccbdc")
    draw.text((pad, pad + round(height * 0.019)), chapter, font=title, fill="#f5f7fa")
    bottom = (
        "FRAME RUDIMENTS   /   JWST • COSMOS-WEB • ESA/GAIA/DPAC"
        if seconds < 3.45
        else "DISTANCE COMPRESSED FOR DISPLAY   /   GALAXIES SHOWN AS IMAGE CUTOUTS"
    )
    draw.text(
        (pad, height - pad),
        bottom,
        font=regular,
        fill="#b8c9d8",
        anchor="lb",
        stroke_width=1,
        stroke_fill=(0, 0, 0, 180),
    )
    return img


def render(directory, output, font, width=1280, height=960, fps=30, *, ffmpeg="ffmpeg", labels=True):
    """Render the same graph used by interactive authoring, frame by frame."""
    stats = read_json(directory / "cosmos-flight-evidence.json")
    project = Project.load(project_file(directory, font, width, height, fps))
    label_face = ImageFont.truetype(str(font), round(height * 0.014))
    title_face = ImageFont.truetype(str(font), round(height * 0.035))
    writer = subprocess.Popen(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{width}x{height}",
            "-framerate",
            str(fps),
            "-i",
            "-",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "19",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=COSMOS: Across the Scale",
            "-metadata",
            "comment=JWST COSMOS-Web DR1; ESA/Gaia/DPAC DR4; Khostovan et al. COSMOS Spec-z DR1.1",
            str(output),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        with closing(Compositor(project)) as comp:
            for n in range(round(19.5 * fps)):
                img = comp.frame(n, apply_quality=False)[0]
                black = Image.new("RGBA", img.size, (0, 0, 0, 255))
                black.alpha_composite(img.convert("RGBA"))
                out = typography(black.convert("RGB"), n / fps, label_face, title_face, stats, labels=labels)
                writer.stdin.write(out.tobytes())
    finally:
        writer.stdin.close()
        status = writer.wait()
    if status:
        raise RuntimeError("space flight encode failed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--font", type=Path, required=True)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=960)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--clean", action="store_true")
    a = p.parse_args()
    render(a.prepared, a.output, a.font, a.width, a.height, a.fps, ffmpeg=a.ffmpeg, labels=not a.clean)


if __name__ == "__main__":
    main()

"""Verify a trusted single-pass ISF generator with both audio textures."""

import argparse
from contextlib import closing
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

SHADER = Path(__file__).resolve().parents[1] / "examples/isf-audio-prism.fs"


def setup(root, name, size, audio, shader, clock, source):
    w, h = size
    bg = Image.new("RGB", size, "#0a1127")
    pen = ImageDraw.Draw(bg)
    pen.text((22, 18), "SIGNAL PRISM", font=ImageFont.load_default(size=31), fill="#e5f8ff")
    pen.text(
        (24, 62),
        "ISF AUDIO GENERATOR  /  STAR LIGHTS GLOW",
        font=ImageFont.load_default(size=14),
        fill="#9cbbd8",
    )
    layers = []
    positions, tile = ([(42, 119), (493, 119)], 350) if w > h else ([(87, 121), (87, 503)], 330)
    for i, ((x, y), label) in enumerate(zip(positions, ("WAVEFORM + FFT", "REACTIVITY OFF"), strict=True)):
        pen.rounded_rectangle(
            (x - 8, y - 24, x + tile + 8, y + tile + 8), radius=13, fill="#132342", outline="#395378"
        )
        pen.text((x, y - 20), label, font=ImageFont.load_default(size=13), fill="#b2ddf3")
        layers.append(
            dict(
                type="sonic-visualiser",
                mode="isf-audio",
                id=("on", "off")[i],
                bounds=[x, y, x + tile, y + tile],
                isf_audio=dict(
                    shader=pin(shader), trusted_shader=True, controls=dict(response=1 if i == 0 else 0)
                ),
            )
        )
    board = root / f"{name}.png"
    bg.save(board)
    rate = source["sample_rate"]
    path = root / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="Signal Prism",
            artist=source["artist"],
            purpose="visualiser",
            width=w,
            height=h,
            fps=FPS,
            clock=clock,
            background=dict(image=pin(board)),
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
            layers=layers,
        ),
    )
    return Project.load(path)


def gallery(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, _, _, _, clock, source = source_inputs(root, local_master)
    shader = root / SHADER.name
    shutil.copyfile(SHADER, shader)
    ffmpeg, ffprobe = binaries()
    results = {}
    for name, size in (("widescreen", (896, 504)), ("portrait", (504, 896))):
        p = setup(root, name, size, audio, shader, clock, source)
        with closing(Compositor(p, layer_cache=False)) as c:
            bounds = [x.bounds for x in c.layers]
            for index in (0, 24, 67, 128, 211, 317, 419):
                image = c.frame(index)[0]
                report = c.frame_reports()
                end = p.start_sample + index * p.sample_rate // p.fps
                assert (
                    report["on"]["isf_audio"]["source_sample"]
                    == end
                    == report["off"]["isf_audio"]["source_sample"]
                )
                lhs, rhs = (image.crop(rect).tobytes() for rect in bounds)
                assert (lhs == rhs) == (index == 0)
            poster = c.frame(260)[0]
            c.frame(10)
            assert c.frame(260)[0].tobytes() == poster.tobytes()
            poster.save(output / f"{name}.png")
            renderer = c.layers[0].isf.evidence["gl_renderer"]
        with closing(Compositor(p, layer_cache=False)) as fresh:
            assert fresh.frame(260)[0].tobytes() == poster.tobytes()
        folder = output / name
        render(p, folder, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        path = folder / "video.mp4"
        _, receipt = decode(path, ffmpeg, ffprobe)
        assert receipt["frames"] == p.frame_count == 420 and receipt["fps"] == "60/1"
        results[name] = dict(receipt, pcm_sha256=audio_digest(ffmpeg, path), gl_renderer=renderer)
    assert results["widescreen"]["pcm_sha256"] == results["portrait"]["pcm_sha256"]
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.isf-audio-gallery.v1",
            status="passed",
            source=source,
            shader=pin(shader),
            videos=results,
            cold_seek_exact=True,
            on_off_matched_frame_zero=True,
        ),
    )
    shutil.copyfile(shader, output / shader.name)
    (output / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Signal Prism | FrameRudiments</title>
<style>
body{background:#0a1127;color:#edf7ff;font:1rem/1.55 system-ui;max-width:58rem;margin:auto;padding:1rem}
a{color:#8fedec} video{display:block;width:100%} .portrait{max-width:33rem}
</style><main><h1>Signal Prism</h1>
<p>One local ISF 2 generator, two views of
<i>Star Lights Glow (Mystery Liquid Kick)</i> by Bass Ben &amp; Friends.
The reactive version uses native stereo waveform and FFT textures;
the control runs the same shader with its audio response disabled.</p>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="portrait"><h2>Native portrait layout</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<p><a href="isf-audio-prism.fs">Bundled shader source</a> ·
<a href="evidence.json">Driver, timing and audio evidence</a> · <a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    gallery(args.output, args.local_master)

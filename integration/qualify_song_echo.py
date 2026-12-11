"""Qualify a full-song harmonic/rhythmic map against native audio excerpts."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_echo_analysis import compile_echo
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

COLOURS = ["#72e6ce", "#ffb873", "#8d9bbd", "#d8f4ff"]


def project(root, name, size, audio, echo, clock, source):
    w, h = size
    bg = Image.new("RGB", size, "#0b1122")
    d = ImageDraw.Draw(bg)
    d.text((24, 19), "SONG ECHO MAP", font=ImageFont.load_default(size=31), fill="#ebf8ff")
    d.text(
        (26, 63),
        "STAR LIGHTS GLOW  /  FULL SONG, TWO LISTENING LENSES",
        font=ImageFont.load_default(size=14),
        fill="#9cb6ca",
    )
    d.rounded_rectangle((16, 99, w - 16, h - 48), radius=21, fill="#101a2d", outline="#2a3c5d", width=2)
    d.text(
        (25, h - 32),
        "BRIGHT ARCS LINK THE CURRENT WINDOW TO SIMILAR MOMENTS",
        font=ImageFont.load_default(size=12),
        fill="#9cb6ca",
    )
    art = root / f"{name}.png"
    bg.save(art)
    rate = source["sample_rate"]
    path = root / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="Song Echo Map",
            artist=source["artist"],
            purpose="visualiser",
            width=w,
            height=h,
            fps=FPS,
            clock=clock,
            background=dict(image=pin(art)),
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            layers=[
                dict(
                    type="sonic-visualiser",
                    id="echo",
                    mode="song-echo-map",
                    palette=COLOURS,
                    bounds=[24, 107, w - 24, h - 56],
                    echo_map=dict(file=pin(echo), maximum_links=160),
                )
            ],
            render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        ),
    )
    return Project.load(path)


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, _, _, _, clock, source = source_inputs(inputs, local_master)
    grid = json.loads((inputs / clock["beat_grid"]["path"]).read_text(encoding="utf-8"))
    echo = inputs / "echo.json"
    compile_echo(
        audio,
        echo,
        window_seconds=240 / grid["bpm"],
        anchor_seconds=grid["beats"][0],
        harmony_min=0.77,
        rhythm_min=0.60,
    )
    analysis = json.loads(echo.read_text(encoding="utf-8"))
    harmonic, rhythmic = (
        {(row["a"], row["b"]) for row in analysis["lanes"][k]} for k in ("harmony", "rhythm")
    )
    assert harmonic - rhythmic and rhythmic - harmonic
    videos = {}
    ffmpeg, ffprobe = binaries()
    for name, size in (("widescreen", (1056, 594)), ("portrait", (576, 1024))):
        p = project(inputs, name, size, audio, echo, clock, source)
        checks = []
        with closing(Compositor(p, layer_cache=False)) as comp:
            for i in range(0, p.frame_count, 10):
                comp.frame(i)
                row = comp.frame_reports()["echo"]["echo_map"]
                assert row["source_sample"] == p.start_sample + i * p.sample_rate // FPS
                checks.append(dict(frame=i, **row))
            assert len({r["window"] for r in checks}) > 2
            assert any(r["active_links"]["harmony"] for r in checks)
            assert any(r["active_links"]["rhythm"] for r in checks)
            sample = max(checks, key=lambda r: sum(bool(rows) for rows in r["active_links"].values()))
            i = sample["frame"]
            poster = comp.frame(i)[0]
            poster.save(output / f"{name}.png")
            comp.frame(p.frame_count - 1)
            assert comp.frame(i)[0].tobytes() == poster.tobytes()
        with closing(Compositor(p, layer_cache=False)) as cold:
            assert cold.frame(i)[0].tobytes() == poster.tobytes()
        folder = output / name
        render(p, folder, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        video = folder / "video.mp4"
        _, receipt = decode(video, ffmpeg, ffprobe)
        assert receipt["frames"] == 420 and receipt["fps"] == "60/1"
        videos[name] = dict(receipt, samples=checks, pcm_sha256=audio_digest(ffmpeg, video))
    assert videos["widescreen"]["pcm_sha256"] == videos["portrait"]["pcm_sha256"]
    segments = f"{len(harmonic)} harmony links and {len(rhythmic)} rhythm links"
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.song-echo-gallery.v1",
            status="passed",
            source=source,
            analysis=pin(echo),
            windows=len(analysis["bounds_samples"]) - 1,
            harmony_links=len(harmonic),
            rhythm_links=len(rhythmic),
            shared_links=len(harmonic & rhythmic),
            exact_cold_seek=True,
            videos=videos,
        ),
    )
    (output / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Song Echo Map | FrameRudiments</title>
<style>
body{{background:#0b1122;color:#edf7ff;font:1rem/1.55 system-ui;max-width:58rem;margin:auto;padding:1rem}}
a{{color:#8fedde}} video{{display:block;width:100%}} .portrait{{max-width:33rem}}
</style><main><h1>Song Echo Map</h1>
<p>Follow a seven-second extract of <i>Star Lights Glow (Mystery Liquid Kick)</i> by Bass Ben &amp; Friends
on a map of the whole track. The full analysis contains {segments}.
Brighter arcs connect the current window with other windows that resemble it.</p>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="portrait"><h2>Native portrait map</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<p>The windows approximate four beats at one estimated tempo. Similarity is not a chord or section label,
and not every repeat is linked. The original audio is neither quantized nor changed.</p>
<p><a href="song-echo.json">Download the source-pinned similarity data</a> ·
<a href="evidence.json">Source and render evidence</a> · <a href="../">All visualisations</a></p></main></html>
""",
        encoding="utf-8",
    )
    (output / "song-echo.json").write_bytes(echo.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)

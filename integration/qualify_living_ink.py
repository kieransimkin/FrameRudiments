"""Qualify native coral and marble growth on a pinned StemLab demo excerpt."""

import argparse
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_living_ink import STEP_HZ
from qualify_pressure_emblem import END, FPS, START, audio_digest, source_inputs
from qualify_sonic_visualisers import decode, pin, write

VARIANTS = (
    ("coral", "01 / CORAL", ("#251c3d", "#963b79", "#ff8c67", "#fff0bb")),
    ("marble", "02 / MARBLE", ("#0c253d", "#22658c", "#55d6ad", "#dbffe9")),
)


def make_project(root, name, size, audio, recording, clock, source):
    w, h = size
    bg = Image.new("RGB", size, "#0a101b")
    d = ImageDraw.Draw(bg)
    headline = ImageFont.load_default(size=30)
    caption = ImageFont.load_default(size=15)
    d.text((25, 18), "LIVING INK", font=headline, fill="#ecf5ff")
    d.text((26, 61), "STAR LIGHTS GLOW  /  REACTION-DIFFUSION", font=caption, fill="#94b7ce")
    panels = ((18, 103), (18, 480)) if h > w else ((34, 103), (466, 103))
    side = 330 if h > w else 339
    layers = []
    for (x, y), (preset, heading, palette) in zip(panels, VARIANTS, strict=True):
        panel_width = w - 2 * x if h > w else 396
        d.rounded_rectangle(
            (x, y, x + panel_width, y + side + 33), radius=16, fill="#121929", outline="#2c3c51", width=2
        )
        d.text((x + 15, y + 9), heading, font=caption, fill=palette[2])
        lft = x + (panel_width - side) // 2
        bounds = [lft, y + 27, lft + side, y + 27 + side]
        layers.append(
            dict(
                type="sonic-visualiser",
                id=preset,
                mode="living-ink",
                bounds=bounds,
                palette=list(palette),
                seed=145,
                peaks=[
                    dict(
                        name="Low",
                        file=pin(recording),
                        axis="low_peak",
                        threshold=0.72,
                        minimum_gap_seconds=0.46,
                    )
                ],
                living_ink=dict(preset=preset, peak_lanes=["Low"], resolution=124, radius=6, relief=0.85),
            )
        )
    d.text(
        (25, h - 22),
        "SAME PEAKS   /   SAME SEED POSITIONS   /   TWO GROWTH RULES",
        font=ImageFont.load_default(size=12),
        fill="#94b7ce",
    )
    board = root / f"{name}.png"
    bg.save(board)
    rate = source["sample_rate"]
    path = root / f"{name}.json"
    write(
        path,
        dict(
            schema="framerudiments.project.v1",
            title="Living Ink",
            artist=source["artist"],
            fps=FPS,
            width=w,
            height=h,
            purpose="visualiser",
            background=dict(image=pin(board)),
            clock=clock,
            audio=dict(
                source=pin(audio),
                sample_rate=rate,
                start_sample=round(START * rate),
                end_sample=round(END * rate),
                fade_seconds=0,
            ),
            layers=layers,
            render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        ),
    )
    return Project.load(path)


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    audio, recording, _, _, clock, source = source_inputs(inputs, local_master)
    ffmpeg, ffprobe = binaries()
    videos = {}
    for name, size in (("widescreen", (896, 504)), ("portrait", (504, 896))):
        p = make_project(inputs, name, size, audio, recording, clock, source)
        with closing(Compositor(p, layer_cache=False)) as comp:
            seeds = [s.report() for s in comp.layers[0].ink.seeds]
            assert 4 <= len(seeds) <= 16
            assert seeds == [s.report() for s in comp.layers[1].ink.seeds]
            assert all(
                0 <= s["activation_tick"] / STEP_HZ - (s["source_seconds"] - START) <= 1 / STEP_HZ + 1e-9
                for s in seeds
            )
            samples = []
            before = comp.frame(0)[0]
            assert comp.frame_reports()["coral"]["living_ink"]["mass"] == 0
            for index in range(12, p.frame_count, 12):
                comp.frame(index)
                records = {}
                for variant, *_ in VARIANTS:
                    row = comp.frame_reports()[variant]["living_ink"]
                    records[variant] = dict(
                        mass=row["mass"], coverage=row["coverage"], seeds=row["seeds_planted"]
                    )
                samples.append(dict(frame=index, **records))
            assert any(abs(r["marble"]["coverage"] - r["coral"]["coverage"]) > 0.05 for r in samples)
            poster = comp.frame(375)[0]
            assert poster.tobytes() != before.tobytes()
            poster.save(output / f"{name}.png")
            comp.frame(4)
            assert comp.frame(375)[0].tobytes() == poster.tobytes()
        with closing(Compositor(p, layer_cache=False)) as fresh:
            assert fresh.frame(375)[0].tobytes() == poster.tobytes()
        folder = output / name
        render(p, folder, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=19, chunked=False)
        path = folder / "video.mp4"
        _, receipt = decode(path, ffmpeg, ffprobe)
        assert receipt["frames"] == p.frame_count == 420 and receipt["fps"] == "60/1"
        videos[name] = dict(receipt, seeds=seeds, samples=samples, pcm_sha256=audio_digest(ffmpeg, path))
    assert videos["widescreen"]["pcm_sha256"] == videos["portrait"]["pcm_sha256"]
    assert videos["widescreen"]["seeds"] == videos["portrait"]["seeds"]
    write(
        output / "evidence.json",
        dict(
            schema="framerudiments.living-ink-gallery.v1",
            status="passed",
            source=source,
            videos=videos,
            same_soundtrack=True,
            cold_seek_exact=True,
        ),
    )
    (output / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Living Ink | FrameRudiments</title><style>
body{background:#0a101b;color:#edf5ff;font:1rem/1.55 system-ui;max-width:56rem;margin:auto;padding:1rem}
video{display:block;width:100%} .portrait{max-width:31rem} a{color:#9ef4de}
</style><main><h1>Living Ink</h1>
<p>Two Gray–Scott growth rules, planted by the same low-band peaks from
<i>Star Lights Glow (Mystery Liquid Kick)</i> by Bass Ben &amp; Friends.
Each seed continues to spread or divide between hits. The audio is unchanged.
These are filtered master peaks, not an isolated drum stem.</p>
<h2>Coral and marble, side by side</h2>
<video controls playsinline preload="none" poster="widescreen.png" src="widescreen/video.mp4"></video>
<section class="portrait"><h2>Native portrait layout</h2>
<video controls playsinline preload="none" poster="portrait.png" src="portrait/video.mp4"></video></section>
<p><a href="evidence.json">Growth, peak timing and source proof</a> · <a href="../">All visualisations</a></p>
</main></html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    qualify(args.output, args.local_master)

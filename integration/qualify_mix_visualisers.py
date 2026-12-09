"""Qualify four mix visualisers on the same pinned Arcadians master excerpt."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_sonic_visualisers import (
    ASSETS,
    BANDS,
    DURATION,
    FPS,
    PALETTE,
    PEAK_AXES,
    decode,
    inputs,
    pin,
    write,
)

WIDTH, HEIGHT = 1280, 850
VIEWS = (
    ("standing-wave-sand", "Standing-Wave Sand", "Dominant saved frequency bands move the sand"),
    ("stereo-silk", "Stereo Silk", "The original left and right channels trace a ribbon"),
    ("spectral-tides", "Spectral Tides", "Bass crests, middle swells and bright high-frequency spray"),
    ("stem-weather-map", "Stem Weather Map", "Separate shapes follow four master-band proxies"),
)


def background(path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#070e1a")
    draw = ImageDraw.Draw(image)
    fonts = [ImageFont.load_default(size=n) for n in (39, 24, 18)]
    draw.text((26, 16), "Four views of the mix", fill="#f4f7ff", font=fonts[0])
    draw.text(
        (28, 65),
        "ARCADIANS  /  KIERAN SIMKIN  /  SAME SOURCE CLOCK AND SOUNDTRACK",
        fill="#a8bdd8",
        font=fonts[2],
    )
    x = 29
    for (name, *_), color in zip(PEAK_AXES, PALETTE):
        draw.ellipse((x, 817, x + 12, 829), fill=color)
        draw.text((x + 20, 811), name, fill="#d7e4f6", font=fonts[2])
        x += 110
    draw.text(
        (487, 811),
        "Weather uses master-band proxies, not isolated instrument stems.",
        fill="#b0c3db",
        font=fonts[2],
    )
    bounds = {}
    for i, (mode, title, desc) in enumerate(VIEWS):
        x, y = 20 + (i % 2) * 626, 104 + (i // 2) * 347
        draw.rounded_rectangle(
            (x, y, x + 612, y + 332), radius=14, fill="#101d30", outline="#2c4461", width=2
        )
        draw.text((x + 12, y + 8), title, fill="#e7f4ff", font=fonts[1])
        draw.text((x + 13, y + 38), desc, fill="#aac0d9", font=fonts[2])
        bounds[mode] = [x + 4, y + 63, x + 609, y + 329]
        bx, by, ex, ey = bounds[mode]
        draw.rectangle((bx, by, ex - 1, ey - 1), fill="#091525")
    image.save(path)
    return bounds


def make_project(root, local_master):
    audio, recording, source = inputs(root, local_master)
    from framerudiments.sonic_mix_inputs import write_stereo_recording

    rate = source["source_rate"]
    start, end = source["source_seconds"]
    stereo = root / "arcadians-stereo.json"
    write_stereo_recording(audio, stereo, start_seconds=start, end_seconds=end)
    source["stereo_analysis_sha256"] = pin(stereo)["sha256"]
    backing = root / "background.png"
    bounds = background(backing)
    spectrum = dict(file=pin(recording), bands=BANDS, gain=1.7)
    peaks = [
        dict(name=name, file=pin(recording), axis=axis, threshold=threshold, minimum_gap_seconds=0.075)
        for name, axis, _, _, threshold in PEAK_AXES
    ]
    configs = {
        "standing-wave-sand": dict(
            pitch_analysis=dict(file=pin(recording), axes=[f"band_{j:03}" for j in range(18)]),
        ),
        "stereo-silk": dict(stereo=dict(file=pin(stereo))),
        "spectral-tides": dict(spectrum=spectrum, peaks=peaks),
        "stem-weather-map": dict(
            weather_tracks=[
                dict(name=name, file=pin(recording), axis=axis, role=role)
                for (name, axis, *_), role in zip(PEAK_AXES, ("bass", "other", "drums", "other"))
            ],
            peaks=peaks,
        ),
    }
    data = dict(
        schema="framerudiments.project.v1",
        title="Arcadians: Four views of the mix",
        width=WIDTH,
        height=HEIGHT,
        fps=FPS,
        purpose="visualiser",
        background=dict(image=pin(backing)),
        render_quality=dict(enabled=True, spatial_scale=1, temporal_samples=1, antialias=0),
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(start * rate),
            end_sample=round(end * rate),
            fade_seconds=0.025,
        ),
        clock=dict(
            bpm=ASSETS["arcadians"][-1],
            authority="Demo tempo; visualisers sample source seconds",
            status="estimated",
        ),
        layers=[
            dict(
                id=mode,
                mode=mode,
                type="sonic-visualiser",
                bounds=bounds[mode],
                palette=PALETTE,
                lifetime_seconds=0.75,
                **configs[mode],
            )
            for mode, _, _ in VIEWS
        ],
    )
    path = root / "project.json"
    write(path, data)
    return Project.load(path), bounds, source


def inspect(project, bounds, output):
    indices = tuple(range(0, project.frame_count, 11))
    hashes = {mode: set() for mode in bounds}
    values = {mode: set() for mode in bounds}
    series_examples = {}
    best, poster, previous = -1, 0, None
    with closing(Compositor(project, layer_cache=False)) as comp:
        for frame in indices:
            image, _ = comp.frame(frame)
            now = project.source_time(frame)
            reports = comp.frame_reports()
            for mode, box in bounds.items():
                report = reports[mode]
                assert report["source_seconds"] == now
                assert all(item["source_seconds"] <= now + 1e-8 for item in report["active_peaks"])
                mix = report["mix"]
                assert isinstance(mix, dict) and mix, f"Missing mix signal evidence for {mode}"
                signal = dict(mix)
                signal.pop("source_seconds", None)
                signal.pop("output_seconds", None)
                values[mode].add(json.dumps(signal, sort_keys=True, allow_nan=False))
                hashes[mode].add(sha256(image.crop(box).tobytes()).hexdigest())
            if (rating := sum(len(r["active_peaks"]) for r in reports.values())) > best:
                image.save(output / "poster.png")
                poster, best = frame, rating
                previous = image.tobytes()
                series_examples = {mode: report["mix"] for mode, report in reports.items()}
        assert all(len(items) >= 5 for items in hashes.values()), "All four views need visible changes"
        assert all(len(items) >= 3 for items in values.values()), f"All four mix inputs must vary: {values}"
        comp.frame(1)
        assert comp.frame(poster)[0].tobytes() == previous
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(poster)[0].tobytes() == previous, "Cold seek changed the same source frame"
    return dict(
        sampled_frames=list(indices),
        poster_frame=poster,
        distinct_panel_pixel_hashes={mode: len(items) for mode, items in hashes.items()},
        distinct_mix_signal_snapshots={mode: len(items) for mode, items in values.items()},
        poster_mix_signals=series_examples,
        source_spectrum_ranges_hz=BANDS,
        deterministic_seek=True,
        deterministic_cold_seek=True,
    )


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    project, bounds, source = make_project(output / "inputs", local_master)
    result = inspect(project, bounds, output)
    ffmpeg, ffprobe = binaries()
    render(
        project,
        output / "example",
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        preset="veryfast",
        crf=17,
        chunked=False,
        layer_cache=False,
    )
    video = output / "example" / "video.mp4"
    _, result["video"] = decode(video, ffmpeg, ffprobe)
    assert result["video"]["frames"] == FPS * DURATION and result["video"]["fps"] == "60/1"
    assert any(stream["codec_type"] == "audio" for stream in probe(video, ffprobe)["streams"])
    proof = dict(schema="framerudiments.mix-visualisers-gallery.v1", status="passed", source=source, **result)
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(proof), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Four views of the mix · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#070e1a;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e6de}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}p{max-width:78ch}
</style>
<h1>Four views of the mix</h1>
<p>Four native visualisers share the same excerpt of Kieran Simkin’s <em>Arcadians</em>
from StemLab’s bundled demos. Standing-Wave Sand reacts to saved frequency-band energy,
Stereo Silk samples saved left/right channel measurements, and Spectral Tides maps the activity
in the low, mid and high ranges to a sea surface.</p>
<video controls playsinline preload="metadata" poster="poster.png" src="example/video.mp4"
 aria-label="Standing-Wave Sand, Stereo Silk, Spectral Tides and Stem Weather Map synced to Arcadians"></video>
<p>The Stem Weather Map example uses filtered master-band proxies, not separated instrument stems.
All four panels share the same original audio and clock. The software licence does not relicense the music.</p>
<p><a href="evidence.json">Source, signal and render checks</a> · <a href="../">All visualisations</a></p>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--master", type=Path, help="Use an exact local copy of the pinned StemLab demo master"
    )
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master)

"""Render and qualify four native fluid visualisers on the pinned Arcadians demo."""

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
DROP_SECONDS = 0.22
VIEWS = (
    ("ripple-pool", "Ripple Pool", "Overlapping wavefronts from distinct peak lanes"),
    ("droplet-crowns", "Droplet Crowns", "Peaks become falling drops, crowns and splash rings"),
    ("ink-eddies", "Ink Eddies", "Transient swirls carry spectral filaments"),
    ("laminar-currents", "Laminar Currents", "Three bands shape separate streamlines"),
)


def background(path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#070e1a")
    draw = ImageDraw.Draw(image)
    fonts = [ImageFont.load_default(size=n) for n in (39, 24, 18)]
    draw.text((26, 16), "Four fluid visualisers", fill="#f4f7ff", font=fonts[0])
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
        "Peak inputs are frequency-filtered master proxies, not isolated stems.",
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
    rate = source["source_rate"]
    start, end = source["source_seconds"]
    backing = root / "background.png"
    bounds = background(backing)
    spectrum = dict(file=pin(recording), bands=BANDS, gain=1.7)
    peaks = [
        dict(name=name, file=pin(recording), axis=axis, threshold=threshold, minimum_gap_seconds=0.075)
        for name, axis, _, _, threshold in PEAK_AXES
    ]
    data = dict(
        schema="framerudiments.project.v1",
        title="Arcadians: Four fluid visualisers",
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
                spectrum=spectrum,
                peaks=peaks,
                palette=PALETTE,
                lifetime_seconds=1.2,
                fluid=dict(speed=1, damping=1, spread=1, drop_seconds=DROP_SECONDS),
            )
            for mode, _, _ in VIEWS
        ],
    )
    path = root / "project.json"
    write(path, data)
    return Project.load(path), bounds, source


def inspect(project, bounds, output):
    indices = tuple(range(0, project.frame_count, 11))
    hashes = {mode: set() for mode, _, _ in VIEWS}
    band_rows = []
    events = {name: set() for name, *_ in PEAK_AXES}
    drop_states = {"falling": set(), "landed": set()}
    best, poster, previous = -1, 0, None
    with closing(Compositor(project, layer_cache=False)) as comp:
        for frame in indices:
            image, _ = comp.frame(frame)
            reports = comp.frame_reports()
            shared = reports["ripple-pool"]
            band_rows.append(shared["bands"])
            for peak in shared["active_peaks"]:
                assert peak["source_seconds"] <= comp.context(frame).source_seconds + 1e-8
                events[peak["name"]].add(peak["source_seconds"])
            for mode in bounds:
                assert reports[mode]["bands"] == shared["bands"]
                assert reports[mode]["active_peaks"] == shared["active_peaks"]
                hashes[mode].add(sha256(image.crop(bounds[mode]).tobytes()).hexdigest())
            now = comp.context(frame).source_seconds
            drops = reports["droplet-crowns"]["fluid"]
            assert len(drops["falling"]) + len(drops["landed"]) == len(shared["active_peaks"])
            for stage, rows in drops.items():
                for row in rows:
                    impact = row["impact_source_seconds"]
                    assert abs(impact - row["source_seconds"] - DROP_SECONDS) < 1e-9
                    assert now < impact + 1e-9 if stage == "falling" else now >= impact - 1e-9
                    drop_states[stage].add((row["name"], row["source_seconds"], impact))
            diversity = len({peak["name"] for peak in shared["active_peaks"]})
            if drops["falling"] and drops["landed"]:
                diversity += 2
            if (rating := diversity * 4 + len(shared["active_peaks"])) > best:
                image.save(output / "poster.png")
                poster, best = frame, rating
                previous = sha256(image.tobytes()).hexdigest()
        assert all(len(unique) >= 5 for unique in hashes.values()), (
            "Expected time-varying pixels in all four tiles"
        )
        assert all(dates for dates in events.values()), "Every channel must qualify on real master analysis"
        assert drop_states["falling"] & drop_states["landed"], (
            "Demo must observe a drop on both sides of impact"
        )
        assert sum(len(set(col)) > 4 for col in zip(*band_rows)) == 3, "All three source bands must vary"
        assert sha256(comp.frame(poster)[0].tobytes()).hexdigest() == previous, (
            "Random seek changed the poster"
        )
    return dict(
        sampled_frames=list(indices),
        poster_frame=poster,
        distinct_panel_pixel_hashes={mode: len(unique) for mode, unique in hashes.items()},
        observed_peaks_source_seconds={name: sorted(dates) for name, dates in events.items()},
        spectrum_ranges_hz=BANDS,
        drop_delay_seconds=DROP_SECONDS,
        drops_observed_before_and_after_impact=[
            dict(name=name, source_seconds=onset, impact_source_seconds=impact)
            for name, onset, impact in sorted(drop_states["falling"] & drop_states["landed"])
        ],
        deterministic_seek=True,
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
    proof = dict(
        schema="framerudiments.fluid-visualisers-gallery.v1", status="passed", source=source, **result
    )
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(proof), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Four fluid visualisers · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#070e1a;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e6de}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}p{max-width:78ch}
</style>
<h1>Four fluid visualisers</h1>
<p>One five-second excerpt of Kieran Simkin’s <em>Arcadians</em> from StemLab’s bundled
demos drives four native FrameRudiments views. Compare peak-driven surface waves and
droplet impacts with ink vortices and spectrum-shaped flowing strands.</p>
<video controls playsinline preload="metadata" poster="poster.png" src="example/video.mp4"
 aria-label="Four FrameRudiments fluid visualisers synced to Arcadians"></video>
<p>The peak inputs are three band-limited signals and the full mix, not isolated
instrument stems. Peak events remain on their recorded source clock; the droplet mode
launches each drop on the peak and delays its splash by 0.22 seconds. The software licence does not relicense the music.</p>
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

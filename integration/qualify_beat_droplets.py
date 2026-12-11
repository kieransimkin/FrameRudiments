"""Render and qualify four beat-impact droplet visualisers on Arcadians."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import math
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
    decode,
    inputs,
    pin,
    write,
)

from demo_sprite_music_sync import rhythm

WIDTH, HEIGHT = 1280, 850
DROP_SECONDS = 0.22
LANES = ("Bass", "Mid", "High", "Mix")
VIEWS = (
    ("droplet-crowns", "Droplet Crowns", "A falling drop makes a crown and expanding rings"),
    ("droplet-glass", "Droplet Glass", "Drops meet the glass on the beat"),
    ("droplet-fountain", "Droplet Fountain", "Contact kicks a jet back into the air"),
    ("droplet-merger", "Droplet Merger", "Coordinated droplets come together at contact"),
)


def background(path):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#070e1a")
    draw = ImageDraw.Draw(image)
    fonts = [ImageFont.load_default(size=n) for n in (39, 24, 18)]
    draw.text((26, 16), "Droplets that land on the beat", fill="#f4f7ff", font=fonts[0])
    draw.text(
        (28, 65),
        "ARCADIANS  /  KIERAN SIMKIN  /  ESTIMATED DEMO BEAT GRID",
        fill="#a8bdd8",
        font=fonts[2],
    )
    x = 29
    for name, color in zip(LANES, PALETTE):
        draw.ellipse((x, 817, x + 12, 829), fill=color)
        draw.text((x + 20, 811), name, fill="#d7e4f6", font=fonts[2])
        x += 110
    draw.text(
        (487, 811),
        "Spectrum colours shape the drops; the saved beat grid sets contact time.",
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
    clock, bpm, _, beat_file = rhythm(root, audio, start, "arcadians", ASSETS["arcadians"][-1], None)
    refs = json.loads(beat_file.read_text(encoding="utf-8"))["beats"]
    source.update(
        demo_beat_grid_sha256=pin(beat_file)["sha256"],
        demo_beat_status="estimated",
        demo_beat_authority=clock["authority"],
        demo_tempo_bpm=bpm,
    )
    data = dict(
        schema="framerudiments.project.v1",
        title="Arcadians: Droplets that land on the beat",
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
        clock=clock,
        layers=[
            dict(
                id=mode,
                mode=mode,
                type="sonic-visualiser",
                bounds=bounds[mode],
                spectrum=spectrum,
                drop_timing=dict(
                    mode="beat-impact",
                    grid=dict(subdivision=1, accents=[1, 0.7, 0.9, 0.7]),
                    lanes=list(LANES),
                    spectrum_mix=0.65,
                ),
                palette=PALETTE,
                lifetime_seconds=1.2,
                fluid=dict(speed=1, damping=1, spread=1, drop_seconds=DROP_SECONDS),
            )
            for mode, _, _ in VIEWS
        ],
    )
    path = root / "project.json"
    write(path, data)
    return Project.load(path), bounds, source, refs


def inspect(project, bounds, output, beat_anchors):
    source_start = project.source_time(0)
    source_end = source_start + DURATION
    targets = {
        math.ceil((t - source_start) * FPS - 1e-9): (i, t)
        for i, t in enumerate(beat_anchors)
        if source_start + DROP_SECONDS < t < source_end - 1 / FPS
    }
    assert len(targets) >= 5, "Need multiple independent reference beat anchors"
    image_frames = set(range(0, project.frame_count, 11))
    for contact in targets:
        image_frames.update((contact - 1, contact, contact + 1))
    poster = min(project.frame_count - 1, sorted(targets)[len(targets) // 2] + 4)
    image_frames.add(poster)
    hashes = {mode: {} for mode in bounds}
    checked = {mode: [] for mode in bounds}
    band_rows = []
    with closing(Compositor(project, layer_cache=False)) as comp:
        for frame in sorted(image_frames):
            image, _ = comp.frame(frame)
            reports = comp.frame_reports()
            now = project.source_time(frame)
            bands = reports["droplet-crowns"]["bands"]
            band_rows.append(bands)
            for mode, box in bounds.items():
                assert reports[mode]["bands"] == bands
                result = reports[mode]["fluid"]
                hashes[mode][frame] = sha256(image.crop(box).tobytes()).hexdigest()
                for stage, rows in (("falling", result["falling"]), ("landed", result["landed"])):
                    for row in rows:
                        beat = row["target_beat"]
                        impact = row["impact_source_seconds"]
                        assert abs(impact - beat_anchors[round(beat)]) < 1e-7
                        assert row["launch_source_seconds"] <= now + 1e-8
                        assert abs(impact - row["launch_source_seconds"] - DROP_SECONDS) < 1e-7
                        if stage == "falling":
                            assert now < impact + 1e-8
                        else:
                            assert now >= impact - 1e-8
                if frame in targets:
                    beat, anchor = targets[frame]
                    hits = [row for row in result["landed"] if abs(row["target_beat"] - beat) < 1e-8]
                    assert hits, (mode, frame, beat, anchor, result)
                    row = hits[0]
                    assert abs(row["impact_source_seconds"] - anchor) < 1e-7
                    assert project.source_time(frame - 1) < anchor <= now + 1e-8
                    checked[mode].append(
                        dict(frame=frame, source_seconds=now, target_beat=beat, beat_anchor_seconds=anchor)
                    )
                elif frame + 1 in targets:
                    beat, anchor = targets[frame + 1]
                    assert all(abs(row["target_beat"] - beat) > 1e-8 for row in result["landed"])
                    assert any(abs(row["target_beat"] - beat) < 1e-8 for row in result["falling"]), (
                        mode,
                        frame,
                        beat,
                        anchor,
                        result,
                    )
            if frame == poster:
                image.save(output / "poster.png")
                poster_hash = sha256(image.tobytes()).hexdigest()
        for mode, by_frame in hashes.items():
            assert len(set(by_frame.values())) >= 5
            assert len(checked[mode]) == len(targets)
            assert all(by_frame[record["frame"] - 1] != by_frame[record["frame"]] for record in checked[mode])
        assert sum(len(set(col)) > 4 for col in zip(*band_rows)) == 3
        assert sha256(comp.frame(poster)[0].tobytes()).hexdigest() == poster_hash
    return dict(
        sampled_frames=sorted(image_frames),
        poster_frame=poster,
        distinct_panel_pixel_hashes={mode: len(set(by_frame.values())) for mode, by_frame in hashes.items()},
        checked_contacts=checked,
        spectrum_ranges_hz=BANDS,
        drop_flight_seconds=DROP_SECONDS,
        deterministic_seek=True,
    )


def qualify(output, local_master):
    temporary_preflight(output.parent)
    output.mkdir()
    project, bounds, source, refs = make_project(output / "inputs", local_master)
    result = inspect(project, bounds, output, refs)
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
    proof = dict(schema="framerudiments.beat-droplets-gallery.v1", status="passed", source=source, **result)
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(HTML, encoding="utf-8")
    print(json.dumps(proof), flush=True)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Droplets that land on the beat · FrameRudiments</title>
<style>
body{max-width:1280px;margin:2em auto;padding:0 1em;background:#070e1a;color:#eaf3ff;font:17px/1.5 system-ui}
a{color:#66e6de}video{display:block;width:100%;border:1px solid #36516d;border-radius:12px}p{max-width:78ch}
</style>
<h1>Droplets that land on the beat</h1>
<p>Four falling-drop styles share the same excerpt of Kieran Simkin’s <em>Arcadians</em>
from StemLab’s bundled demos. They launch before each target and make contact on the estimated
demo beat grid. The soundtrack stays in its original timing.</p>
<video controls playsinline preload="metadata" poster="poster.png" src="example/video.mp4"
 aria-label="Four FrameRudiments droplet styles hitting an estimated Arcadians beat grid"></video>
<p>Spectrum analysis shapes the droplet appearance without moving the contact time.
The beat tracking is an estimate, not a reviewed downbeat map. The software licence does not relicense the music.</p>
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

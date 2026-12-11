"""Compare straight and swung phase dials on one pinned StemLab demo excerpt."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_sonic_visualisers import ASSETS, DURATION, FPS, PALETTE, PEAK_AXES, decode, inputs, pin, write

from demo_sprite_music_sync import rhythm


def qualify(output, master):
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, recording, source = inputs(root, master)
    rate = source["source_rate"]
    start, end = source["source_seconds"]
    clock, _, _, beat_path = rhythm(root, audio, start, "arcadians", ASSETS["arcadians"][-1], None)
    font = root / "axis-font.ttf"
    shutil.copyfile(os.environ["FRAMERUDIMENTS_TEST_FONT"], font)
    plate = Image.new("RGB", (1440, 620), "#091524")
    d = ImageDraw.Draw(plate)
    title = ImageFont.load_default(size=30)
    small = ImageFont.load_default(size=18)
    d.text((29, 14), "PEAK PHASE  /  ONE TAKE, TWO REFERENCES", font=title, fill="#e3f2fc")
    d.text((31, 53), "ARCADIANS  /  STEMLAB PEAKS, ESTIMATED BEAT PHASE", font=small, fill="#a9bbd1")
    cuts = [("straight", 0, "STRAIGHT EIGHTHS"), ("swing", 1 / 3, "2:1 SWUNG EIGHTHS")]
    layers = []
    for i, (key, swing, heading) in enumerate(cuts):
        x = 20 + 704 * i
        d.rounded_rectangle((x, 94, x + 696, 550), 11, fill="#102136", outline="#314d67", width=2)
        d.text((x + 19, 111), heading, fill="#d9ebfc", font=small)
        layers.append(
            dict(
                id=key,
                type="sonic-visualiser",
                mode="peak-phase-compass",
                bounds=[x + 9, 146, x + 688, 536],
                palette=PALETTE,
                peaks=[
                    dict(
                        name=name,
                        file=pin(recording),
                        axis=axis,
                        threshold=threshold,
                        minimum_gap_seconds=0.075,
                    )
                    for name, axis, _, _, threshold in PEAK_AXES
                ],
                phase_compass=dict(cycle_beats=1, subdivision=2, swing=swing, history_beats=5),
            )
        )
    d.text(
        (30, 575),
        "Both panels use the same filtered master peaks. Only the offbeat reference moves.",
        fill="#b9cde0",
        font=small,
    )
    bg = root / "display.png"
    plate.save(bg)
    data = dict(
        schema="framerudiments.project.v1",
        purpose="visualiser",
        width=1440,
        height=620,
        fps=FPS,
        title="Peak Phase Compass on Arcadians",
        font=pin(font),
        background=dict(image=pin(bg)),
        clock=clock,
        render_quality=dict(spatial_scale=1, temporal_samples=1, antialias=0),
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(start * rate),
            end_sample=round(end * rate),
            fade_seconds=0.025,
        ),
        layers=layers,
    )
    p = Project(data, root)
    write(root / "project.json", data)
    changed = set()
    comparisons = 0
    best = -1
    with closing(Compositor(p, layer_cache=False)) as c:
        for frame in range(0, p.frame_count, 7):
            image, _ = c.frame(frame)
            a, b = (c.frame_reports()[key]["phase_compass"]["hits"] for key in ("straight", "swing"))
            assert [(h["lane"], h["source_seconds"]) for h in a] == [
                (h["lane"], h["source_seconds"]) for h in b
            ]
            assert all(h["source_seconds"] <= p.source_time(frame) + 1e-9 for h in a)
            for straight, swung in zip(a, b):
                for row in (straight, swung):
                    if row["target_source_seconds"] is not None:
                        ms = (row["source_seconds"] - row["target_source_seconds"]) * 1000
                        assert abs(row["offset_ms"] - ms) < 1e-9
                if straight["offset_ms"] != swung["offset_ms"]:
                    changed.add((straight["lane"], straight["source_seconds"]))
            comparisons += 1
            score = sum(x["offset_ms"] != y["offset_ms"] for x, y in zip(a, b))
            if score > best:
                best, poster, pixels = score, frame, image.tobytes()
                image.save(output / "poster.png")
        assert len(changed) >= 3
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert cold.frame(poster)[0].tobytes() == pixels
    ffmpeg, ffprobe = binaries()
    render(
        p,
        output / "example",
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        preset="veryfast",
        crf=17,
        chunked=False,
        layer_cache=False,
    )
    video = output / "example/video.mp4"
    _, proof = decode(video, ffmpeg, ffprobe)
    assert proof["frames"] == FPS * DURATION and proof["fps"] == "60/1"
    assert any(s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"])
    receipt = dict(
        schema="framerudiments.peak-phase-compass-gallery.v1",
        status="passed",
        source=source,
        beat_grid_sha256=pin(beat_path)["sha256"],
        phase_status="estimated",
        sampled_frames=comparisons,
        changed_reference_pairs=sorted(changed),
        identical_source_hits=True,
        deterministic_cold_seek=True,
        video=proof,
    )
    write(output / "evidence.json", receipt)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Peak Phase Compass · FrameRudiments</title><style>body{max-width:1150px;margin:2em auto;"
        "padding:0 1em;background:#091524;color:#e6f5ff;font:17px/1.5 system-ui}video{width:100%}a{color:#66e6de}</style>"
        "<h1>Peak Phase Compass</h1><p>Recorded peak times stay fixed. Straight and 2:1 swing references "
        "give different signed offsets for the same performance. The original stereo Arcadians excerpt is used, "
        "with estimated beat phase and filtered master-audio lanes rather than separated stems.</p>"
        '<video controls playsinline poster="poster.png" src="example/video.mp4"></video>'
        '<p><a href="evidence.json">Source and timing checks</a> · <a href="../section-energy-map/">Section Energy Map</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--master", type=Path, help="Byte-identical local copy of the pinned demo master")
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master)

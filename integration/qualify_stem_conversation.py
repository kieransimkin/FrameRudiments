"""Qualify the native stem conversation view on a real pinned master excerpt."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from qualify_sonic_visualisers import ASSETS, DURATION, FPS, PALETTE, PEAK_AXES, decode, inputs, pin, write


def qualify(output, master):
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, recording, source = inputs(root, master)
    font = root / "labels.ttf"
    shutil.copyfile(os.environ["FRAMERUDIMENTS_TEST_FONT"], font)
    backing = root / "background.png"
    plate = Image.new("RGB", (960, 540), "#0b1828")
    draw = ImageDraw.Draw(plate)
    draw.text(
        (30, 17),
        "ARCADIANS  /  SOURCE-TIMED STEMLAB PEAKS",
        fill="#d4e8fa",
        font=ImageFont.load_default(size=22),
    )
    draw.text(
        (31, 512),
        "Four filtered master lanes, not isolated instrument stems.",
        fill="#adc4db",
        font=ImageFont.load_default(size=16),
    )
    plate.save(backing)
    rate = source["source_rate"]
    start, end = source["source_seconds"]
    cfg = dict(
        schema="framerudiments.project.v1",
        purpose="visualiser",
        width=960,
        height=540,
        fps=FPS,
        title="Stem conversation in Arcadians",
        background=dict(image=pin(backing)),
        font=pin(font),
        render_quality=dict(temporal_samples=1, spatial_scale=1, antialias=0),
        audio=dict(
            source=pin(audio),
            sample_rate=rate,
            start_sample=round(start * rate),
            end_sample=round(end * rate),
            fade_seconds=0.025,
        ),
        clock=dict(
            bpm=ASSETS["arcadians"][-1], authority="Demo tempo; view uses source seconds", status="estimated"
        ),
        layers=[
            dict(
                id="conversation",
                mode="stem-conversation",
                type="sonic-visualiser",
                bounds=[27, 50, 933, 501],
                palette=PALETTE,
                conversation=dict(
                    window_seconds=2.75, together_seconds=0.055, reply_seconds=0.55, gap_seconds=0.27
                ),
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
            )
        ],
    )
    data = root / "project.json"
    write(data, cfg)
    project = Project.load(data)
    hashes = set()
    confirmed = {key: set() for key in ("together", "replies", "onset_free_spans")}
    best = -1
    with closing(Compositor(project, layer_cache=False)) as comp:
        for frame in range(0, project.frame_count, 9):
            image, _ = comp.frame(frame)
            report = comp.frame_reports()["conversation"]["conversation"]
            now = project.source_time(frame)
            hashes.add(sha256(image.tobytes()).hexdigest())
            assert all(row["source_seconds"] <= now + 1e-9 for row in report["visible_hits"])
            for key, values in confirmed.items():
                for row in report[key]:
                    values.add(
                        (
                            row.get("start_seconds", row.get("from_seconds")),
                            row.get("end_seconds", row.get("to_seconds")),
                        )
                    )
            rating = len(report["together"]) * 3 + len(report["replies"]) + len(report["onset_free_spans"])
            if rating > best:
                best, poster, pixels = rating, frame, image.tobytes()
                image.save(output / "poster.png")
        assert all(confirmed.values()) and len(hashes) > 8
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(poster)[0].tobytes() == pixels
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
    _, evidence = decode(video, ffmpeg, ffprobe)
    assert evidence["frames"] == FPS * DURATION and evidence["fps"] == "60/1"
    assert any(s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"])
    proof = dict(
        schema="framerudiments.stem-conversation-gallery.v1",
        status="passed",
        source=source,
        poster_frame=poster,
        unique_sampled_frames=len(hashes),
        observed_source_time_pairs={key: sorted(values) for key, values in confirmed.items()},
        no_future_hits=True,
        deterministic_cold_seek=True,
        video=evidence,
    )
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Stem Conversation · FrameRudiments</title><style>body{max-width:960px;margin:2em auto;padding:0 1em;"
        "background:#0b1828;color:#eaf5fc;font:17px/1.5 system-ui}a{color:#66e6de}video{width:100%}</style>"
        "<h1>Stem Conversation</h1><p>Dots show actual peak times in the same Arcadians excerpt. "
        "A vertical mark groups nearby hits, a curved link joins adjacent groups on different lanes, "
        "and shading marks gaps between detected onsets, not silence.</p>"
        '<video controls playsinline poster="poster.png" src="example/video.mp4"></video>'
        "<p>The lanes are filtered master-audio proxies, not isolated instruments. The links "
        "illustrate timing, not musical intent.</p>"
        '<p><a href="evidence.json">Source and timing checks</a> · <a href="../mix-visualisers/">Four views of the mix</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(proof), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--master", type=Path, help="Byte-identical local copy of the pinned demo master")
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master)

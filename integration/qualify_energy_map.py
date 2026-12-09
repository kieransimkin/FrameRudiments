"""Qualify the native section Energy Map on a real pinned master excerpt."""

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
        "ARCADIANS  /  SAVED STEMLAB SPECTRUM",
        fill="#d4e8fa",
        font=ImageFont.load_default(size=22),
    )
    draw.text(
        (31, 512),
        "Authored listening windows  /  Low, mid and high are normalized display levels.",
        fill="#adc4db",
        font=ImageFont.load_default(size=16),
    )
    plate.save(backing)
    rate = source["source_rate"]
    start, end = source["source_seconds"]
    cues = root / "listening-windows.lrc"
    cues.write_text("[01:45.000]Window A\n[01:46.537]Window B\n[01:48.340]Window C\n", encoding="utf-8")
    cfg = dict(
        schema="framerudiments.project.v1",
        purpose="visualiser",
        width=960,
        height=540,
        fps=FPS,
        title="Section Energy Map in Arcadians",
        cues=pin(cues),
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
                id="energy",
                mode="section-energy-map",
                type="sonic-visualiser",
                bounds=[27, 48, 933, 500],
                palette=PALETTE,
                spectrum=dict(file=pin(recording)),
                energy_map=dict(sample_seconds=0.025, quiet_threshold=0.25),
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
    expected = {"Window A": 105.0, "Window B": 106.537, "Window C": 108.340}
    switches = []
    with closing(Compositor(project, layer_cache=False)) as comp:
        previous = None
        for frame in range(project.frame_count):
            image, _ = comp.frame(frame)
            state = comp.frame_reports()["energy"]["energy_map"]
            section = state["section"]
            if section["name"] != previous:
                now = project.source_time(frame)
                boundary = expected[section["name"]]
                assert section["start_seconds"] == boundary
                assert now >= boundary and (not frame or project.source_time(frame - 1) < boundary)
                switches.append(dict(frame=frame, section=section))
                previous = section["name"]
            if frame == 150:
                image.save(output / "poster.png")
                pixels = image.tobytes()
        assert len(switches) == 3
        assert any(abs(v) > 0.01 for v in switches[1]["section"]["delta"])
        assert comp.frame(150)[0].tobytes() == pixels
    with closing(Compositor(project, layer_cache=False)) as cold:
        assert cold.frame(150)[0].tobytes() == pixels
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
        schema="framerudiments.section-energy-gallery.v1",
        status="passed",
        source=source,
        authored_windows_not_inferred_sections=True,
        switches=switches,
        deterministic_cold_seek=True,
        video=evidence,
    )
    write(output / "evidence.json", proof)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Section Energy Map · FrameRudiments</title><style>body{max-width:960px;margin:2em auto;padding:0 1em;"
        "background:#0b1828;color:#eaf5fc;font:17px/1.5 system-ui}a{color:#66e6de}video{width:100%}</style>"
        "<h1>Section Energy Map</h1><p>Low, mid and high energy across one pinned Arcadians excerpt. "
        "The three windows are authored for comparison, not inferred musical sections. "
        "The moving playhead follows source seconds, and the footer compares each current window with the previous one.</p>"
        '<video controls playsinline poster="poster.png" src="example/video.mp4"></video>'
        "<p>Display levels are normalized within bands, not decibels or perceived loudness.</p>"
        '<p><a href="evidence.json">Source and cue timing checks</a> · <a href="../stem-conversation/">Stem Conversation</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(proof), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--master", type=Path, help="Byte-identical local copy of the pinned demo master")
    args = parser.parse_args()
    qualify(args.output.resolve(), args.master)

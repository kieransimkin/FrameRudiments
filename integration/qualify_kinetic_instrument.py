"""Render and fully decode the source-clocked kinetic MIDI sculpture."""

import argparse
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from qualify_spatial_score import decode, pin, projects, write
from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.render import render


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    source = dict(projects(inputs, include_percussion=True))["reading"]
    data = deepcopy(source.data)
    data.update(title="Kinetic MIDI sculpture", width=768, height=432)
    data["layers"] = [
        dict(
            id="machine",
            type="notes",
            view="kinetic-instrument",
            bounds=[0, 0, 768, 432],
            tracks=[1, 2, 3, 4],
            file=pin(inputs / "spatial-notes.json"),
            kinetic=dict(camera="orbit", orbit_seconds=9, track_instruments={"1": "strings"}),
        )
    ]
    path = inputs / "sculpture.json"
    write(path, data)
    project = Project.load(path)
    with closing(Compositor(project, layer_cache=False)) as c:
        c.frame(29)
        preview = c.frame_reports()["machine"]
        assert all(s["impact_seconds"] < 0.5 for s in preview["ringing_strikes"])
        image, _ = c.frame(30)
        image.convert("RGB").save(output / "poster.png")
        receipt = c.frame_reports()["machine"]
        assert receipt["marble_pixel_writes"] > 0 and receipt["incoming_marbles"] > 0
        assert (36, 0.5) not in {(n["key"], n["impact_seconds"]) for n in receipt["ringing_strikes"]}
        assert {(38, 0.5), (42, 0.5), (74, 0.5)} <= {
            (n["key"], n["impact_seconds"]) for n in receipt["ringing_strikes"]
        }
        c.frame(193)
        assert c.frame(30)[0].tobytes() == image.tobytes()
    ffmpeg, ffprobe = binaries()
    render(project, output / "sculpture", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
    video = output / "sculpture" / "video.mp4"
    _, proof = decode(video, ffmpeg, ffprobe)
    assert proof["frames"] == 240 and any(
        s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"]
    )
    evidence = dict(
        schema="framerudiments.kinetic-midi-gallery.v1",
        status="passed",
        source="original authored MIDI; deterministic synthesized pitched and percussion audio",
        tested_frame=30,
        frame_report=receipt,
        video=proof,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True
        ).strip(),
    )
    write(output / "evidence.json", evidence)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments kinetic MIDI sculpture</title><style>body{max-width:1040px;margin:2em auto;"
        "padding:0 1em;background:#0c1929;color:#ecf1fa;font:17px/1.5 system-ui}"
        "a{color:#73ded9}video{width:100%}</style><h1>Kinetic MIDI sculpture</h1>"
        "<p>Marbles touch the bell, string-bank or drum target at each source note onset. "
        "The soundtrack is the original synthetic MIDI fixture; the moving camera never changes its timing.</p>"
        '<video controls playsinline poster="poster.png" src="sculpture/video.mp4"></video>'
        '<p><a href="evidence.json">Native timing and export checks</a> · '
        '<a href="../midi-instruments/">Piano and guitar</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(evidence), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

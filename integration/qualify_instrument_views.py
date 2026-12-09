"""Render and verify native playable-position piano and guitar demos."""

import argparse
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from qualify_spatial_score import VIEWS as _SPATIAL, decode, pin, projects, write
from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.encoding import binaries, probe
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.render import render

VIEWS = {
    "piano": ("3D piano keyboard", [1, 2, 3], "keyboard-3d"),
    "guitar": ("3D guitar fretboard", [5], "guitar-3d"),
}


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    source = dict(projects(inputs))[next(iter(_SPATIAL))]
    ffmpeg, ffprobe = binaries()
    evidence, reports = {}, {}
    for name, (title, tracks, view) in VIEWS.items():
        data = deepcopy(source.data)
        data.update(title=title, width=640, height=360)
        instrument = {
            "camera": "orbit",
            "orbit_degrees": 19,
            "orbit_seconds": 8,
            "yaw_degrees": -9,
            "pitch_degrees": 44,
        }
        if name == "guitar":
            instrument["fingering"] = {"fret_count": 12}
        data["layers"] = [
            dict(
                id="instrument",
                type="notes",
                view=view,
                file=pin(inputs / "spatial-notes.json"),
                tracks=tracks,
                bounds=[0, 0, 640, 360],
                instrument=instrument,
            )
        ]
        if name == "piano":
            data["layers"][0]["note_range"] = [36, 81]
        path = inputs / f"{name}.json"
        write(path, data)
        p = Project.load(path)
        with closing(Compositor(p, layer_cache=False)) as c:
            before, _ = c.frame(75)
            before.convert("RGB").save(output / f"{name}.png")
            receipt = c.frame_reports()["instrument"]
            c.frame(141)
            assert c.frame(75)[0].tobytes() == before.tobytes()
            assert receipt["instrument_output_seconds"] == 1.25
            assert receipt["depth_pixel_writes"] > 0
            if name == "piano":
                assert receipt["pressed_keys"] == [43, 60, 64, 67, 76]
            else:
                positions = receipt["sounding_positions"]
                assert receipt["fingering_inferred"] and len(positions) == 1 and positions[0]["key"] == 69
                assert [64, 59, 55, 50, 45, 40][positions[0]["string"] - 1] + positions[0]["fret"] == 69
            reports[name] = receipt
        render(p, output / name, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
        video = output / name / "video.mp4"
        _, record = decode(video, ffmpeg, ffprobe)
        assert record["frames"] == 240
        assert any(s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"])
        evidence[name] = record
    assert reports["piano"]["source_sha256"] == reports["guitar"]["source_sha256"]
    proof = dict(
        schema="framerudiments.midi-instrument-gallery.v1",
        status="passed",
        source="original authored MIDI and synthetic audio; two selected parts of the same source",
        tested_frame=75,
        frame_reports=reports,
        videos=evidence,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True
        ).strip(),
    )
    write(output / "evidence.json", proof)
    figures = "\n".join(
        f'<figure><h2>{title}</h2><video controls playsinline preload="metadata" poster="{name}.png" src="{name}/video.mp4"></video></figure>'
        for name, (title, _, _) in VIEWS.items()
    )
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments 3D MIDI instruments</title><style>body{margin:2em auto;max-width:1040px;"
        "padding:0 1em;color:#ecf1fa;background:#0c1929;font:17px/1.5 system-ui}a{color:#73ded9}"
        "figure{margin:1em 0 2em}video{width:100%}</style><h1>3D MIDI instruments</h1>"
        "<p>One authored MIDI performance, two instruments. Play each native 60 fps view to see physical keys "
        "and suggested string/fret positions light up in perspective.</p>"
        + figures
        + '<p><a href="evidence.json">Frame checks and source evidence</a> · <a href="../spatial-score/">Walk-through score</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(proof), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

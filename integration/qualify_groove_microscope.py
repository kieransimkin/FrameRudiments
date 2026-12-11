"""Publish the same MIDI groove against straight and swung beat references."""

import argparse
from array import array
from contextlib import closing
import json
import math
from pathlib import Path
import sys
import wave

from qualify_note_suite import fixture
from qualify_spatial_score import decode, pin, write
from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.encoding import binaries, probe
from framerudiments.note_timeline import NoteTimeline
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.render import render

BEATS = (0, 0.5, 1, 1.5, 2, 2.44, 2.88, 3.32, 3.76, 4.20)
LANES = [
    {"name": "Kick", "keys": [36], "colour": "#67dece"},
    {"name": "Snare", "keys": [38], "colour": "#ffa979"},
    {"name": "Hi-hat", "keys": [42], "colour": "#a8ccff"},
]


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    data, _, _ = fixture(inputs)
    data.update(title="Groove microscope: one take, two references", width=960, height=540)
    hits = []
    for i, (at, after) in enumerate(zip(BEATS, BEATS[1:])):
        for key, t in [
            (42, at),
            (42, at + (after - at) * 2 / 3),
            (36 if i % 2 == 0 else 38, at + (0 if i == 0 else -0.014 if i % 2 == 0 else 0.023)),
        ]:
            if 0 <= t < 4:
                hits.append((t, key))
    rate = 48000
    samples = [0.0] * (rate * 4)
    for t, key in hits:
        start = round(t * rate)
        frequency = {36: 57, 38: 211, 42: 4431}[key]
        mix = {36: 0.42, 38: 0.31, 42: 0.12}[key]
        for j in range(min(3300, len(samples) - start)):
            phase = math.tau * frequency * j / rate
            shape = min(1, j / 45) * math.exp(-j / ({36: 1210, 38: 490, 42: 200}[key]))
            wavelet = math.sin(phase) + (0.26 * math.sin(phase * 1.637) if key != 36 else 0)
            samples[start + j] += mix * shape * wavelet
    pcm = array("h", (round(32767 * max(-1, min(1, value))) for value in samples))
    if sys.byteorder != "little":
        pcm.byteswap()
    sound = inputs / "timed-drum-cues.wav"
    with wave.open(str(sound), "wb") as fw:
        fw.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        fw.writeframes(pcm.tobytes())
    data["audio"]["source"] = pin(sound)
    grid = inputs / "reference-grid.json"
    write(grid, dict(beats=list(BEATS), source_sha256=pin(sound)["sha256"]))
    data["clock"] = dict(
        authority="authored variable-tempo demonstration grid", status="synthetic", beat_grid=pin(grid)
    )
    take = inputs / "groove-notes.json"
    NoteTimeline.from_notes(
        Project(data, inputs),
        [dict(key=key, start_seconds=t, end_seconds=t, velocity=82, channel=10) for t, key in hits],
        provenance={"kind": "authored offset and swung drum fixture"},
    ).write(take)
    reports, videos = {}, {}
    ffmpeg, ffprobe = binaries()
    for name, swing in [("straight", 0), ("swing", 1 / 3)]:
        data["layers"] = [
            dict(
                id="groove",
                type="notes",
                view="groove-microscope",
                file=pin(take),
                bounds=[0, 0, 960, 540],
                groove=dict(
                    time_mode="overview", subdivision=2, swing=swing, offset_limit_ms=92, lanes=LANES
                ),
            )
        ]
        spec = inputs / f"{name}.json"
        write(spec, data)
        p = Project.load(spec)
        with closing(Compositor(p, layer_cache=False)) as c:
            img, _ = c.frame(72)
            reference = c.frame_reports()["groove"]["hits"]
            by_key = {key: [record for record in reference if record["key"] == key] for key in (36, 38, 42)}
            assert by_key[36][1]["offset_ms"] == -14 and by_key[38][0]["offset_ms"] == 23
            assert abs(by_key[42][1]["offset_ms"] - (83.333333 if not swing else 0)) < 1e-6
            reports[name] = reference
            img.convert("RGB").save(output / f"{name}.png")
            before = img.tobytes()
            c.frame(191)
            assert c.frame(72)[0].tobytes() == before
        render(p, output / name, ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
        video = output / name / "video.mp4"
        _, proof = decode(video, ffmpeg, ffprobe)
        assert proof["frames"] == 240 and any(
            s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"]
        )
        videos[name] = proof
    assert [n["onset_seconds"] for n in reports["straight"]] == [n["onset_seconds"] for n in reports["swing"]]
    data = dict(
        schema="framerudiments.groove-microscope-gallery.v1",
        status="passed",
        source="original authored variable-tempo grid, timed MIDI taps and synthesized audio",
        beat_anchor_seconds=BEATS,
        reports=reports,
        videos=videos,
    )
    write(output / "evidence.json", data)
    figures = "\n".join(
        f'<section><h2>{title}</h2><video controls playsinline preload="metadata" '
        f'poster="{name}.png" src="{name}/video.mp4"></video></section>'
        for name, title in (("straight", "Straight reference"), ("swing", "2:1 swing reference"))
    )
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Groove microscope | FrameRudiments</title><style>body{max-width:1040px;margin:2em auto;"
        "padding:0 1em;background:#0c1929;color:#ecf1fa;font:17px/1.5 system-ui}"
        "a{color:#73ded9}video{width:100%}</style><h1>Groove microscope</h1>"
        "<p>One original drum take, two references. Compare a snare 23 ms late and swung hi-hats "
        "first against straight eighths, then against 2:1 swing. The notes and audio never move.</p>"
        + figures
        + '<p><a href="evidence.json">Exact hit offsets and export checks</a> · '
        '<a href="../voice-ribbons/">Voice-leading ribbons</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps({"status": "passed", "videos": videos}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

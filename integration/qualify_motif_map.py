"""Render the same four-note motif at its original pitch and two semitones higher."""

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

TAKE = (
    ((0.25, 0.5, 0.875, 1), (60, 64, 62, 67)),
    ((1.5, 1.75, 1.875, 2.25), (60, 64, 62, 67)),  # Same pitches, deliberately different rhythm.
    ((2.75, 3, 3.375, 3.5), (62, 66, 64, 69)),
)


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    data, _, _ = fixture(inputs)
    rate = 48000
    samples = [0.0] * (rate * 4)
    notes = []
    for times, keys in TAKE:
        for start, key in zip(times, keys):
            count = rate // 10
            notes.append(dict(start_seconds=start, end_seconds=start + count / rate, key=key, track=1))
            frequency = math.tau * 440 * 2 ** ((key - 69) / 12) / rate
            offset = round(start * rate)
            for i in range(count):
                env = min(1, i / 180, (count - i) / 900) * math.exp(-i / 4000)
                samples[offset + i] += (
                    0.43 * env * (math.sin(frequency * i) + 0.19 * math.sin(2 * frequency * i))
                )
    pcm = array("h", (round(32767 * x) for x in samples))
    if sys.byteorder != "little":
        pcm.byteswap()
    sound = inputs / "motif.wav"
    with wave.open(str(sound), "wb") as fw:
        fw.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        fw.writeframes(pcm.tobytes())
    data.update(title="One phrase, two pitches", width=960, height=540)
    data["audio"]["source"] = pin(sound)
    timeline = inputs / "melody.json"
    NoteTimeline.from_notes(Project(data, inputs), notes, provenance={"kind": "authored motif demo"}).write(
        timeline
    )
    data["layers"] = [
        dict(
            id="motif",
            type="notes",
            view="motif-map",
            file=pin(timeline),
            bounds=[0, 0, 960, 540],
            motif=dict(max_gap_seconds=0.4, grid_seconds=0.5),
        )
    ]
    path = inputs / "project.json"
    write(path, data)
    p = Project.load(path)
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(15)
        first = c.frame_reports()["motif"]["motif"]
        c.frame(90)
        assert c.frame_reports()["motif"]["motif"] is None
        c.frame(164)
        assert c.frame_reports()["motif"]["motif"] is None
        img, _ = c.frame(165)
        reprise = c.frame_reports()["motif"]["motif"]
        assert first["exemplar"] and first["first_key"] == 60 and first["start_seconds"] == 0.25
        assert (
            reprise["semitones"] == 2 and reprise["first_key"] == 62 and reprise["reference_seconds"] == 0.25
        )
        assert reprise["start_seconds"] == 2.75
        assert c.frame_reports()["motif"]["families"] == 1
        img.convert("RGB").save(output / "poster.png")
        c.frame(229)
        assert c.frame(165)[0].tobytes() == img.tobytes()
    ffmpeg, ffprobe = binaries()
    render(p, output / "example", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
    video = output / "example" / "video.mp4"
    _, proof = decode(video, ffmpeg, ffprobe)
    assert proof["frames"] == 240 and any(
        s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"]
    )
    receipt = dict(
        schema="framerudiments.motif-map-gallery.v1",
        status="passed",
        source="original authored MIDI-note timeline and synthesized audio",
        original=first,
        reprise=reprise,
        rejected_rhythm_at_seconds=1.5,
        video=proof,
    )
    write(output / "evidence.json", receipt)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments motif map</title><style>body{max-width:1040px;margin:2em auto;"
        "padding:0 1em;background:#0c1929;color:#ecf1fa;font:17px/1.5 system-ui}"
        "a{color:#73ded9}video{width:100%}</style><h1>MIDI motif map</h1>"
        "<p>The turquoise arc joins a four-note phrase at 0.25 seconds to its return at 2.75 seconds, "
        "two semitones higher. The middle phrase uses the original pitches but changes the rhythm, "
        "so it stays grey. All notes keep their original timing and pitch.</p>"
        '<video controls playsinline poster="poster.png" src="example/video.mp4"></video>'
        '<p><a href="evidence.json">Timing and match evidence</a> · <a href="../voice-ribbons/">Voice-leading ribbons</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

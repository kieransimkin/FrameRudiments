"""Render and verify a held-note / moving-melody voice-ribbon example."""

import argparse
from array import array
from contextlib import closing
import json
import math
from pathlib import Path
import sys
import wave

from qualify_spatial_score import decode, pin, write
from qualify_note_suite import fixture
from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.encoding import binaries, probe
from framerudiments.note_timeline import NoteTimeline
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.render import render

SCORE = (
    ("Bass", "#70b8f3", [(0, 1, 48), (1, 2, 45), (2, 3, 41), (3, 4, 43)]),
    ("Inner C", "#f4b36e", [(0, 3, 60), (3, 4, 59)]),
    ("Inner E", "#d3a6fb", [(0, 2, 64), (2, 3, 65), (3, 4, 62)]),
    ("Melody", "#6be8cd", [(0, 1, 67), (1, 3, 69), (3, 4, 67)]),
)


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    data, _, _ = fixture(inputs)
    rate = 48000
    samples = [0.0] * 192000
    notes, voices = [], []
    for track, (name, tint, intervals) in enumerate(SCORE, 1):
        voices.append(dict(name=name, tracks=[track], colour=tint))
        for start, end, key in intervals:
            notes.append(dict(key=key, start_seconds=start, end_seconds=end, track=track, velocity=91))
            frequency = math.tau * 440 * 2 ** ((key - 69) / 12) / rate
            count = (end - start) * rate
            offset = start * rate
            for i in range(count):
                env = min(1, i / 350, (count - i) / 1050)
                samples[offset + i] += (
                    0.155 * env * (math.sin(frequency * i) + 0.12 * math.sin(2 * frequency * i))
                )
    pcm = array("h", (round(32767 * x) for x in samples))
    if sys.byteorder != "little":
        pcm.byteswap()
    sound = inputs / "voices.wav"
    with wave.open(str(sound), "wb") as fw:
        fw.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        fw.writeframes(pcm.tobytes())
    data.update(title="Held inner voices and a moving melody", width=960, height=540)
    data["audio"]["source"] = pin(sound)
    note_path = inputs / "voices.json"
    NoteTimeline.from_notes(
        Project(data, inputs), notes, provenance={"kind": "authored four-voice demo"}
    ).write(note_path)
    data["layers"] = [
        dict(
            id="ribbons",
            type="notes",
            view="voice-ribbons",
            file=pin(note_path),
            bounds=[0, 0, 960, 540],
            ribbons={"time_mode": "overview", "voices": voices},
        )
    ]
    path = inputs / "project.json"
    write(path, data)
    p = Project.load(path)
    with closing(Compositor(p, layer_cache=False)) as c:
        c.frame(59)
        before = c.frame_reports()["ribbons"]["voices"]
        img, _ = c.frame(60)
        at = c.frame_reports()["ribbons"]["voices"]
        assert [v["active_keys"] for v in before] == [[48], [60], [64], [67]]
        assert [v["active_keys"] for v in at] == [[45], [60], [64], [69]]
        assert at[1]["movements"] == at[2]["movements"] == []
        assert at[3]["movements"] == [dict(from_key=67, to_key=69, semitones=2, seconds=1.0, gap_seconds=0.0)]
        poster = img.tobytes()
        img.convert("RGB").save(output / "poster.png")
        c.frame(194)
        assert c.frame(60)[0].tobytes() == poster
    ffmpeg, ffprobe = binaries()
    render(p, output / "example", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
    video = output / "example" / "video.mp4"
    _, proof = decode(video, ffmpeg, ffprobe)
    assert proof["frames"] == 240 and any(
        s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"]
    )
    receipt = dict(
        schema="framerudiments.voice-ribbons-gallery.v1",
        status="passed",
        source="original authored four-voice MIDI-note timeline and synthesized audio",
        transition_frame=60,
        before=before,
        at=at,
        video=proof,
    )
    write(output / "evidence.json", receipt)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments voice-leading ribbons</title><style>body{max-width:1040px;margin:2em auto;"
        "padding:0 1em;background:#0c1929;color:#ecf1fa;font:17px/1.5 system-ui}"
        "a{color:#73ded9}video{width:100%}</style><h1>Voice-leading ribbons</h1>"
        "<p>At one second, C4 and E4 stay in their original octaves while the melody moves from G4 to A4. "
        "Each line is a supplied monophonic voice. The recording is an original synthesized demo.</p>"
        '<video controls playsinline poster="poster.png" src="example/video.mp4"></video>'
        '<p><a href="evidence.json">Pitch and timing checks</a> · <a href="../midi-harmony/">Harmonic lattice</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

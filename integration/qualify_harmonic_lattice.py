"""Render an audible native harmony progression and check timed class transitions."""

import argparse
from array import array
from contextlib import closing
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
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

CHORDS = ((48, 60, 64, 67), (45, 60, 64, 69), (41, 60, 65, 69), (43, 59, 62, 67))
SHARED = ([], [0, 4], [0, 9], [])
NAMES = ("C", "Am", "F", "G")


def make_project(output):
    inputs = output / "inputs"
    data, _, _ = fixture(inputs)
    sound = inputs / "progression.wav"
    rate = 48000
    pcm = array("h")
    for chord in CHORDS:
        rates = [math.tau * 440 * 2 ** ((key - 69) / 12) / rate for key in chord]
        for sample in range(rate):
            envelope = min(1, sample / 260, (rate - sample) / 800)
            value = sum(math.sin(f * sample) + 0.12 * math.sin(2 * f * sample) for f in rates)
            pcm.append(round(2450 * envelope * value))
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(sound), "wb") as fw:
        fw.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        fw.writeframes(pcm.tobytes())
    data = deepcopy(data)
    data.update(title="Common tones in a 3D harmonic lattice", width=768, height=432)
    data["audio"]["source"] = pin(sound)
    note_path = inputs / "harmony-notes.json"
    notes = [
        dict(key=key, start_seconds=i, end_seconds=i + 1, velocity=86 + 3 * j, track=1)
        for i, chord in enumerate(CHORDS)
        for j, key in enumerate(chord)
    ]
    NoteTimeline.from_notes(
        Project(data, inputs), notes, provenance={"kind": "authored demo progression"}
    ).write(note_path)
    data["layers"] = [
        dict(
            id="harmony",
            type="notes",
            view="harmonic-lattice",
            bounds=[0, 0, 768, 432],
            file=pin(note_path),
            harmony={"camera": "orbit", "orbit_seconds": 8, "height_by": "voices"},
        )
    ]
    path = inputs / "harmony.json"
    write(path, data)
    return Project.load(path)


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    p = make_project(output)
    reports = []
    with closing(Compositor(p, layer_cache=False)) as c:
        for i, (chord, sharing) in enumerate(zip(CHORDS, SHARED)):
            img, _ = c.frame(i * 60)
            state = c.frame_reports()["harmony"]
            assert state["common_pitch_classes"] == sharing
            assert state["sounding_pitch_classes"] == sorted({k % 12 for k in chord})
            assert state["last_change_seconds"] == i
            reports.append(dict(time_seconds=i, authored_chord=NAMES[i], state=state))
            if i == 1:
                img.convert("RGB").save(output / "poster.png")
                original = img.tobytes()
        assert c.frame(60)[0].tobytes() == original
    ffmpeg, ffprobe = binaries()
    render(p, output / "lattice", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
    video = output / "lattice" / "video.mp4"
    _, proof = decode(video, ffmpeg, ffprobe)
    assert proof["frames"] == 240 and any(
        s["codec_type"] == "audio" for s in probe(video, ffprobe)["streams"]
    )
    evidence = dict(
        schema="framerudiments.harmonic-lattice-gallery.v1",
        status="passed",
        source="authored progression with original synthetic audio",
        timeline=reports,
        video=proof,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True
        ).strip(),
    )
    write(output / "evidence.json", evidence)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments harmonic lattice</title><style>body{max-width:1040px;margin:2em auto;"
        "padding:0 1em;background:#0c1929;color:#ecf1fa;font:17px/1.5 system-ui}"
        "a{color:#73ded9}video{width:100%}</style><h1>Harmonic lattice</h1>"
        "<p>In the original C → Am → F → G example, gold marks shared pitch classes, blue marks arrivals "
        "and purple marks recently departed notes. The input supplies the progression; the renderer never guesses a chord name.</p>"
        '<video controls playsinline poster="poster.png" src="lattice/video.mp4"></video>'
        '<p><a href="evidence.json">Native timing and export checks</a> · <a href="../spatial-score/">Walk-through score</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(evidence), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

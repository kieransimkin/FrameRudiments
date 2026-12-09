"""Render a calibrated fretboard example; real-photo profiles are private by default."""

import argparse
from array import array
from contextlib import closing
import json
import math
from pathlib import Path
import shutil
import sys
import wave

from PIL import Image, ImageDraw
from qualify_note_suite import fixture
from qualify_spatial_score import decode, pin, write
from framerudiments import Project
from framerudiments.compositor import Compositor
from framerudiments.encoding import binaries, probe
from framerudiments.note_timeline import NoteTimeline
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.render import render


def demo_profile(inputs):
    # Keep a self-contained synthetic control beside the public reference photo.
    from framerudiments.note_photo_fretboard import Perspective, scale_distance

    target = inputs / "synthetic-board.png"
    image = Image.new("RGB", (960, 540), "#192430")
    draw = ImageDraw.Draw(image)
    coords = ((0.10, 0.30), (0.9, 0.32), (0.91, 0.71), (0.13, 0.63))
    project = Perspective.create(coords)

    def point(u, v):
        x, y = project(u, v)
        return x * 960, y * 540

    draw.polygon([point(0, 0), point(1, 0), point(1, 1), point(0, 1)], fill="#423022")
    for fret in range(13):
        u = scale_distance(fret, 0) / scale_distance(12, 0)
        draw.line((point(u, 0), point(u, 1)), fill="#dcd6c7", width=5 if fret == 0 else 2)
    for s in range(4):
        v = s / 3
        draw.line((point(0, v), point(1, v)), fill="#c2bca7", width=2 + s)
    image.save(target)
    return dict(
        title="Synthetic fretboard calibration",
        photo=str(target),
        landmarks=[
            dict(fret=0, first=list(coords[0]), last=list(coords[3])),
            dict(fret=12, first=list(coords[1]), last=list(coords[2])),
        ],
        tuning=[43, 38, 33, 28],
        fret_count=12,
        cues=[[4, 0], [4, 3], [3, 0], [3, 2], [2, 0], [2, 2], [1, 0], [1, 4]],
    )


def qualify(output, profile_path=None, *, public_reference=False):
    temporary_preflight(output.parent)
    output.mkdir()
    inputs = output / "inputs"
    data, _, _ = fixture(inputs)
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path else demo_profile(inputs)
    original = Path(profile["photo"])
    if not original.is_absolute() and profile_path:
        original = profile_path.parent / original
    if profile_path:
        copied = inputs / ("instrument" + original.suffix.lower())
        shutil.copyfile(original, copied)
    else:
        copied = original
    photo = pin(copied)
    expected_sha = profile.get("photo_sha256")
    if (public_reference or expected_sha is not None) and photo["sha256"] != expected_sha:
        raise ValueError("Demo photograph hash does not match the pinned calibration")
    tuning = profile["tuning"]
    capo = profile.get("capo", 0)
    notes, positions = [], []
    rate = 48000
    samples = [0] * 192000
    cues = profile["cues"]
    if not 1 <= len(cues) <= 16:
        raise ValueError("Expected 1..16 demo cues")
    for i, (string, fret) in enumerate(cues):
        key = tuning[string - 1] + capo + fret
        start = i / len(cues) * 4
        duration = min(0.43, 3.65 / len(cues))
        notes.append(dict(key=key, start_seconds=start, end_seconds=start + duration, velocity=92))
        positions.append(dict(note_index=i, string=string, fret=fret))
        phase = math.tau * 440 * 2 ** ((key - 69) / 12) / rate
        count = round(duration * rate)
        for j in range(count):
            a = min(1, j / 140, (count - j) / 1100) * math.exp(-j / (rate * 0.28))
            samples[round(start * rate) + j] = round(
                5400 * a * (math.sin(phase * j) + 0.20 * math.sin(2 * phase * j))
            )
    pcm = array("h", samples)
    if sys.byteorder != "little":
        pcm.byteswap()
    sound = inputs / "demo.wav"
    with wave.open(str(sound), "wb") as fw:
        fw.setparams((1, 2, rate, len(pcm), "NONE", "not compressed"))
        fw.writeframes(pcm.tobytes())
    data.update(title=profile["title"], width=960, height=540)
    data["audio"]["source"] = pin(sound)
    note_path = inputs / "photo-notes.json"
    NoteTimeline.from_notes(
        Project(data, inputs),
        notes,
        provenance={"kind": "authored calibration demonstration; not a transcription"},
    ).write(note_path)
    fret = dict(
        photo=photo,
        landmarks=profile["landmarks"],
        fingering=dict(
            notes_sha256=pin(note_path)["sha256"],
            tuning=tuning,
            positions=positions,
            fret_count=profile["fret_count"],
            capo=capo,
        ),
    )
    for key in ("crop", "fit", "string_offsets", "marker_size"):
        if key in profile:
            fret[key] = profile[key]
    data["layers"] = [
        dict(
            id="photo",
            type="notes",
            view="photo-fretboard",
            bounds=[0, 0, 960, 540],
            file=pin(note_path),
            photo_fretboard=fret,
        )
    ]
    path = inputs / "project.json"
    write(path, data)
    p = Project.load(path)
    checks = []
    with closing(Compositor(p, layer_cache=False)) as c:
        for i, (string, fret_number) in enumerate(cues):
            frame = math.ceil(notes[i]["start_seconds"] * 60) + 2
            img, _ = c.frame(frame)
            report = c.frame_reports()["photo"]
            assert not report["off_camera_positions"], report
            assert len(report["photo_positions"]) == 1
            found = report["photo_positions"][0]
            assert (found["string"], found["fret"]) == (string, fret_number)
            checks.append(dict(frame=frame, **found))
            if i == min(3, len(cues) - 1):
                img.convert("RGB").save(output / "poster.png")
                baseline = img.tobytes()
                test_frame = frame
        assert c.frame(test_frame)[0].tobytes() == baseline
    ffmpeg, ffprobe = binaries()
    render(p, output / "example", ffmpeg=ffmpeg, ffprobe=ffprobe, preset="veryfast", crf=16)
    _, proof = decode(output / "example" / "video.mp4", ffmpeg, ffprobe)
    assert proof["frames"] == 240
    assert any(
        s["codec_type"] == "audio" for s in probe(output / "example" / "video.mp4", ffprobe)["streams"]
    )
    evidence = dict(
        schema="framerudiments.photo-fretboard-demo.v1",
        status="passed",
        photo_type=(
            "supplied public-gallery reference image"
            if public_reference
            else "supplied private image"
            if profile_path
            else "synthetic calibration target"
        ),
        photo_sha256=photo["sha256"],
        audio="original synthesized demonstration notes; not a song transcription",
        marks=checks,
        video=proof,
    )
    write(output / "evidence.json", evidence)
    if not profile_path:
        write_index(output)
    print(json.dumps(evidence), flush=True)


def write_index(output, *, include_squier=False):
    squier = (
        '<section id="purple-squier"><h2>Purple Squier Stratocaster</h2>'
        "<p>Kieran’s supplied guitar photo, shown horizontally. Watch the markers travel "
        "from the open low E to fret 17 on the high E.</p>"
        '<video controls playsinline preload="metadata" poster="squier/poster.png" '
        'src="squier/example/video.mp4"></video>'
        '<p><a href="squier/evidence.json">Squier timing and projection checks</a></p></section>'
        if include_squier
        else ""
    )
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>Photo fretboard | FrameRudiments</title><style>body{background:#0c1929;color:#e8f4ff;"
        "font:17px system-ui;max-width:1040px;margin:3em auto;padding:0 1em}video{width:100%}a{color:#86e1d1}"
        "section{margin:2em 0}</style><h1>Calibrated photo fretboard</h1>"
        "<p>The labels are string:fret. The audio uses original synthesized demo notes.</p>"
        '<section id="synthetic"><h2>Synthetic calibration board</h2>'
        '<video controls playsinline preload="metadata" poster="poster.png" src="example/video.mp4"></video>'
        '<p><a href="evidence.json">Synthetic timing and projection checks</a></p></section>'
        + squier
        + "</html>\n",
        encoding="utf-8",
    )


def qualify_public_gallery(output):
    profile = (
        Path(__file__).resolve().parent / "gallery-fixtures/photo-fretboard/purple-squier-stratocaster.json"
    )
    qualify(output)
    qualify(output / "squier", profile, public_reference=True)
    write_index(output, include_squier=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--profile", type=Path, help="private profile; no public index is generated")
    source.add_argument("--public-gallery", action="store_true", help="qualify both public gallery clips")
    args = parser.parse_args()
    if args.public_gallery:
        qualify_public_gallery(args.output.resolve())
    else:
        qualify(args.output.resolve(), args.profile.resolve() if args.profile else None)

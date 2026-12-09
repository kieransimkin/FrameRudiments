"""Publish native depth-tested fixed and orbit spatial note scores."""

import argparse
from array import array
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import shutil
import sys
from time import perf_counter
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from framerudiments import Project  # noqa: E402
from framerudiments.compositor import Compositor  # noqa: E402
from framerudiments.encoding import binaries, probe  # noqa: E402
from framerudiments.layer_frame_cache import LayerFrameCache  # noqa: E402
from framerudiments.midi_notes import import_midi_notes  # noqa: E402
from framerudiments.preview_stream_profile import temporary_preflight  # noqa: E402
from framerudiments.render import render  # noqa: E402
from qualify_note_suite import decode, fixture, write  # noqa: E402

VIEWS = {"reading": "Fixed reading camera", "orbit": "Orbiting camera"}


def pin(path):
    return dict(path=path.name, sha256=sha256(path.read_bytes()).hexdigest())


def projects(directory, *, include_percussion=False):
    data, take, _ = fixture(directory)
    # Original, non-model synthetic audio tied to the exact same MIDI intervals.
    rate, count = 48000, 192000
    samples = [0.0] * count
    for n in take.notes:
        if n.track == 4:
            if include_percussion:
                start = round(n.start_seconds * rate)
                knock = {36: 75, 38: 180, 42: 7100}.get(n.key, 210)
                gain = 0.15 * n.velocity / 127
                for i in range(min(count - start, round(0.11 * rate))):
                    t = i / rate
                    click = math.sin(math.tau * knock * t) * math.exp(-t * (67 if n.key == 42 else 32))
                    samples[start + i] += gain * click * min(1, i / 20)
            continue
        a, b = round(n.start_seconds * rate), min(count, round(n.end_seconds * rate))
        pitch = 440 * 2 ** ((n.key - 69) / 12)
        gain = 0.07 * n.velocity / 127
        for i in range(a, b):
            t = (i - a) / rate
            envelope = min(1, (i - a) / 320, (b - i) / 1400)
            samples[i] += (
                gain * envelope * (math.sin(math.tau * pitch * t) + 0.17 * math.sin(math.tau * 2 * pitch * t))
            )
    pcm = array("h", (round(max(-1, min(1, x)) * 32767) for x in samples))
    if sys.byteorder != "little":
        pcm.byteswap()
    audio = directory / "synth.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, rate, count, "NONE", "not compressed"))
        out.writeframes(pcm.tobytes())
    data["audio"]["source"] = pin(audio)
    data["title"] = "Four parts in depth"
    data["width"], data["height"] = 768, 432
    take = import_midi_notes(
        Project(data, directory), pin(directory / "authored-parts.mid"), offset_seconds=0
    )
    path = directory / "spatial-notes.json"
    take.write(path)
    for view in VIEWS:
        item = deepcopy(data)
        mode = "fixed" if view == "reading" else "orbit"
        spatial = dict(camera=mode, time_mode="overview", yaw_degrees=-28, pitch_degrees=19)
        if mode == "orbit":
            spatial.update(orbit_degrees=22, orbit_seconds=8)
        item["layers"] = [
            dict(
                id="space",
                type="notes",
                view="spatial-score",
                file=pin(path),
                bounds=[0, 0, data["width"], data["height"]],
                tracks=[1, 2, 3, 5],
                spatial=spatial,
            )
        ]
        write(directory / f"{view}.json", item)
        yield view, Project.load(directory / f"{view}.json")


def qualify(output):
    temporary_preflight(output.parent)
    output.mkdir()
    ffmpeg, ffprobe = binaries()
    evidence, reports = {}, {}
    cases = dict(projects(output / "inputs"))
    start = perf_counter()
    with closing(LayerFrameCache(output / "layer-cache")) as cache:
        for name, project in cases.items():
            with (
                closing(Compositor(project, layer_cache=cache)) as owned,
                closing(Compositor(project, layer_cache=False)) as reference,
            ):
                for frame in (0, 75, 135, 75):
                    image, _ = owned.frame(frame)
                    assert image.tobytes() == reference.frame(frame)[0].tobytes()
                    owned_report = owned.frame_reports()["space"]
                    assert owned_report["playhead_output_seconds"] == frame / 60
                    assert owned_report["depth_pixel_writes"] > 0
                image.convert("RGB").save(output / f"{name}.png")
                reports[name] = owned_report
        assert reports["reading"]["planes"] == reports["orbit"]["planes"]
        assert len(reports["reading"]["planes"]) == 4
        assert reports["reading"]["camera_yaw_degrees"] != reports["orbit"]["camera_yaw_degrees"]
        estimate = (perf_counter() - start) / 16 * 480 * 2.25
        assert estimate < 720, f"Foreground render estimate exceeds bounded gallery: {estimate:g}s"
        for name, project in cases.items():
            render(
                project,
                output / name,
                ffmpeg=ffmpeg,
                ffprobe=ffprobe,
                preset="veryfast",
                crf=16,
                layer_cache=cache,
            )
            video = output / name / "video.mp4"
            _, proof = decode(video, ffmpeg, ffprobe)
            assert proof["frames"] == 240
            streams = probe(video, ffprobe)["streams"]
            assert any(stream["codec_type"] == "audio" for stream in streams)
            evidence[name] = proof
    shutil.rmtree(output / "layer-cache")
    proof = dict(
        schema="framerudiments.spatial-score-gallery.v1",
        status="passed",
        views=evidence,
        frame_75=reports,
        cached_seek_comparisons=8,
        source="original authored MIDI and deterministic synthesized audio; no real song",
        compare="same source notes and playhead, two cameras",
        estimated_seconds=estimate,
    )
    write(output / "evidence.json", proof)
    figures = "\n".join(
        f'<figure><h2>{title}</h2><video controls playsinline preload="metadata" poster="{name}.png" src="{name}/video.mp4"></video></figure>'
        for name, title in VIEWS.items()
    )
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>FrameRudiments spatial MIDI score</title><style>body{margin:2em auto;max-width:1040px;"
        "padding:0 1em;color:#ecf1fa;background:#0c1929;font:17px/1.5 system-ui}"
        "a{color:#74ded7}figure{margin:1em 0 2em}video{width:100%}</style>"
        "<h1>Walk-through MIDI score</h1><p>Same original four-part MIDI and synthesized audio, two cameras. "
        "Each track is a separate depth plane. Solid bars represent note duration and the pale frame is the playhead.</p>"
        + figures
        + '<p><a href="evidence.json">Native rendering and playback checks</a> · '
        '<a href="../note-suite/">Other note visualisations</a></p></html>\n',
        encoding="utf-8",
    )
    print(json.dumps(proof), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    qualify(parser.parse_args().output.resolve())

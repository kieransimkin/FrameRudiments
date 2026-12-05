"""Render actual StemLab FFT/peak recordings and native-motion water at 60 fps."""
import argparse
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import time
import wave

from framerudiments import Compositor, Project, render
from framerudiments.demo import create_demo
from framerudiments.io import sha256, write_json


def create_inputs(output, font, stemlab_python, reuse_analysis=None):
    path = create_demo(output / "inputs", font, width=960, height=540)
    source = path.parent / "tone.wav"
    pcm = bytearray()
    for sample in range(48000 * 4):
        seconds = sample / 48000
        pulse = math.exp(-9 * (seconds % .5))
        bass = (.08 + .56 * pulse) * math.sin(2 * math.pi * 110 * seconds)
        high = (.04 + .24 * (1 - pulse)) * math.sin(2 * math.pi * 1800 * seconds)
        value = round(30000 * (bass + high) * min(1, seconds / .01, (4 - seconds) / .01))
        pcm.extend(struct.pack("<hh", value, value))
    with wave.open(str(source), "wb") as handle:
        handle.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        handle.writeframes(pcm)
    commands = []
    recordings = {}
    for name, extra in (
        ("fft", ["--frequency-bands", "16", "--frequency-max", "4000"]),
        ("peaks", ["--axis", "peak=master", "--mode", "peak"]),
    ):
        destination = output / name
        command = [str(stemlab_python), "-X", "utf8", "-m", "stemlab", "record-rudiment",
                   str(source), "--output", str(destination), "--bpm", "120", "--bpm-confirmed",
                   "--beat-zero", "0", "--normalize", "global", "--no-harness", "--name", name, *extra]
        if reuse_analysis is None:
            subprocess.run(command, check=True, timeout=180)
        else:
            previous = reuse_analysis / name
            saved = json.loads((previous / "report.json").read_text(encoding="utf-8"))
            if [row["sha256"] for row in saved["sources"]] != [sha256(source)]:
                raise ValueError("Reused analysis does not match the exact synthetic source")
            relative = Path(saved["candidates"][0]["file"])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Unsafe saved recording path")
            (destination / relative).parent.mkdir(parents=True)
            shutil.copyfile(previous / relative, destination / relative)
            shutil.copyfile(previous / "report.json", destination / "report.json")
        commands.append(dict(command=command, executed=reuse_analysis is None,
                             reused_from=str(reuse_analysis) if reuse_analysis is not None else None))
        report = json.loads((destination / "report.json").read_text(encoding="utf-8"))
        recordings[name] = destination / report["candidates"][0]["file"]

    def driver(name, axis, target, interval, label):
        file = recordings[name]
        return dict(id=label, motion=dict(kind="recording", file=dict(
            path=str(file.relative_to(output)).replace("\\", "/"), sha256=sha256(file))),
            axis=axis, target="style." + target, range=interval, curve="linear", smoothing_frames=2)

    bass = driver("fft", "band_000", "amplitude", [.05, 1.5], "bass-height")
    peak = driver("peaks", "peak", "amplitude", [.05, 1.5], "peak-height")
    named = dict(id="native-height", motion=dict(kind="named", pattern="bounce", rate=.5),
                 axis="x", target="style.amplitude", range=[.05, 1.5], smoothing_frames=2)
    chop = driver("fft", "band_007", "choppiness", [.05, .65], "high-chop")
    wind = dict(id="native-wind", motion=dict(kind="named", pattern="circle", rate=.125),
                axis="x", target="style.wind_direction", range=[-35, 35], smoothing_frames=2)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(fps=60, purpose="visualiser", title="Source-driven water modulation",
                render_quality={"enabled": False}, layers=[], identity=[], background={"colour": "#102033"})
    for key in ("captions", "lyrics", "canonical_lyrics", "cues"):
        data.pop(key, None)
    data["audio"].update(source=dict(path="inputs/tone.wav", sha256=sha256(source)), fade_seconds=0)
    for index, (label, mods) in enumerate((
        ("STEMLAB FFT / bass to height", [bass]),
        ("STEMLAB PEAKS / level to height", [peak]),
        ("DANCERUDIMENTS / bounce to height", [named]),
        ("COMBINED / bass + high band + wind", [bass, chop, wind]),
    )):
        x, y = (index % 2) * 480, (index // 2) * 270
        data["layers"].append(dict(
            id="water-" + str(index), type="material", kind="water", method="fft",
            bounds=[x, y, x + 480, y + 270],
            style=dict(seed=17, grid=64, horizon=.22, camera_height=4, transmission=.25),
            modulations=mods))
        data["identity"].append(dict(text=label, style=dict(
            box=[x + 12, y + 8, x + 468, y + 48], font_size=20, min_font_size=16,
            colour="#f5f1e8", panel="#081120dd")))
    data["notes"] = (
        "Synthetic pulsed 110 Hz + 1800 Hz fixture, actual StemLab exports and native DanceRudiments. "
        "No artist audio, inferred musical timing or physical water claim. Ocean FFT and audio FFT are separate.")
    project_path = output / "project.json"
    write_json(project_path, data)
    write_json(output / "analysis-commands.json", commands)
    return project_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--stemlab-python", type=Path, required=True)
    parser.add_argument("--reuse-analysis", type=Path,
                        help="Reuse source-hash-matching exports from an earlier demo")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = Project.load(create_inputs(output, args.font, args.stemlab_python, args.reuse_analysis))
    compositor = Compositor(project)
    try:
        started = time.monotonic()
        for frame in range(12):
            compositor.frame(frame)
        estimate = (time.monotonic() - started) / 12 * project.frame_count
        if estimate > 900:
            raise RuntimeError("Preflight exceeds 15 minutes; use an owned OS scheduler")
        write_json(output / "ownership.json", dict(owner="active caller", estimated_seconds=estimate,
                                                  frames=project.frame_count, fps=60))
        compositor.frame(90)[0].save(output / "water-modulation.png")
        write_json(output / "native-evidence.json", compositor.evidence())
    finally:
        compositor.close()
    result = output / "render"
    render(project, result, ffmpeg=args.ffmpeg, preset="veryfast", crf=18)
    checksum = subprocess.run([args.ffmpeg, "-v", "error", "-i", str(result / "video.mp4"),
                               "-map", "0:v:0", "-an", "-f", "framemd5", "-"],
                              capture_output=True, check=True, text=True).stdout
    frames = [row.split(",")[-1].strip() for row in checksum.splitlines() if row and not row.startswith("#")]
    if len(frames) != 240 or len(set(frames)) != 240:
        raise RuntimeError("Expected 240 distinct decoded frames")
    write_json(output / "decoded-evidence.json", dict(frames=len(frames), distinct=len(set(frames)), fps=60,
                                                     video_sha256=sha256(result / "video.mp4")))


if __name__ == "__main__":
    main()

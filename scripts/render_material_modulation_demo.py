"""Demonstrate actual source-bound FFT, peak and native-motion weather/fire."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time

from framerudiments import Compositor, Project, render
from framerudiments.demo import create_demo
from framerudiments.io import sha256, write_json


def prepare(output, previous, font):
    """Reuse a previously verified water demo; never run an analysis/model."""
    saved = json.loads((previous / "project.json").read_text(encoding="utf-8"))
    source = previous / saved["audio"]["source"]["path"]
    if sha256(source) != saved["audio"]["source"]["sha256"]:
        raise ValueError("Saved demo audio hash changed")
    path = create_demo(output / "inputs", font, width=960, height=540)
    shutil.copyfile(source, path.parent / "tone.wav")
    refs = {row["motion"]["file"]["path"]: row["motion"]["file"]["sha256"]
            for layer in saved["layers"] for row in layer.get("modulations", [])
            if row.get("motion", {}).get("kind") == "recording"}
    recordings = {}
    for name in ("fft", "peaks"):
        report = json.loads((previous / name / "report.json").read_text(encoding="utf-8"))
        if [row["sha256"] for row in report["sources"]] != [sha256(source)]:
            raise ValueError("Analysis source does not match the exact audio")
        relative = Path(name) / report["candidates"][0]["file"]
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Unsafe saved recording path")
        if sha256(previous / relative) != refs.get(relative.as_posix()):
            raise ValueError("Saved recording differs from its verified project pin")
        destination = output / relative
        destination.parent.mkdir(parents=True)
        shutil.copyfile(previous / relative, destination)
        shutil.copyfile(previous / name / "report.json", output / name / "report.json")
        recordings[name] = destination

    def driver(name, axis, target, interval, label):
        file = recordings[name]
        return dict(id=label, motion=dict(kind="recording", file=dict(
            path=file.relative_to(output).as_posix(), sha256=sha256(file))),
            axis=axis, target="style." + target, range=interval, curve="linear", smoothing_frames=3)

    def named(target, interval):
        return dict(id="native", motion=dict(kind="named", pattern="circle", rate=.125),
                    axis="x", target="style." + target, range=interval, smoothing_frames=3)

    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(fps=60, purpose="visualiser", title="Music-driven weather and fire",
                render_quality={"enabled": False}, layers=[], identity=[], background={"colour": "#102033"})
    for key in ("captions", "lyrics", "canonical_lyrics", "cues"):
        data.pop(key, None)
    data["audio"].update(source=dict(path="inputs/tone.wav", sha256=sha256(source)), fade_seconds=0)
    scenes = [
        ("rain", "RAIN / FFT density + peak streaks + native wind", {},
         [driver("fft", "band_000", "density", [.08, .95], "bass"),
          driver("peaks", "peak", "shutter_seconds", [.001, .025], "peak"), named("wind", [-12, 12])]),
        ("fog", "FOG / FFT density + peak drive + native contrast", {},
         [driver("fft", "band_000", "density", [.2, 1], "bass"),
          driver("peaks", "peak", "drive", [.4, 1], "peak"), named("contrast", [.65, 2])]),
        ("snow", "SNOW / FFT density + peak size + native drive", {"count": 480},
         [driver("fft", "band_000", "density", [.1, 1], "bass"),
          driver("peaks", "peak", "particle_size", [.5, 2.4], "peak"), named("drive", [.35, 1])]),
        ("fire", "FIRE / FFT height + peak glow + native warmth", {"resolution": .5},
         [driver("fft", "band_000", "flame_height", [.15, .9], "bass"),
          driver("peaks", "peak", "glow", [.1, 1.8], "peak"), named("warmth", [.1, 1])]),
    ]
    for index, (kind, label, style, mods) in enumerate(scenes):
        x, y = (index % 2) * 480, (index // 2) * 270
        data["layers"].append(dict(id=kind, type="material", kind=kind,
            bounds=[x, y, x + 480, y + 270], style={"seed": 17, **style}, modulations=mods))
        data["identity"].append(dict(text=label, style=dict(
            box=[x + 10, y + 8, x + 470, y + 48], font_size=18, min_font_size=14,
            colour="#f5f1e8", panel="#081120dd")))
    data["notes"] = (
        "Synthetic pulsed 110 Hz + 1800 Hz source, previously exported by StemLab, "
        "reused with exact source and recording pins. Native DanceRudiments circle. "
        "No artist audio, new analysis, inferred musical timing or physical weather/combustion claim.")
    destination = output / "project.json"
    write_json(destination, data)
    write_json(output / "analysis-reuse.json", dict(audio_sha256=sha256(source), recordings=refs,
        analysis_executed=False, normalization="bipolar affine -1 silence / +1 reference; linear curve"))
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--analysis-demo", type=Path, required=True,
                        help="Verified output of render_water_modulation_demo.py")
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--ffmpeg", required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = Project.load(prepare(output, args.analysis_demo.resolve(), args.font))
    compositor = Compositor(project)
    try:
        started = time.monotonic()
        for frame in range(12):
            compositor.frame(frame)
        estimate = (time.monotonic() - started) / 12 * project.frame_count
        write_json(output / "ownership.json", dict(owner="active caller", estimated_seconds=estimate,
                                                  frames=project.frame_count, fps=60))
        if estimate > 900:
            raise RuntimeError("Preflight exceeds 15 minutes; use an owned OS scheduler")
        compositor.frame(68)[0].save(output / "material-modulation.png")
    finally:
        compositor.close()
    write_json(output / "native-evidence.json", compositor.evidence())
    result = output / "render"
    started = time.monotonic()
    render(project, result, ffmpeg=args.ffmpeg, preset="veryfast", crf=18)
    elapsed = time.monotonic() - started
    checksum = subprocess.run([args.ffmpeg, "-v", "error", "-i", str(result / "video.mp4"),
        "-map", "0:v:0", "-an", "-f", "framemd5", "-"], capture_output=True, check=True, text=True).stdout
    frames = [row.split(",")[-1].strip() for row in checksum.splitlines() if row and not row.startswith("#")]
    if len(frames) != 240 or len(set(frames)) != 240:
        raise RuntimeError("Expected 240 distinct decoded frames")
    write_json(output / "decoded-evidence.json", dict(frames=len(frames), distinct=len(set(frames)), fps=60,
        render_wall_seconds=elapsed, video_sha256=sha256(result / "video.mp4")))


if __name__ == "__main__":
    main()

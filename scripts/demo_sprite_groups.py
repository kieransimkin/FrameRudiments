"""Render a four-way comparison with generated sprites and a synthetic beat."""
import argparse
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
from shutil import copyfile
import sys
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFont
from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording

from framerudiments import Compositor, Project, render


def write_page(root, destination):
    """Copy only verified public outputs, not renderer working logs."""
    destination.mkdir(parents=True, exist_ok=True)
    copyfile(root / "sprite-groups.png", destination / "poster.png")
    copyfile(root / "encoded" / "video.mp4", destination / "video.mp4")
    (destination / "index.html").write_text("""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sprite groups · FrameRudiments</title>
<style>
body{color:#e4edff;background:#101b2e;font:1.05rem system-ui;margin:2rem auto;
  max-width:54rem;padding:0 1rem}a{color:#8cf0dc}
video{width:100%;border-radius:.6rem;background:#081623}
</style>
<h1>Group sprite motion</h1>
<p>Watch a swarm, flock, shoal, and school react to beat-driven predators.
The school also uses a native DanceRudiment to steer, a saved peak envelope
to gate predator births, and a separate spin driver for one fish.</p>
<video controls preload="metadata" poster="poster.png" aria-label="Four native sprite group modes">
  <source src="video.mp4" type="video/mp4">
</video>
<p><a href="video.mp4">Open the video</a> · <a href="../">Back to the visualisation gallery</a></p>
</html>
""", encoding="utf-8")


def main(argv=None, *, atlas=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--pages", type=Path, help="copy the verified demo to a public gallery folder")
    args = parser.parse_args(argv)
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="probe-") as tmp:
        path = Path(tmp) / "probe"
        path.write_bytes(b"ok")
        if path.read_bytes() != b"ok":
            raise RuntimeError("Temporary file readback failed")
        path.rename(path.with_name("renamed"))

    def pin(name):
        return dict(path=name, sha256=sha256((root / name).read_bytes()).hexdigest())

    def sprite(name, colour):
        img = Image.new("RGBA", (64, 32))
        draw = ImageDraw.Draw(img)
        draw.polygon([(2, 3), (19, 10), (37, 5), (62, 15), (54, 23),
                      (34, 27), (19, 22), (2, 29), (7, 16)], fill=colour)
        draw.ellipse((48, 11, 54, 17), fill="#102238")
        img.save(root / name)
        return pin(name)

    width, height, seconds, sample_rate = 768, 448, 6 if atlas is None else 5, 16000
    background = Image.new("RGB", (width, height), "#081623")
    ui = ImageDraw.Draw(background)
    font = ImageFont.load_default(size=15)
    layers = []
    palette = ("#f9d66e", "#aedbff", "#76e4c9", "#c2a4ff")
    threat = sprite("predator.png", "#ff6951")
    for i, (mode, colour) in enumerate(zip(("swarm", "flock", "shoal", "school"), palette)):
        x, y = (i % 2) * (width // 2), (i // 2) * (height // 2)
        ui.rounded_rectangle((x+5, y+5, x+width//2-5, y+height//2-5),
                             8, fill="#10253c", outline="#244156", width=2)
        ui.text((x+14, y+11), mode.upper(), fill=colour, font=font)
        layers.append(dict(id=mode, type="sprite-group", mode=mode,
                           asset=sprite(f"{mode}.png", colour), width=18, count=25, seed=24,
                           bounds=[x+8, y+35, x+width//2-8, y+height//2-8],
                           predator=dict(asset=threat, width=36, every_beats=4, phase_beat=2,
                                         lifetime_beats=2.8, pulse=.85)))
    envelope = tuple((1. if 64 <= pip % 128 < 72 else -1.,)
                     for pip in range(seconds*128 + 1))
    write_recording(root / "beat-peaks.json",
                    Recording("demo_peaks", ("peak",), envelope,
                              RecordingClock(120, "synthetic click", "confirmed", 0, "supplied", 0)))
    peak = dict(kind="recording", file=pin("beat-peaks.json"), outside="neutral")
    layers[-1]["modulations"] = [dict(target="style.flow_x", axis="x", range=[-.55, .55],
                                      motion=dict(kind="named", pattern="circle", rate=.25))]
    layers[-1]["individuals"] = [dict(index=0, controls=dict(width=29, green=1.5),
                                     modulations=[dict(target="style.spin", motion=peak,
                                                       axis="peak", range=[0, 180])])]
    layers[-1]["predator"].update(spawn_mode="beat-gated", every_beats=2, phase_beat=1,
                                   spawn_edge="left", movement="chase", lifetime_beats=1.5,
                                   modulations=[dict(target="predator.trigger_level", motion=peak,
                                                     axis="peak", range=[0, 1])])
    background.save(root / "background.png")
    background_name = "background.png"
    if atlas is not None:
        width, height, layers, background_name = atlas(root, pin)
    samples = array("h")
    for i in range(seconds * sample_rate):
        phase = i % (sample_rate // 2)
        tone = math.sin(phase * 2 * math.pi * 95 / sample_rate)
        samples.append(round(7100 * tone * math.exp(-phase / 340)))
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(root / "beat.wav"), "wb") as wav:
        wav.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())
    data = dict(schema="framerudiments.project.v1", purpose="visualiser",
                width=width, height=height, fps=60, render_quality=dict(temporal_samples=1 if atlas else 2),
                audio=dict(source=pin("beat.wav"), sample_rate=sample_rate, end_sample=len(samples),
                           fade_seconds=0), clock=dict(bpm=120, authority="synthetic click", status="synthetic"),
                background=dict(image=pin(background_name)), layers=layers)
    path = root / "project.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    project = Project.load(path)
    layer_cache = False if atlas else None
    comp = Compositor(project, layer_cache=layer_cache)
    try:
        comp.frame(100)[0].save(root / "sprite-groups.png")
    finally:
        comp.close()
    render(project, root / "encoded", ffmpeg=args.ffmpeg, preset="veryfast", chunked=False, layer_cache=layer_cache)
    if args.pages:
        write_page(root, args.pages)



if __name__ == "__main__":
    main()

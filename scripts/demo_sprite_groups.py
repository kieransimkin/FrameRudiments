"""Render a four-way comparison with generated sprites and a synthetic beat."""
import argparse
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project, render


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    args = parser.parse_args()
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

    width, height, seconds, sample_rate = 768, 448, 6, 16000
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
    layers[-1]["modulations"] = [dict(target="style.flow_x", axis="x", range=[-.55, .55],
                                      motion=dict(kind="named", pattern="circle", rate=.25))]
    background.save(root / "background.png")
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
                width=width, height=height, fps=60, render_quality=dict(temporal_samples=2),
                audio=dict(source=pin("beat.wav"), sample_rate=sample_rate, end_sample=len(samples),
                           fade_seconds=0), clock=dict(bpm=120, authority="synthetic click", status="synthetic"),
                background=dict(image=pin("background.png")), layers=layers)
    path = root / "project.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    project = Project.load(path)
    comp = Compositor(project)
    try:
        comp.frame(100)[0].save(root / "sprite-groups.png")
    finally:
        comp.close()
    render(project, root / "encoded", ffmpeg=args.ffmpeg, preset="veryfast", chunked=False)


if __name__ == "__main__":
    main()

"""Public-safe native fire comparison; synthetic geometry/tone, no song assets."""
import argparse
import json
from pathlib import Path
import time

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Project, preflight, render
from framerudiments.compositor import Compositor
from framerudiments.demo import create_demo
from framerudiments.io import sha256, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", required=True, type=Path)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--ffprobe", required=True)
    parser.add_argument("--still-only", action="store_true")
    args = parser.parse_args()
    path = create_demo(args.output / "inputs", args.font, width=1440, height=810)
    data = json.loads(path.read_text())
    for key in ("captions", "lyrics", "canonical_lyrics", "cues"):
        data.pop(key, None)
    data.update(fps=60, identity=[], layers=[], render_quality={"enabled": False})
    canvas = Image.new("RGB", (1440, 810), "#0b0a11")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(str(args.font), 25)
    small = ImageFont.truetype(str(args.font), 20)
    draw.text((32, 25), "FrameRudiments: palette fix and curved blue alcohol flame", font=font,
              fill="#f1e8dc")
    labels = [("Stylized default", "Unchanged compatibility appearance"),
              ("Stylized + explicit blue palette", "Same alpha; corrected colour handling"),
              ("Alcohol + curved fuel surface", "Sparse blue wisps; no flame below the curve")]
    for i, (title, note) in enumerate(labels):
        x = 28 + i * 480
        draw.text((x, 91), title, font=font, fill="#f1e8dc")
        draw.text((x, 696), note, font=small, fill="#bfbac7")
    palette = ["#0c1970", "#305cda", "#86a5ff"]
    for i in range(2):
        data["layers"].append(dict(id=f"stylized-{i}", type="material", kind="fire",
            method="stylized", bounds=[40 + i * 480, 190, 440 + i * 480, 630],
            style=dict(seed=21, resolution=.75, glow=.05,
                       **({"palette": palette} if i else {}))))
    curve = [[0, .84], [.14, .68], [.3, .54], [.5, .48], [.7, .54], [.86, .68], [1, .84]]
    surface = [(1000 + round(x * 400), 180 + round(y * 400)) for x, y in curve]
    draw.polygon(surface + [(1400, 655), (1000, 655)], fill="#30201c")
    draw.line(surface, fill="#5c3c2b", width=2)
    draw.ellipse((990, 641, 1410, 669), fill="#b9ab94")
    data["layers"].append(dict(id="alcohol", type="material", kind="fire", method="alcohol",
        bounds=[1000, 180, 1400, 580], style=dict(seed=21, resolution=.75,
            surface_curve=curve, flame_height=.9, turbulence=.85, speed=1, glow=0)))
    draw.text((32, 755), "Actual native CPU output • 60 fps • synthetic tone • source-time addressed",
              font=small, fill="#bfbac7")
    canvas.save(path.parent / "comparison-background.png")
    data["background"] = dict(image=dict(path="comparison-background.png",
                                        sha256=sha256(path.parent / "comparison-background.png")))
    write_json(path, data)
    project = Project.load(path)
    compositor = Compositor(project)
    try:
        image, _ = compositor.frame(84, apply_quality=False)
        image.save(args.output / "comparison.png")
        write_json(args.output / "frame-evidence.json", compositor.frame_reports())
    finally:
        compositor.close()
    if not args.still_only:
        began = time.monotonic()
        preflight(project, args.output / "preflight", ffmpeg=args.ffmpeg, ffprobe=args.ffprobe,
                  max_frames=6)
        predicted = (time.monotonic() - began) / 6 * project.frame_count
        write_json(args.output / "cost.json", dict(predicted_seconds=predicted,
                   ownership="active session; bounded four-second demonstration"))
        if predicted >= 900:
            raise RuntimeError("Use an OS-owned render job for the measured cost above 15 minutes")
        render(project, args.output / "render", ffmpeg=args.ffmpeg, ffprobe=args.ffprobe,
               preset="veryfast", crf=18, chunked=False)


if __name__ == "__main__":
    main()

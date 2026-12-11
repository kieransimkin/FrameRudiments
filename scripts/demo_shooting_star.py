"""Small public actual-output demo. No private media, fonts or song text."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import wave

from PIL import Image, ImageDraw
from framerudiments import Project, Compositor, render


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output, prefix="probe-") as tmp:
        p = Path(tmp)/"probe"
        p.write_bytes(b"ok")
        assert p.read_bytes() == b"ok"
        p.rename(Path(tmp)/"renamed")
    sprite = Image.new("RGBA", (180, 36))
    draw = ImageDraw.Draw(sprite)
    for x in range(170):
        radius = max(1, round(12*x/170))
        draw.line((x, 18-radius, x, 18+radius), fill=(60, 240, 170, round(200*x/170)))
    draw.ellipse((157, 7, 179, 29), fill=(225, 255, 245, 255))
    sprite.save(args.output/"meteor.png")
    audio = args.output/"silent.wav"
    with wave.open(str(audio), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        out.writeframes(b"\x00\x00"*32000)
    def ref(path):
        return dict(path=str(path.resolve()), sha256=sha256(path.read_bytes()).hexdigest())
    data = dict(schema="framerudiments.project.v1", purpose="visualiser", width=960, height=540, fps=60,
                audio=dict(source=ref(audio), sample_rate=8000, start_sample=0, end_sample=32000, fade_seconds=0),
                clock=dict(bpm=120, status="synthetic", authority="synthetic silent demo"),
                background=dict(colour="#04132a"),
                layers=[dict(id="meteor", type="shooting-star", asset=ref(args.output/"meteor.png"),
                             width=220, anchor=[.93, .5], seed=17, origin=[.9, .04],
                             origin_jitter=[0, .12], travel=[-.65, .32])])
    path = args.output/"project.json"
    path.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    project = Project.load(path)
    comp = Compositor(project)
    try:
        frame, _ = comp.frame(70)
        frame.save(args.output/"shooting-star.png")
        report = comp.frame_reports()
    finally:
        comp.close()
    render(project, args.output/"encoded", ffmpeg=args.ffmpeg, preset="veryfast", chunked=False)
    (args.output/"evidence.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()

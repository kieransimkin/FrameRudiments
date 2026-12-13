"""Render a 60 fps profile turn with a synthetic clockwork bird."""
import math
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace

from PIL import Image, ImageDraw

from framerudiments.rigged_sprite import RiggedSpriteLayer


def demo(folder):
    def asset(name, size):
        im = Image.new("RGBA", size)
        draw = ImageDraw.Draw(im)
        if name == "bird":
            draw.polygon([(5, 45), (45, 60), (50, 90)], fill="#31ccc2")
            draw.ellipse((26, 40, 122, 115), fill="#21a7b1")
            draw.ellipse((66, 4, 134, 72), fill="#76eee0")
            draw.polygon([(129, 28), (160, 40), (129, 46)], fill="#ffad41")
            draw.ellipse((103, 18, 121, 36), fill="#102337")
            draw.ellipse((112, 21, 117, 26), fill="white")
            draw.ellipse((35, 52, 93, 96), fill="#76eee0")
        else:
            colour = "#e2793b" if name == "far" else "#ffd064"
            draw.rounded_rectangle((4, 0, 14, 45), 5, fill=colour)
            draw.rounded_rectangle((4, 37, 34, 48), 5, fill=colour)
        im.save(folder / (name + ".png"))

    asset("bird", (164, 120))
    bones = [{"id": "hip"}]
    parts = []
    for name, side in (("far", -1), ("near", 1)):
        asset(name, (36, 50))
        keys = []
        for i in range(0, 217, 2):
            phase = min(i % 108, 96) / 48
            keys.append({"time": i / 60, "value": side * 29 * math.sin(2 * math.pi * phase)})
        bones.append({"id": name, "parent": "hip", "offset": [side * 9, 0], "rotation": {"keys": keys}})
        parts.append({"asset": name, "bone": name, "pivot": [9, 4]})
    parts.append({"asset": "bird", "bone": "hip", "pivot": [80, 101]})
    cfg = {"id": "bird", "type": "rigged-sprite", "position": [130, 210],
           "x": {"keys": [{"time": t, "value": v} for t, v in
                          [(0, 0), (1.6, 380), (1.8, 380), (3.4, 0), (3.6, 0)]]},
           "facing_keys": [{"time": 1.6, "facing": "left", "duration": .2},
                           {"time": 3.4, "facing": "right", "duration": .2}],
           "bones": bones, "parts": parts}
    project = SimpleNamespace(ref=lambda name: {"path": folder / (name + ".png")})
    layer = RiggedSpriteLayer(project, cfg)
    out = Path(__file__).resolve().parents[1] / "docs/media"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "640x360",
           "-r", "60", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16",
           str(out / "profile-turn.mp4")]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(216):
            frame = Image.new("RGBA", (640, 360), "#102337")
            ImageDraw.Draw(frame).rectangle((0, 255, 640, 360), fill="#203953")
            layer.draw(frame, SimpleNamespace(source_seconds=i / 60))
            if i == 144:
                frame.save(out / "profile-turn.png")
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Encoder failed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        demo(Path(temp))

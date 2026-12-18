"""Render a silent 60 fps comparison using synthetic 2× crops and no model weights."""

import argparse
import math
from pathlib import Path
import subprocess
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from framerudiments.raster_pan_atlas import AtlasCompositor, RegisteredTile, viewport

SIDE = 336
CANVAS = 720, 424
FPS = 60
LEG = 96
ANCHORS = ((.29, .37), (.71, .63), (.29, .37))
PALETTES = (
    ("#ffcc70", "#e35448", "#1f152e"),
    ("#95f3ca", "#127d99", "#071c34"),
    ("#ffc5dc", "#ad50bf", "#211544"),
)


def ornament(image, center, radius, colours, count):
    """Draw a circular engraved scale and overlapping petals around the anchor."""
    draw = ImageDraw.Draw(image)
    x, y = (c * image.width for c in center)
    r = radius * image.width
    light, mid, dark = colours

    def point(angle, fraction):
        return x + r * fraction * math.cos(angle), y + r * fraction * math.sin(angle)

    def disk(fraction, fill, outline=None):
        length = r * fraction
        draw.ellipse((x - length, y - length, x + length, y + length), fill, outline, width=3)

    disk(1, dark, light)
    disk(.94, dark, mid)
    for i in range(count * 6):
        a = math.tau * i / (count * 6)
        draw.line([point(a, .80 if i % 3 == 0 else .86), point(a, .92)], light, 3)
    disk(.77, mid, light)
    for i in range(count):
        a = math.tau * i / count
        h = math.pi / count
        petal = [point(a - h, .28), point(a - .7 * h, .58),
                 point(a, .74), point(a + .7 * h, .58), point(a + h, .28), (x, y)]
        draw.polygon(petal, dark, light, width=3)
        draw.line([point(a, .38), point(a, .62)], mid, 5)
    disk(.34, dark, light)
    disk(.28, mid)
    disk(.19, light)
    disk(.12, dark)


def make_stack(root, anchor, visit):
    images = [root]
    side = root.width
    x, y = (v * side / 2 for v in anchor)
    for level in range(1, 7):
        child = images[-1].resize(root.size, Image.Resampling.LANCZOS, box=(x, y, x + side / 2, y + side / 2))
        ornament(child, anchor, .26, PALETTES[visit], 7 + level + visit * 2)
        images.append(child)
    tiles = [RegisteredTile(viewport(center_at(anchor, 2 ** k), 2 ** k), 2 ** k, image)
             for k, image in enumerate(images)]
    return AtlasCompositor.fixed_zoom(tiles), AtlasCompositor.integrated_zoom(images, anchor, handoff_zoom=1)


def center_at(anchor, zoom):
    return tuple(a + (.5 - a) / zoom for a in anchor)


def missing():
    raise RuntimeError("Out-of-bounds camera")


def render(args):
    root = Image.new("RGB", (672, 672), "#082137")
    draw = ImageDraw.Draw(root)
    for i in range(0, 673, 28):
        draw.line((0, i, 672, i), "#11324a", 2)
        draw.line((i, 0, i, 672), "#11324a", 2)
    for a, colours in zip(ANCHORS[:2], PALETTES[:2], strict=True):
        ornament(root, a, .235, colours, 12)
    pairs = [make_stack(root, a, i) for i, a in enumerate(ANCHORS)]
    title = ImageFont.truetype(str(args.font), size=19)
    label = ImageFont.truetype(str(args.font), size=15)

    def frame(n):
        visit, phase = divmod(n, LEG)
        zoom = 2 ** (6 * math.sin(math.pi * phase / LEG) ** 2)
        view = viewport(center_at(ANCHORS[visit], zoom), zoom)
        canvas = Image.new("RGB", CANVAS, "#06121d")
        draw = ImageDraw.Draw(canvas)
        for j, atlas in enumerate(pairs[visit]):
            x = 16 + (SIDE + 16) * j
            draw.text((x, 11), ("Fixed zoom", "Integrated zoom")[j],
                      fill=("#f3e8cf", "#8bead7")[j], font=title)
            pixels = atlas.draw(view, (SIDE, SIDE), zoom, missing)
            canvas.paste(Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8)), (x, 43))
        draw.text((16, 390), ("01    Amber", "02    Jade", "03    Rose")[visit], fill="#d6e5eb", font=label)
        draw.text((704, 390), f"{zoom:.2f}x", fill="#d6e5eb", font=label, anchor="ra")
        draw.rounded_rectangle((147, 397, 573, 400), 2, fill="#223c51")
        draw.rounded_rectangle((147, 397, 148 + 425 * math.log2(zoom) / 6, 400), 2,
                               fill=PALETTES[visit][0])
        return canvas

    if args.probe:
        start = time.monotonic()
        for i in range(0, 48, 4):
            frame(i)
        print("Projected seconds:", round((time.monotonic() - start) * 3 * LEG / 12, 1))
        return
    path = args.output / "integrated-zoom.mp4"
    args.output.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen([
        args.ffmpeg, "-nostdin", "-loglevel", "error", "-n", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{CANVAS[0]}x{CANVAS[1]}", "-framerate", str(FPS), "-i", "-", "-an", "-c:v",
        "libx264", "-preset", "slow", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)
    ], stdin=subprocess.PIPE) as encoder:
        for i in range(LEG * len(pairs)):
            image = frame(i)
            if i == 23:
                image.save(path.with_suffix(".png"))
            encoder.stdin.write(image.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--probe", action="store_true")
    render(parser.parse_args())

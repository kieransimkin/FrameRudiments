"""Render a silent 60 fps study of three masks and their reflected light."""

import os
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter
from framerudiments.lava_lamp import lava_phases, light_room, render_lamp


def mask(index):
    image = Image.new("L", (300, 540))
    draw = ImageDraw.Draw(image)
    if index == 0:
        draw.polygon([(84, 8), (216, 8), (292, 532), (8, 532)], 255)
    elif index == 1:
        draw.rounded_rectangle((8, 8, 292, 532), 142, fill=255)
        draw.ellipse((86, 184, 214, 356), fill=0)
    else:
        for y in range(3):
            draw.rounded_rectangle((20, 10 + 180 * y, 280, 166 + 180 * y), 75, fill=255)
    return image.resize((100, 180), Image.Resampling.LANCZOS)


def main(path):
    masks = [mask(i) for i in range(3)]
    phases = lava_phases([1] * 120 + [0] * 30 + [2] * 90, 60, period=10)
    palettes = [
        ("#001354", "#00bafa", "#c5ffff"),
        ("#42102f", "#fe4774", "#ffe69f"),
        ("#161343", "#9454ff", "#ffe9ff"),
    ]
    cmd = [
        os.getenv("FRAMERUDIMENTS_FFMPEG", "ffmpeg"),
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "600x300",
        "-r",
        "60",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for i, phase in enumerate(phases):
            frame = Image.new("RGB", (600, 300))
            for j, (liquid, colour, hot) in enumerate(palettes):
                lamp = render_lamp(
                    masks[j],
                    phase,
                    seed=j,
                    liquid=liquid,
                    wax_colour=colour,
                    highlight=hot,
                    size=0.75 + 0.5 * i / 240,
                    intensity=0.7 + 0.4 * i / 240,
                )
                room = Image.new("RGB", (200, 300), "#080b19")
                ImageDraw.Draw(room).rectangle((0, 245, 200, 300), fill="#212539")
                room = light_room(room, lamp, (50, 50), reach=73, strength=0.45)
                room.paste(lamp, (50, 50), lamp)
                reflection = room.crop((0, 190, 200, 245)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                room.paste(
                    reflection.filter(ImageFilter.GaussianBlur(6)),
                    (0, 245),
                    Image.new("L", reflection.size, 85),
                )
                frame.paste(room, (j * 200, 0))
            if i == 90:
                frame.save(path.with_suffix(".png"))
            encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg failed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

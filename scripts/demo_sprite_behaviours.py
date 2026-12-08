"""Render the native behaviour atlas and copy verified public assets only."""

import argparse
import colorsys
from html import escape
from pathlib import Path
from shutil import copyfile

from PIL import Image, ImageDraw, ImageFont

from demo_sprite_groups import main as sprite_demo
from framerudiments.sprite_behaviours import MODES


# Reuse the original demo's synthetic source and native compositor path.
def atlas_layers(root, pin):
    width, height, columns = 1200, 1280, 4
    rows = len(MODES) // columns
    dw, dh = width // columns, height // rows
    bg = Image.new("RGB", (width, height), "#071320")
    draw = ImageDraw.Draw(bg)
    font = ImageFont.load_default(size=16)
    layers = []
    sprite = Image.new("RGBA", (32, 16))
    d = ImageDraw.Draw(sprite)
    d.polygon([(1, 2), (10, 5), (19, 2), (31, 7), (26, 12), (16, 14), (9, 11), (1, 14), (4, 8)],
              fill="#edf6ff")
    d.ellipse((24, 6, 26, 8), fill="#09213c")
    sprite.save(root / "agent.png")
    for i, mode in enumerate(MODES):
        col, row = i % columns, i // columns
        x, y = col*dw, row*dh
        r, g, b = colorsys.hsv_to_rgb((i*.137+.48) % 1, .50, .98)
        colour = tuple(round(c*255) for c in (r,g,b))
        draw.rounded_rectangle((x+4, y+4, x+dw-4, y+dh-4), radius=8, fill="#102538", outline="#29465a")
        draw.text((x+13, y+10), f"{i+1:02}  {mode.replace('-', ' ').title()}", font=font, fill=colour)
        controls = dict(red=r, green=g, blue=b)
        cfg = dict(id=mode, type="sprite-group", mode=mode, asset=pin("agent.png"), bounds=[
            x+8, y+34, x+dw-8, y+dh-8], width=14, count=12, seed=21, controls=controls)
        if mode == "crowd-flow":
            cfg["obstacles"] = [dict(center=[.57,.46], radius=.15)]
            controls.update(obstacle_strength=5, acceleration_limit=7, rule_mix="priority")
            cx, cy = x+8+.57*(dw-16), y+34+.46*(dh-42)
            radius = .15*(dh-42)
            draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill="#27394b")
        elif mode == "pulse-swarm":
            cfg["modulations"] = [dict(target="style.phase_speed", axis="x", range=[.3,.85],
                                       motion=dict(kind="named", pattern="circle", rate=.25))]
        elif mode == "herd":
            cfg["predator"] = dict(asset=pin("agent.png"), width=24, opacity=.8, red=1, green=.35, blue=.3,
                                   phase_beat=2, every_beats=4, lifetime_beats=2, spawn_edge="left")
        layers.append(cfg)
    bg.save(root / "atlas.png")
    return width, height, layers, "atlas.png"


def write_atlas_page(root, destination):
    destination.mkdir(parents=True, exist_ok=True)
    copyfile(root / "sprite-groups.png", destination / "poster.png")
    copyfile(root / "encoded" / "video.mp4", destination / "video.mp4")
    cards = "".join(f"<li>{escape(mode.replace('-', ' ').title())}</li>" for mode in MODES)
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Native sprite behaviour atlas · FrameRudiments</title>
<style>
body{{background:#081522;color:#e5efff;font:1rem system-ui;margin:2rem auto;padding:0 1rem;max-width:70rem}}
a{{color:#82efdb}} video{{display:block;width:100%;max-width:70rem;border-radius:.7rem}}
ol{{columns:3;line-height:1.65}}@media(max-width:600px){{ol{{columns:2}}}}
</style>
<h1>Native sprite behaviour atlas</h1>
<p>{len(MODES)} distinct presets, all rendered with the same fixed-step sprite solver and seeded inputs.</p>
<video controls preload="metadata" poster="poster.png" aria-label="Sprite behaviour atlas">
<source src="video.mp4" type="video/mp4"></video>
<ol>{cards}</ol>
<p><a href="video.mp4">Open the video</a> · <a href="recipes.json">Download 128 hybrid recipes</a> · <a href="../sprite-groups/">Four-mode comparison</a>
 · <a href="../">Main gallery</a></p></html>"""
    (destination / "index.html").write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--pages", type=Path)
    args = parser.parse_args()
    sprite_demo([str(args.output), "--ffmpeg", str(args.ffmpeg)], atlas=atlas_layers)
    if args.pages:
        write_atlas_page(args.output, args.pages)


if __name__ == "__main__":
    main()

"""Render a real RasterMoves zoom beside the ordinary raster camera."""

import argparse
from contextlib import closing
import json
from math import cos, pi, sin
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

from framerudiments.effect_graph import EffectGraph
from framerudiments.io import read_json, sha256

W, H, FPS = 272, 192, 30


def artwork():
    image = Image.new("RGBA", (W, H), "#081524")
    d = ImageDraw.Draw(image)
    cx, cy = 142, 97
    for level in range(10, 100, 6):
        colour = "#258b92" if level % 4 else "#57d1c4"
        d.ellipse((cx - level, cy - level, cx + level, cy + level), outline=colour, width=1)
    for arm in range(20):
        angle = arm * pi / 10
        end = angle + 0.28
        a = ((cx + 23 * cos(angle), cy + 23 * sin(angle)), (cx + 85 * cos(end), cy + 85 * sin(end)))
        d.line(a, fill="#7987a0", width=1)
    d.rectangle((108, 68, 174, 127), fill="#152940", outline="#d1b498", width=1)
    d.polygon(
        [(141, 80), (145, 92), (157, 97), (145, 101), (141, 114), (137, 101), (125, 97), (137, 92)],
        fill="#fbcc91",
        outline="#ea8d53",
    )
    d.line((130, 97, 152, 97), fill="#fff3d4", width=1)
    d.line((141, 85, 141, 109), fill="#fff3d4", width=1)
    d.ellipse((163, 118, 167, 122), fill="#92fff3")
    return image


def build(output, font, options, ffmpeg, *, comparison=None):
    out = Path(output).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="zoom-probe-", dir=out.parent) as td:
        p = Path(td) / "probe"
        p.write_text("ok", encoding="utf-8")
        assert p.read_text(encoding="utf-8") == "ok"
        p.rename(p.with_suffix(".ok"))
        p.with_suffix(".ok").unlink()

    scene = artwork()
    timeline = dict(
        clock="output_seconds",
        keyframes=[
            dict(at=0, zoom=0.86, pan=[0, 0]),
            dict(at=1.10, zoom=1, pan=[0, 0]),
            dict(at=4.8, zoom=27, pan=[0.028, 0.004]),
            dict(at=5.6),
            dict(at=7.1, zoom=7, pan=[0.006, 0.008]),
            dict(at=7.8),
        ],
    )
    nodes = [
        dict(id="frame", type="source"),
        dict(id="cam", type="viewport_camera", inputs=["frame"], field_camera_timeline=timeline),
    ]
    left = nodes if comparison is None else [nodes[0], dict(nodes[1], rastermoves_zoom=comparison)]
    standard = EffectGraph(dict(nodes=left, output="cam"), asset_base=Path.cwd())
    enhanced = EffectGraph(
        dict(nodes=[nodes[0], dict(nodes[1], rastermoves_zoom=options)], output="cam"), asset_base=Path.cwd()
    )
    font_face = ImageFont.truetype(str(font), 13)
    caption = ImageFont.truetype(str(font), 12)
    size = (W * 2, H + 52)
    frames = 234
    writer = subprocess.Popen(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{size[0]}x{size[1]}",
            "-framerate",
            str(FPS),
            "-i",
            "-",
            "-an",
            "-vf",
            "scale=iw*2:ih*2:flags=lanczos",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            str(out),
        ],
        stdin=subprocess.PIPE,
    )
    checkpoints = {}
    try:
        with closing(standard), closing(enhanced):
            for n in range(frames):
                ctx = SimpleNamespace(output_seconds=n / FPS)
                z = enhanced._resolved_configs(context=ctx)["cam"]["field_camera_zoom"]
                a = standard.render({"frame": scene}, context=ctx)
                b = enhanced.render({"frame": scene}, context=ctx)
                if z <= 1:
                    assert a.tobytes() == b.tobytes() and not enhanced.rastermoves_reports()
                sheet = Image.new("RGB", size, "#081323")
                sheet.paste(a.convert("RGB"), (0, 24), a.getchannel("A"))
                sheet.paste(b.convert("RGB"), (W, 24), b.getchannel("A"))
                draw = ImageDraw.Draw(sheet)
                ltitle, rtitle = (
                    ("Ordinary raster magnification", "RasterMoves detail after 1:1")
                    if comparison is None
                    else ("RasterMoves / structure off", "RasterMoves / structure locked")
                )
                draw.text((9, 4), ltitle, font=font_face, fill="#acc8d6")
                draw.text((W + 9, 4), rtitle, font=font_face, fill="#77ede5")
                kind = "SOURCE PIXELS ONLY" if z <= 1 else "GENERATED DETAIL / NOT RECOVERED SOURCE"
                draw.text((9, H + 32), f"{z:.2f}x  •  {kind}", font=caption, fill="#ffe2a6")
                writer.stdin.write(sheet.tobytes())
                if n in (0, 33, 93, 150, 233):
                    checkpoints[n] = dict(
                        zoom=z,
                        identical=a.tobytes() == b.tobytes(),
                        tiles=enhanced.rastermoves_reports().get("cam", {}).get("generated_tiles", 0),
                    )
            report = enhanced.rastermoves_reports()
            comparison_report = standard.rastermoves_reports()
    finally:
        writer.stdin.close()
        status = writer.wait()
    if status:
        raise RuntimeError("raster zoom video encoding failed")
    subprocess.run(
        [ffmpeg, "-hide_banner", "-v", "error", "-xerror", "-i", str(out), "-f", "null", "-"], check=True
    )
    out.with_suffix(".json").write_text(
        json.dumps(
            dict(
                video_sha256=sha256(out),
                frames=frames,
                fps=FPS,
                checkpoints=checkpoints,
                engine=report,
                comparison_engine=comparison_report,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--font", required=True, type=Path)
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--comparison", type=Path, help="RasterMoves JSON profile for the left pan-and-zoom panel")
    a = p.parse_args()
    build(
        a.output,
        a.font,
        read_json(a.config),
        a.ffmpeg,
        comparison=read_json(a.comparison) if a.comparison else None,
    )


if __name__ == "__main__":
    main()

"""Render the actual fog/snow layers at 60 fps with public-safe synthetic audio."""

import argparse
import json
from pathlib import Path
import time

from framerudiments import Compositor, Project, render
from framerudiments.demo import create_demo
from framerudiments.io import write_json


def create_weather_demo(output, font, *, width=960, height=540, viewport=None, dpr=1):
    path = create_demo(output, font, width=width, height=height)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(
        render_quality={"enabled": False},
        layers=[],
        identity=[],
        fps=60,
        title="Flowing fog and depth snow",
        background={"colour": "#0a1320"},
    )
    for key in ("captions", "lyrics", "canonical_lyrics", "cues"):
        data.pop(key, None)
    for kind, opacity in (("fog", 0.8), ("snow", 0.52)):
        data["layers"].append(
            dict(
                id=kind,
                type="material",
                kind=kind,
                bounds=[0, 0, width, height],
                opacity=opacity,
                blend_mode="screen",
                style=dict(seed=7, viewport=viewport or [width, height], dpr=dpr, drive_windows=[[1, 3.6, 0.8, 0.4]]),
            )
        )
    data["notes"] = (
        "Actual native weather, synthetic oscillator. Authored drive window; no inferred music or lyric evidence."
    )
    write_json(path, data)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--reference-width", type=int)
    parser.add_argument("--reference-height", type=int)
    parser.add_argument("--dpr", type=float, default=1)
    args = parser.parse_args()
    if (args.reference_width is None) != (args.reference_height is None):
        parser.error("Supply both reference dimensions together")
    viewport = [args.reference_width, args.reference_height] if args.reference_width else None
    path = create_weather_demo(args.output / "inputs", args.font, width=args.width, height=args.height,
                               viewport=viewport, dpr=args.dpr)
    project = Project.load(path)
    compositor = Compositor(project)
    started = time.monotonic()
    try:
        for frame in range(12):
            compositor.frame(frame)
        estimate = (time.monotonic() - started) / 12 * project.frame_count
        # A short qualification belongs to this active process. Full-length and
        # >15-minute jobs must be handed to an owned scheduler before encoding.
        if estimate > 900:
            raise RuntimeError("Preflight predicts >15 minutes; use the documented scheduler route")
        write_json(
            args.output / "ownership.json",
            dict(
                seconds=float(project.duration),
                fps=project.fps,
                frames=project.frame_count,
                estimated_render_seconds=estimate,
                owner="active caller process",
            ),
        )
        image, _ = compositor.frame(75)
        image.save(args.output / "weather.png")
    finally:
        compositor.close()
    render(project, args.output / "render", ffmpeg=args.ffmpeg, preset="veryfast", crf=18)


if __name__ == "__main__":
    main()

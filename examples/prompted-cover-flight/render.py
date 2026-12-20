"""Render a native, frame-wide prompted zoom from artwork and camera keyframes."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from PIL import Image, ImageOps

from framerudiments.effect_graph import EffectGraph


def graph_spec(camera, rastermoves):
    """Share the native viewport renderer rather than overlaying prompt crops."""
    settings = dict(rastermoves)
    if settings.get("strategy", "timeline") not in {"auto", "timeline"}:
        raise ValueError("Prompted camera flights require the planned timeline strategy")
    if settings.get("lod_blend_frames", 0) or "lod_region_pixels" in settings:
        raise ValueError("Prompted flights use scale-based full-view depth blending")
    settings.update(
        strategy="timeline", lod_generation="structure_detail", lod_feedback_mode="full", lod_blend_frames=0
    )
    settings.setdefault("lod_blend", 1.0)
    if "depth_tree" not in settings:
        raise ValueError("Use depth_tree keyframes for prompt changes")
    return {
        "nodes": [
            {"id": "cover", "type": "source"},
            {
                "id": "flight",
                "type": "viewport_camera",
                "inputs": ["cover"],
                "field_camera_timeline": camera,
                "rastermoves_zoom": settings,
            },
        ],
        "output": "flight",
    }


def render(source, recipe, output, *, size, fps):
    """Render at the authored sample times and publish only a fully decoded file."""
    spec = graph_spec(recipe["camera"], recipe["rastermoves"])
    duration = float(recipe["duration"])
    count = round(fps * duration)
    if duration <= 0 or count < 2 or not 64 <= size <= 2160 or size % 2 or not 1 <= fps <= 120:
        raise ValueError("Invalid duration, size, or frame rate")
    if spec["nodes"][1]["field_camera_timeline"].get("clock") != "output_seconds":
        raise ValueError("This standalone recipe uses output_seconds keyframes")
    with Image.open(source) as image:
        base = ImageOps.fit(image.convert("RGBA"), (size, size), method=Image.Resampling.LANCZOS)
    if base.getchannel("A").getextrema() != (255, 255):
        raise ValueError("Supply opaque cover artwork")
    partial = output.with_name(output.stem + ".working.mp4")
    if partial.exists() or output.exists():
        raise FileExistsError("Choose a fresh output filename")
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{size}x{size}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-threads",
        "4",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(partial),
    ]
    receipts = []
    newest = {"native": True}
    with (
        closing(EffectGraph(spec, asset_base=source.parent)) as graph,
        subprocess.Popen(command, stdin=subprocess.PIPE) as encoder,
    ):
        try:
            for frame in range(count):
                time = duration if frame == count - 1 else frame / fps
                view = graph.render(
                    {"cover": base}, context=SimpleNamespace(output_seconds=time, frame=frame)
                )
                if view.getchannel("A").getextrema() != (255, 255):
                    raise RuntimeError(f"Frame {frame} has incomplete coverage")
                encoder.stdin.write(view.convert("RGB").tobytes())
                report = graph.rastermoves_reports().get("flight", {})
                if report.get("new_tiles") or frame % fps == 0 or frame == count - 1:
                    receipts.append({"frame": frame, "seconds": time, **report})
                    print(f"Frame {frame + 1}/{count}: {report.get('generated_tiles', 0)} tiles", flush=True)
                if report.get("strategy") == "timeline":
                    newest = report
            encoder.stdin.close()
            if encoder.wait():
                raise RuntimeError("Video encoder failed")
        except BaseException:
            encoder.kill()
            raise
    if not newest.get("generated_tiles"):
        raise RuntimeError("The authored flight never generated any detail")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(partial), "-f", "null", "-"], check=True
    )
    output.with_suffix(".report.json").write_text(
        json.dumps(
            {"frame_count": count, "last_depth_report": newest, "samples": receipts}, indent=2, default=str
        ),
        encoding="utf-8",
    )
    partial.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--recipe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--fps", type=int, default=60)
    args = parser.parse_args()
    render(
        args.source,
        json.loads(args.recipe.read_text(encoding="utf-8-sig")),
        args.output,
        size=args.size,
        fps=args.fps,
    )


if __name__ == "__main__":
    main()

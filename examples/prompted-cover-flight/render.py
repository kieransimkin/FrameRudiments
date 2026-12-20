"""Render a native, frame-wide prompted zoom from artwork and camera keyframes."""

import argparse
from contextlib import closing
from importlib import import_module
import json
import os
from pathlib import Path
import shutil
import subprocess
import time as wall_clock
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


def verify_generation_contract(recipe, spec):
    """Reject incompatible generation before an otherwise valid camera can render it."""
    expected = recipe.get("generation_contract")
    if expected is None:
        return None
    if not isinstance(expected, dict) or set(expected) != {"geometry", "detail_control", "tile_core_pixels"}:
        raise ValueError("Generation contract must declare geometry, detail control, and tile core pixels")
    tile = expected["tile_core_pixels"]
    if not isinstance(tile, list) or len(tile) != 2 or any(type(v) is not int or v < 1 for v in tile):
        raise ValueError("Generation contract tile core must be two positive pixel dimensions")
    raster = spec["nodes"][1]["rastermoves_zoom"]
    tile_size = raster.get("tile_size", 256)
    actual = {
        "geometry": "timeline_tiles",
        "detail_control": "denoise_strength",
        "tile_core_pixels": [tile_size, tile_size],
    }
    differences = [
        f"{key}: needs {value!r}, this renderer provides {actual[key]!r}"
        for key, value in expected.items()
        if value != actual[key]
    ]
    if differences:
        message = "; ".join(differences)
        raise ValueError(f"Incompatible generation recipe ({message}). Use the matching generator.")
    return actual


def status_path(output):
    return output.with_suffix(".status.json")


def write_status(output, state, stage, **details):
    path = status_path(output)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"state": state, "stage": stage, **details}), encoding="utf-8")
    temporary.replace(path)


def wait_for_render(output, *, timeout=1800, interval=1):
    """Wait for a verified render without interpreting stdout or a partial MP4."""
    if timeout <= 0 or interval <= 0:
        raise ValueError("Render wait timeout and poll interval must be positive")
    deadline = wall_clock.monotonic() + timeout
    last_stage = "not started"
    while True:
        path = status_path(output)
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            receipt = {}
        last_stage = receipt.get("stage", last_stage)
        if receipt.get("state") == "failed":
            raise RuntimeError(
                f"Render failed during {last_stage}: {receipt.get('error', 'unknown failure')}"
            )
        if receipt.get("state") == "complete":
            if not output.is_file():
                raise RuntimeError("Render reported completion but its output is missing")
            return output
        remaining = deadline - wall_clock.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Render did not complete in {timeout:g}s (last stage: {last_stage})")
        wall_clock.sleep(min(interval, remaining))


def preflight(spec):
    required = {
        "numpy": "NumPy",
        "scipy.ndimage": "SciPy (required for continuous depth)",
        "rastermoves.refinement.api": "RasterMoves and its refinement runtime",
    }
    for module, label in required.items():
        try:
            import_module(module)
        except ImportError as exc:
            raise RuntimeError(f"Missing {label}: {exc}") from exc
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("FFmpeg is not on PATH")
    encoders = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, check=True, timeout=15
    ).stdout
    if not any("libx264" in row.split() for row in encoders.splitlines()):
        raise RuntimeError("FFmpeg does not provide the libx264 encoder")
    settings = spec["nodes"][1]["rastermoves_zoom"]
    for group in ("session", "refinement"):
        device = settings.get(group, {}).get("device", "")
        if device.startswith("cuda"):
            torch = import_module("torch")
            if not torch.cuda.is_available():
                raise RuntimeError(f"CUDA requested for {group}, but not available")
    return ffmpeg


def render(source, recipe, output, *, size, fps):
    """Record an explicit terminal outcome for downstream jobs."""
    partial = output.with_name(output.stem + ".working.mp4")
    if partial.exists() or output.exists() or status_path(output).exists():
        raise FileExistsError("Choose a fresh output filename")
    with output.with_suffix(".claim").open("x", encoding="utf-8") as claim:
        claim.write(str(os.getpid()))
    status = {"stage": "preflight"}
    write_status(output, "running", status["stage"])
    try:
        _render(source, recipe, output, partial, size=size, fps=fps, status=status)
    except BaseException as exc:
        write_status(output, "failed", status["stage"], error=str(exc) or type(exc).__name__)
        raise
    write_status(output, "complete", "verified")


def _render(source, recipe, output, partial, *, size, fps, status):
    spec = graph_spec(recipe["camera"], recipe["rastermoves"])
    contract = verify_generation_contract(recipe, spec)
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
    ffmpeg = preflight(spec)
    status["stage"] = "generating"
    write_status(output, "running", status["stage"], frame=0, frame_count=count)
    command = [
        ffmpeg,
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
                    write_status(output, "running", status["stage"], frame=frame + 1, frame_count=count)
                    receipts.append({"frame": frame, "seconds": time, **report})
                    print(f"Frame {frame + 1}/{count}: {report.get('generated_tiles', 0)} tiles", flush=True)
                if report.get("strategy") == "timeline":
                    newest = report
            encoder.stdin.close()
            status["stage"] = "encoding"
            write_status(output, "running", status["stage"], frame=count, frame_count=count)
            if encoder.wait(timeout=60):
                raise RuntimeError("Video encoder failed")
        except BaseException:
            if encoder.poll() is None:
                encoder.kill()
            raise
    if not newest.get("generated_tiles"):
        raise RuntimeError("The authored flight never generated any detail")
    status["stage"] = "decoding for verification"
    write_status(output, "running", status["stage"])
    subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(partial), "-f", "null", "-"],
        check=True,
        timeout=max(60, duration * 4),
    )
    output.with_suffix(".report.json").write_text(
        json.dumps(
            {
                "frame_count": count,
                "generation_contract": contract,
                "last_depth_report": newest,
                "samples": receipts,
            },
            indent=2,
            default=str,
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

"""Rebuild the optional sharp RasterMoves underlay from the same original cover."""

import argparse
from contextlib import closing
import json
from math import ceil
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from PIL import Image

from framerudiments.asset_ipc import asset_job
from framerudiments.video_adapters import finalize_staged_mp4

from framerudiments.bitmap_camera import DeepZoomBitmap
from framerudiments.effect_graph import EffectGraph

from generate_depths import SPAN_SHA256, digest, load_rgb, writable_probe


def build_pyramid(source, manifest):
    tile, overlap = 256, 1
    manifest.write_text(
        f'<Image TileSize="{tile}" Overlap="{overlap}" Format="png" '
        'xmlns="http://schemas.microsoft.com/deepzoom/2008">'
        f'<Size Width="{source.width}" Height="{source.height}"/></Image>',
        encoding="utf-8",
    )
    bitmap = DeepZoomBitmap(manifest)
    for level in range(bitmap.max_level + 1):
        w, h = bitmap.level_size(level)
        mip = source.resize((w, h), Image.Resampling.LANCZOS)
        for y in range(ceil(h / tile)):
            for x in range(ceil(w / tile)):
                dest = bitmap.root / bitmap.tile_name(level, x, y)
                dest.parent.mkdir(parents=True, exist_ok=True)
                mip.crop(
                    (
                        max(0, x * tile - overlap),
                        max(0, y * tile - overlap),
                        min(w, (x + 1) * tile + overlap),
                        min(h, (y + 1) * tile + overlap),
                    )
                ).save(dest, compress_level=1)


def graph_spec(project, manifest, span_file, *, prebuild=True):
    return {
        "nodes": [
            {"id": "canvas", "type": "source"},
            {
                "id": "camera",
                "type": "bitmap_camera",
                "inputs": ["canvas"],
                "bitmap_manifest": str(manifest),
                "field_camera_timeline": project["field_camera_timeline"],
                "rastermoves_zoom": {
                    "strategy": "timeline",
                    "lod_prebuild": prebuild,
                    "depth_step": 2,
                    "tile_size": 256,
                    "context_pad": 16,
                    "seam_blend": 12,
                    "cache_tiles": 384,
                    "model_sha256": SPAN_SHA256,
                    "session": {
                        "model": "4x-SPANkendata",
                        "model_file": str(span_file),
                        "backend": "onnx",
                        "device": "cpu",
                        "offline": True,
                        "strict_checksums": True,
                    },
                    "upscale": {"tile": 0, "force_tiling": False},
                },
            },
        ],
        "output": "camera",
    }


@asset_job("zoom-transit-render")
def render(project, source, span_file, output, still=None):
    output = output.resolve()
    side, fps = project["width"], project["fps"]
    writable_probe(output.parent)
    with TemporaryDirectory(prefix=".transit-", dir=output.parent) as folder:
        work = Path(folder)
        manifest = work / "source.dzi"
        build_pyramid(source, manifest)
        movie = work / "underlay.mp4"
        spec = graph_spec(project, manifest, span_file.resolve(), prebuild=still is None)
        frame = Image.new("RGBA", (side, side))
        with closing(EffectGraph(spec, asset_base=work)) as graph:

            def at(time):
                return graph.render({"canvas": frame}, context=SimpleNamespace(output_seconds=time))

            if still is not None:
                image = at(still)
                temp = work / "still.png"
                image.save(temp)
                temp.replace(output)
                return
            command = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pixel_format",
                "rgb24",
                "-video_size",
                f"{side}x{side}",
                "-framerate",
                str(fps),
                "-i",
                "pipe:",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "17",
                "-maxrate",
                "9M",
                "-bufsize",
                "9M",
                "-threads",
                "4",
                "-vf",
                "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-colorspace",
                "bt709",
                "-movflags",
                "+faststart",
                str(movie),
            ]
            with subprocess.Popen(command, stdin=subprocess.PIPE) as enc:
                try:
                    for i in range(project["frame_count"]):
                        enc.stdin.write(at(i / fps).convert("RGB").tobytes())
                        report = graph.rastermoves_reports()["camera"]
                        if i > 0 and report["model_calls"]:
                            raise ValueError(f"Unexpected model work at frame {i}: prebuild missed coverage.")
                        if i % 120 == 0:
                            print(f"Transit frame {i} / {project['frame_count']}", flush=True)
                finally:
                    enc.stdin.close()
                if enc.wait():
                    raise RuntimeError("FFmpeg did not encode the transit.")
        finalize_staged_mp4(movie, output, width=side, height=side, fps=fps, frames=project["frame_count"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--span-file", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--still", type=float, help="Render one original-timeline pose (PNG) instead of the full video"
    )
    args = cli.parse_args()
    if args.output.suffix.lower() != (".png" if args.still is not None else ".mp4"):
        cli.error("Use a .png output with --still, or .mp4 for the video.")
    if digest(args.span_file) != SPAN_SHA256:
        cli.error("The supplied SPAN model does not match the pinned checksum.")
    source = load_rgb(args.source)
    if source.width != source.height:
        cli.error("The source artwork must be square.")
    render(
        json.loads(args.project.read_text(encoding="utf-8")), source, args.span_file, args.output, args.still
    )


if __name__ == "__main__":
    main()

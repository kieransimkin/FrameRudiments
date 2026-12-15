"""Render the prompt-conditioned Christmas Tat flight from registered depth assets."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory
from typing import NamedTuple

import numpy as np
from PIL import Image

from framerudiments.asset_ipc import asset_job
from framerudiments.video_adapters import finalize_staged_mp4

from framerudiments.fractal_camera import CameraTimeline
from framerudiments.raster_coverage import coverage_opacity, pixel_coverage


class Bounds(NamedTuple):
    x: float
    y: float
    side: float


@dataclass(frozen=True)
class Layer:
    name: str
    bounds: Bounds
    texture: Image.Image


def load_rgb(path):
    with Image.open(path) as image:
        return image.convert("RGB")


def world_bounds(anchor, zoom):
    width = 1 / zoom
    return Bounds(anchor[0] * (1 - width), anchor[1] * (1 - width), width)


def project(bounds, center, zoom, size):
    origin = center[0] - 0.5 / zoom, center[1] - 0.5 / zoom
    x, y, w = (
        (bounds.x - origin[0]) * size * zoom,
        (bounds.y - origin[1]) * size * zoom,
        bounds.side * size * zoom,
    )
    return tuple(0.0 if abs(v) < 1e-9 else v for v in (x, y, w, w))


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def sample(texture, rect, roi):
    x, y, w, h = rect
    a, b, c, d = roi
    ix, iy = texture.width, texture.height
    # One-pixel slivers may project beyond the image by a fraction.
    # Resample the padded texture and use independent pixel-edge coverage.
    box = ((a - x) * ix / w, (b - y) * iy / h, (c - x) * ix / w, (d - y) * iy / h)
    if box == (0.0, 0.0, ix, iy):
        return np.asarray(texture.resize((c - a, d - b), Image.Resampling.LANCZOS))
    if min(w, h) < 1:
        return np.asarray(texture.resize((1, 1), Image.Resampling.BOX))
    box = (max(0.0, box[0]), max(0.0, box[1]), min(ix, box[2]), min(iy, box[3]))
    return np.asarray(texture.resize((c - a, d - b), Image.Resampling.LANCZOS, box=box))


def compose(layers, center, zoom, side, underlay=None):
    projected = [project(layer.bounds, center, zoom, side) for layer in layers]
    coverage = [coverage_opacity(rect, (side, side)) for rect in projected]
    # Roundoff at an exact fit must not tint the pure 32× tile with the underlay.
    base = max((i for i, opacity in enumerate(coverage) if opacity >= 1 - 1e-12), default=-1)
    if base >= 0:
        out = sample(layers[base].texture, projected[base], (0, 0, side, side)).astype(np.float32)
    elif underlay is not None:
        out = np.asarray(underlay, dtype=np.float32).copy()
    else:
        raise ValueError("The camera needs an opaque full-frame source or an underlay.")
    for i in range(base + 1, len(layers)):
        x, y, w, h = projected[i]
        a, b = max(0, floor(x)), max(0, floor(y))
        c, d = min(side, ceil(x + w)), min(side, ceil(y + h))
        if a >= c or b >= d or not coverage[i]:
            continue
        wx, wy = pixel_coverage(a, c, x, w), pixel_coverage(b, d, y, h)
        # Feather partial tile edges, tapering the feather away as the image
        # covers the viewport. A fully fitting tile is never faded or sharpened.
        px = np.arange(a, c, dtype=np.float32) + 0.5 - x
        py = np.arange(b, d, dtype=np.float32) + 0.5 - y
        edge_x = smooth(np.minimum(px, w - px) / max(1, w * 0.08))
        edge_y = smooth(np.minimum(py, h - py) / max(1, h * 0.08))
        feather = 1 - smooth((coverage[i] - 0.90) / 0.10)
        opacity = np.float32(coverage[i]) * wy[:, None] * wx[None, :]
        opacity *= 1 - feather * (1 - edge_y[:, None] * edge_x[None, :])
        patch = out[b:d, a:c]
        patch += opacity[..., None] * (sample(layers[i].texture, projected[i], (a, b, c, d)) - patch)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def registered_layers(project, manifest_path):
    info = json.loads(manifest_path.read_text(encoding="utf-8"))
    anchors = {"left": project["left_anchor"], "right": project["right_anchor"]}
    layers = []
    for entry in info["layers"]:
        root, name = entry["branch"], entry["file"]
        if root not in anchors or Path(name).name != name:
            raise ValueError("Depth assets must be basenames in the left/ or right/ folder.")
        path = manifest_path.parent / root / name
        if sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"Depth asset failed its recorded SHA-256: {path}")
        image = load_rgb(path)
        if image.size != (1536, 1536) or entry["prompt"] != info.get("prompt", "snails"):
            raise ValueError(f"Unexpected dimensions or prompt in depth asset: {path}")
        layers.append(Layer(f"{root}-{entry['zoom']}x", world_bounds(anchors[root], entry["zoom"]), image))
    return layers


def chart(project, timeline):
    side = project["source_width"]
    poses = []
    for i in range(project["frame_count"]):
        time = i / project["fps"]
        center, zoom = timeline.path_at(time)
        poses.append(
            {
                "frame": i,
                "time": time,
                "center": list(center),
                "zoom": zoom,
                "source_window": [side / zoom, side / zoom],
            }
        )
    fps = project["fps"]
    a, m, b = (round(project[k] * fps) for k in ("pan_start", "pan_midpoint", "pan_end"))
    transit = poses[a : b + 1]
    zs = [p["zoom"] for p in transit]
    xs = [p["center"][0] for p in transit]
    mid = m - a
    if not (
        zs[0] == zs[-1] == 32
        and zs[mid] == 8
        and all(x < y for x, y in zip(xs, xs[1:]))
        and all(x > y for x, y in zip(zs[:mid], zs[1 : mid + 1]))
        and all(x < y for x, y in zip(zs[mid:], zs[mid + 1 :]))
    ):
        raise ValueError("Expected a continuous 32× → 8× → 32× traverse.")
    return poses


@asset_job("zoom-flight-render")
def encode(project, poses, layers, output, underlay=None):
    side, fps = project["width"], project["fps"]
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    args = [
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
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-preset",
        "fast",
        "-crf",
        "17",
        "-maxrate",
        "9M",
        "-bufsize",
        "9M",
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
    ]
    with TemporaryDirectory(prefix=".christmas-tat-pan-", dir=output.parent) as folder:
        work = Path(folder)
        probe = work / "probe"
        probe.write_text("ready")
        if probe.read_text() != "ready":
            raise OSError(f"Write/read probe failed in {work}")
        probe.replace(work / "probe-ok")
        (work / "probe-ok").unlink()
        temp = work / "video.mp4"
        with ExitStack() as stack:
            if underlay:
                decode = stack.enter_context(
                    Popen(
                        [
                            "ffmpeg",
                            "-v",
                            "error",
                            "-xerror",
                            "-i",
                            str(underlay),
                            "-vf",
                            "scale=in_color_matrix=bt709:in_range=tv:out_range=full",
                            "-f",
                            "rawvideo",
                            "-pix_fmt",
                            "rgb24",
                            "-threads",
                            "2",
                            "pipe:1",
                        ],
                        stdout=PIPE,
                    )
                )
                layers = [layer for layer in layers if layer.bounds.side < 1]
            else:
                decode = None
            enc = stack.enter_context(Popen([*args, str(temp)], stdin=PIPE))
            try:
                for pose in poses:
                    if decode:
                        raw = decode.stdout.read(side * side * 3)
                        if len(raw) != side * side * 3:
                            raise ValueError("Underlay ended early or is not 1080 × 1080.")
                        bg = np.frombuffer(raw, dtype=np.uint8).reshape(side, side, 3)
                    else:
                        bg = None
                    frame = compose(layers, pose["center"], pose["zoom"], side, bg)
                    enc.stdin.write(frame.tobytes())
                    if pose["frame"] % 120 == 0:
                        print(f"Frame {pose['frame']} / {len(poses)}", flush=True)
                if decode and (decode.stdout.read(1) or decode.wait()):
                    raise ValueError("Underlay must contain exactly the same timeline and frame count.")
            finally:
                enc.stdin.close()
                if decode and decode.poll() is None:
                    decode.stdout.close()
            if enc.wait():
                raise RuntimeError("FFmpeg did not encode the flight.")
        finalize_staged_mp4(temp, output, width=side, height=side, fps=fps, frames=len(poses))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    parser.add_argument("--assets", type=Path, help="Manifest of lossless Snails depth assets")
    parser.add_argument("--output", type=Path, help="1080p60 MP4 to create")
    parser.add_argument("--underlay", type=Path, help="Optional matching RasterMoves transit video")
    parser.add_argument("--verify-timeline", action="store_true", help="Check animation without any media")
    args = parser.parse_args()
    project = json.loads(args.project.read_text(encoding="utf-8"))
    poses = chart(project, CameraTimeline(project))
    for key in ("pan_start", "pan_midpoint", "pan_end"):
        frame = round(project[key] * project["fps"])
        pose = poses[frame]
        print(
            f"{pose['time']:.2f}s: {pose['zoom']:.0f}×, centre {pose['center']}, "
            f"{pose['source_window'][0]:g} original pixels across",
            flush=True,
        )
    if not args.verify_timeline:
        if not args.assets or not args.output:
            parser.error("rendering requires --assets and --output")
        encode(project, poses, registered_layers(project, args.assets), args.output, args.underlay)


if __name__ == "__main__":
    main()

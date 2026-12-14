"""Render the approved Christmas Tat cut from its lossless, verified depth assets."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from framerudiments.raster_coverage import RasterCoverage


def zoom_clock(frame, hold, ease_in, step, octaves, ease_out):
    end = octaves*step + ease_in/2
    t = min(max(frame-hold, 0), end+ease_out)
    if t < ease_in:
        u = t/ease_in
        value = ease_in*(u**3-.5*u**4)/step
    elif t <= end:
        value = (t-ease_in/2)/step
    else:
        u = (t-end)/ease_out
        value = octaves+ease_out*(u-u**3+.5*u**4)/step
    return 2**value


def load_assets(manifest, assets):
    info = json.loads(manifest.read_text(encoding="utf-8"))
    images, births = [], []
    for i, row in enumerate(info["sequence"]):
        file = row["frame"]
        if Path(file).name != file or row["depth"] != i+1 or row["zoom"] != 2**i:
            raise ValueError(f"invalid level {i+1} in the project asset manifest")
        p = assets / file
        if not p.is_file():
            raise ValueError(f"Missing depth {i+1}: {p}. Extract all six lossless ZIPs into --assets.")
        if sha256(p.read_bytes()).hexdigest() != row["png_sha256"]:
            raise ValueError(f"Depth {i+1} PNG checksum mismatch: {p}")
        with Image.open(p) as im:
            dec = im.convert("RGB")
        if sha256(dec.tobytes()).hexdigest() != row["decoded_rgb_sha256"]:
            raise ValueError(f"Depth {i+1} decoded pixel checksum mismatch")
        if list(dec.size) != info["resolution_px"]:
            raise ValueError(f"Depth {i+1} dimensions don't match project")
        images.append(dec)
        births.append(row["zoom"])
    return images, births, info["normalized_fixed_camera_anchor"]


def render(project, assets, output):
    p = json.loads(project.read_text(encoding="utf-8"))
    if p["opacity"] != "coverage" or p["color_space"] != "bt709":
        raise ValueError("This reference project requires coverage opacity and BT.709.")
    images, births, anchor = load_assets(project.parent/p["manifest"], assets)
    if len(images) != 16:
        raise ValueError("The approved Christmas Tat cut has sixteen levels.")
    canvas = tuple(p["canvas"])
    renderer = RasterCoverage(images, births, canvas, anchor)
    hold, tail = p["opening_hold_frames"], p["closing_hold_frames"]
    step, ease_in, ease_out = (p[k] for k in ("frames_per_octave", "ease_in_frames", "ease_out_frames"))
    order = len(images)-1
    frames = hold+order*step+ease_in//2+ease_out+tail+1
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y", "-f", "rawvideo",
        "-pixel_format", "rgb24", "-video_size", f"{canvas[0]}x{canvas[1]}",
        "-framerate", str(p["fps"]), "-i", "pipe:0", "-an", "-c:v", "libx264",
        "-threads", "6", "-preset", "fast", "-crf", str(p["crf"]), "-maxrate", "10600k",
        "-bufsize", "9000k", "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-movflags", "+faststart", "-metadata", "title=Christmas Tat | Knot Zoom",
    ]
    if output.suffix.lower() != ".mp4":
        raise ValueError("--output must be an MP4 file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".christmas-tat-", dir=output.parent) as folder:
        temp = Path(folder)
        probe = temp / "probe"
        probe.write_bytes(b"write-read-rename")
        assert probe.read_bytes() == b"write-read-rename"
        probe.replace(temp / "probe-ok")
        (temp / "probe-ok").unlink()
        working = temp/"render.mp4"
        with subprocess.Popen([*cmd, str(working)], stdin=subprocess.PIPE) as enc:
            try:
                for i in range(frames):
                    zoom = zoom_clock(i, hold, ease_in, step, order, ease_out)
                    im, _ = renderer.render(zoom)
                    enc.stdin.write(im.convert("RGB").tobytes())
            finally:
                enc.stdin.close()
            if enc.wait():
                raise RuntimeError("FFmpeg failed to encode the example")
        working.replace(output)
    print(f"Rendered {frames} frames to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).with_name("project.json"))
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(args.project, args.assets, args.output)


if __name__ == "__main__":
    main()

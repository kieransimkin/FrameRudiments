"""Export frame-aligned display slices and a perspective-mapped offline stage view."""

import argparse
from contextlib import ExitStack
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .asset_ipc import asset_directory, asset_job
from .encoding import binaries, probe
from .io import fields, file_ref, integer, number, parse_json, sha256 as file_hash
from .preview_stream_profile import temporary_preflight
from .video_adapters import VideoInput

SCHEMA = "framerudiments.stage-layout.v1"
MAX_FRAMES = 36000
MAX_PIXELS = 8_294_400


def dimensions(value, label):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label} needs width and height")
    w, h = (integer(v, label, minimum=16, maximum=4096) for v in value)
    if w % 2 or h % 2 or w * h > MAX_PIXELS:
        raise ValueError(f"{label} must have even dimensions within the pixel budget")
    return w, h


def coords(value, count, label):
    if not isinstance(value, list) or len(value) != count:
        raise ValueError(f"{label} requires {count} normalized coordinates")
    return tuple(number(v, label, minimum=0, maximum=1) for v in value)


def homography(points, size):
    """Solve destination-to-source coordinates; Pillow gathers pixels."""
    import numpy as np

    w, h = size
    rows, values = [], []
    for (x, y), (u, v) in zip(points, ((0, 0), (w, 0), (w, h), (0, h)), strict=True):
        rows.extend(([x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]))
        values.extend((u, v))
    try:
        out = np.linalg.solve(rows, values)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Stage quad has a singular projection") from exc
    divisors = [1 + out[6] * x + out[7] * y for x, y in points]
    if min(divisors) <= 1e-6 or not np.isfinite(out).all():
        raise ValueError("Stage quad has an unstable projection")
    return tuple(out)


@dataclass(frozen=True)
class Surface:
    key: str
    label: str
    size: tuple
    crop: tuple
    corners: tuple
    box: tuple
    coefficients: tuple
    mirror: bool

    def screen(self, image):
        width, height = image.size
        x, y, r, b = self.crop
        out = image.transform(
            self.size,
            Image.Transform.EXTENT,
            (x * width, y * height, r * width, b * height),
            Image.Resampling.BICUBIC,
        )
        return out.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if self.mirror else out

    def project(self, image):
        left, top, right, bottom = self.box
        return image.convert("RGBA").transform(
            (right - left, bottom - top),
            Image.Transform.PERSPECTIVE,
            self.coefficients,
            Image.Resampling.BICUBIC,
            fillcolor=(0, 0, 0, 0),
        )


class Layout:
    def __init__(self, data):
        fields(data, {"schema", "source", "preview", "surfaces"}, "stage layout")
        if data.get("schema") != SCHEMA:
            raise ValueError("Expected framerudiments.stage-layout.v1")
        preview = data.get("preview")
        fields(preview, {"size", "background"}, "stage preview")
        self.size = dimensions(preview.get("size"), "preview size")
        if not isinstance(preview.get("background", "#11182b"), str):
            raise ValueError("Stage preview background needs a CSS colour")
        self.colour = ImageColor.getcolor(preview.get("background", "#11182b"), "RGB")
        rows = data.get("surfaces")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
            raise ValueError("Stage needs 1..8 surfaces")
        self.surfaces = []
        ids = {"preview", "calibration"}
        for row in rows:
            fields(row, {"id", "label", "size", "crop", "quad", "mirror"}, "stage surface")
            key = row.get("id")
            if not isinstance(key, str) or not re.fullmatch("[a-z][a-z0-9-]{0,31}", key) or key in ids:
                raise ValueError("Stage surface IDs must be unique, non-reserved lowercase slugs")
            ids.add(key)
            label = row.get("label", key)
            if not isinstance(label, str) or not label.isprintable() or not 1 <= len(label) <= 48:
                raise ValueError("Stage surface label must be short printable text")
            size = dimensions(row.get("size"), "surface size")
            crop = coords(row.get("crop", [0, 0, 1, 1]), 4, "surface crop")
            if min(crop[2] - crop[0], crop[3] - crop[1]) < 0.005:
                raise ValueError("Stage crop must be ordered and non-empty")
            mirror = row.get("mirror", False)
            if type(mirror) is not bool:
                raise ValueError("Stage mirror must be boolean")
            quad = row.get("quad")
            if not isinstance(quad, list) or len(quad) != 4:
                raise ValueError("Stage preview quad needs top-left, top-right, bottom-right and bottom-left")
            corners = tuple(coords(p, 2, "surface corner") for p in quad)
            for i in range(4):
                a, b, c = corners[i - 2], corners[i - 1], corners[i]
                cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                if cross < 0.0001:
                    raise ValueError("Stage preview quad must be convex and consistently clockwise")
            w, h = self.size
            pixel = tuple((x * w, y * h) for x, y in corners)
            left, top = math.floor(min(x for x, _ in pixel)), math.floor(min(y for _, y in pixel))
            right, bottom = math.ceil(max(x for x, _ in pixel)), math.ceil(max(y for _, y in pixel))
            if min(right - left, bottom - top) < 8:
                raise ValueError("Stage quad is too small for the preview")
            coeffs = homography([(x - left, y - top) for x, y in pixel], size)
            self.surfaces.append(
                Surface(key, label, size, crop, pixel, (left, top, right, bottom), coeffs, mirror)
            )
        if sum(w * h for w, h in [self.size, *(s.size for s in self.surfaces)]) > 2 * MAX_PIXELS:
            raise ValueError("Stage surfaces exceed the combined pixel budget")

    def background(self):
        board = Image.new("RGB", self.size, self.colour)
        p = ImageDraw.Draw(board)
        w, h = self.size
        accent = tuple(min(255, c + 16) for c in self.colour)
        for gap in range(h // 2, h, max(12, h // 37)):
            p.line((0, gap, w, gap), fill=accent)
        for x in range(-w, 2 * w, max(16, w // 12)):
            p.line((w * 0.5 + (x - w * 0.5) * 0.27, h // 2, x, h), fill=accent)
        return board.convert("RGBA")

    def draw(self, image, backdrop):
        slices = [surface.screen(image) for surface in self.surfaces]
        stage = backdrop.copy()
        for surface, screen in zip(self.surfaces, slices, strict=True):
            tile = surface.project(screen)
            stage.alpha_composite(tile, surface.box[:2])
        return stage.convert("RGB"), slices

    def calibration(self):
        backdrop = self.background()
        colors = ("#41628a", "#553e79", "#315d68", "#934947")
        font = ImageFont.load_default(size=max(8, min(25, self.size[1] // 28)))
        preview = backdrop.copy()
        ink = ImageDraw.Draw(preview)
        for n, s in enumerate(self.surfaces):
            ink.polygon(s.corners, fill=colors[n % len(colors)], outline="#99bddc", width=1)
            x, y = (sum(point[i] for point in s.corners) / 4 for i in (0, 1))
            ink.text((x, y - 12), s.label, font=font, anchor="mm", fill="#fff4ef")
            ink.text((x, y + 12), f"{s.size[0]} x {s.size[1]}", font=font, anchor="mm", fill="#cde7fa")
            for i, (a, b) in enumerate(s.corners, 1):
                ink.ellipse((a - 3, b - 3, a + 3, b + 3), fill="#f2f8ff")
                ink.text((a + 4, b + 4), str(i), font=font, fill="#f2f8ff")
        return preview.convert("RGB")


def check_clock(video, rate):
    if (
        video.pts[0] != 0
        or video.frame_count > MAX_FRAMES
        or video.nominal_rate != rate
        or any(tick * video.time_base != i / rate for i, tick in enumerate(video.pts))
    ):
        raise ValueError("Stage export requires a zero-origin CFR source with exact presentation timestamps")


def pcm_hash(ffmpeg, path):
    cmd = [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "s16le", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        digest = sha256()
        total = 0
        for chunk in iter(lambda: process.stdout.read(1024 * 1024), b""):
            digest.update(chunk)
            total += len(chunk)
        if process.wait(timeout=30) or not total:
            raise ValueError("Stage export failed to verify soundtrack bytes")
    return digest.hexdigest()


def finish(process):
    if process.poll() is None:
        process.kill()
    process.wait(timeout=30)
    for pipe in (process.stdin, process.stdout):
        if pipe is not None and not pipe.closed:
            pipe.close()


def encode(ffmpeg, path, size, rate, source=None):
    args = [
        ffmpeg,
        "-nostdin",
        "-n",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{size[0]}x{size[1]}",
        "-framerate",
        str(rate),
        "-i",
        "pipe:0",
    ]
    if source is not None:
        args += ["-i", str(source), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"]
    else:
        args += ["-map", "0:v:0", "-an"]
    args += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-movflags",
        "+faststart",
        str(path),
    ]
    return subprocess.Popen(args, stdin=subprocess.PIPE)


@asset_job("stage-export")
def export(layout_path, output, *, ffmpeg=None, ffprobe=None):
    layout_path, output = Path(layout_path).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    temporary_preflight(output.parent)
    with layout_path.open("rb") as layout_stream:
        layout_bytes = layout_stream.read(128 * 1024 + 1)
    if len(layout_bytes) > 128 * 1024:
        raise ValueError("Stage layout exceeds 128 KiB")
    layout_digest = sha256(layout_bytes).hexdigest()
    cfg = parse_json(layout_bytes.decode("utf-8-sig"))
    layout = Layout(cfg)
    ref = file_ref(cfg["source"], layout_path.parent)
    ffmpeg, ffprobe = binaries(ffmpeg=ffmpeg, ffprobe=ffprobe)
    source = VideoInput.open(ref["path"], sha256=ref["sha256"], ffprobe=ffprobe)
    rate = source.nominal_rate
    if not 1 <= rate <= 120 or source.width * source.height > MAX_PIXELS:
        raise ValueError("Stage source exceeds the supported pixel or frame rate budget")
    check_clock(source, rate)
    streams = probe(source.path, ffprobe)["streams"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    videos = [s for s in streams if s["codec_type"] == "video"]
    if (
        len(videos) != 1
        or len(audio) > 1
        or any(s["codec_name"] != "aac" or s.get("start_pts") != 0 for s in audio)
        or any(float(x.get("rotation", 0)) != 0 for x in videos[0].get("side_data_list", []))
    ):
        raise ValueError("Stage master needs one unrotated video and zero or one zero-origin AAC soundtrack")
    if audio:
        track = audio[0]
        duration = int(track["duration_ts"]) * Fraction(track["time_base"])
        if abs(duration - source.frame_count / rate) > 1 / rate:
            raise ValueError("Stage soundtrack extent differs from the video by more than one frame")
    expected_pcm = pcm_hash(ffmpeg, source.path) if audio else None
    items = [("preview", layout.size), *((s.key, s.size) for s in layout.surfaces)]
    backdrop = layout.background()
    with TemporaryDirectory(prefix=".stage-export-", dir=output.parent) as parent:
        work = Path(parent) / "package"
        work.mkdir()
        with ExitStack() as processes:
            readers = subprocess.Popen(
                [
                    ffmpeg,
                    "-nostdin",
                    "-v",
                    "error",
                    "-noautorotate",
                    "-i",
                    str(source.path),
                    "-map",
                    "0:v:0",
                    "-fps_mode",
                    "passthrough",
                    "-threads",
                    "2",
                    "-c:v",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "-",
                ],
                stdout=subprocess.PIPE,
            )
            processes.callback(finish, readers)
            writers = []
            for name, size in items:
                child = encode(
                    ffmpeg,
                    work / f"{name}.mp4",
                    size,
                    rate,
                    source.path if name == "preview" and audio else None,
                )
                processes.callback(finish, child)
                writers.append(child)
            nbytes = source.width * source.height * 3
            for frame in range(source.frame_count):
                raw = readers.stdout.read(nbytes)
                if len(raw) != nbytes:
                    raise ValueError(f"Stage source ended before frame {frame}")
                image = Image.frombytes("RGB", (source.width, source.height), raw)
                stage, slices = layout.draw(image, backdrop)
                if frame == source.frame_count * 2 // 3:
                    stage.save(work / "poster.png")
                for process, rgb in zip(writers, [stage, *slices], strict=True):
                    process.stdin.write(rgb.tobytes())
            if readers.stdout.read(1) or readers.wait(timeout=60):
                raise ValueError("Stage source decode differed from the verified presentation index")
            for process in writers:
                process.stdin.close()
                if process.wait(timeout=120):
                    raise ValueError("Stage output encoding failed")
        findings = {}
        for name, size in items:
            file = work / f"{name}.mp4"
            digest = file_hash(file)
            video = VideoInput.open(file, sha256=digest, ffprobe=ffprobe)
            check_clock(video, rate)
            if video.frame_count != source.frame_count or (video.width, video.height) != size:
                raise ValueError("Stage output geometry or decoded frame count changed")
            audio_streams = [s for s in probe(file, ffprobe)["streams"] if s["codec_type"] == "audio"]
            carries = name == "preview" and bool(audio)
            if len(audio_streams) != int(carries) or (
                carries and (audio_streams[0].get("start_pts") != 0 or pcm_hash(ffmpeg, file) != expected_pcm)
            ):
                raise ValueError("Stage output soundtrack differs from the source")
            findings[name] = dict(
                size=list(size),
                frames=video.frame_count,
                rate=str(rate),
                sha256=digest,
                soundtrack=bool(carries),
            )
        if file_hash(source.path) != source.sha256:
            raise ValueError("Stage master changed during export")
        if file_hash(layout_path) != layout_digest:
            raise ValueError("Stage layout changed during export")
        layout.calibration().save(work / "calibration.png")
        receipt = dict(
            schema="framerudiments.stage-export.v1",
            status="passed",
            source_sha256=source.sha256,
            layout_sha256=layout_digest,
            source_pcm_sha256=expected_pcm,
            frame_count=source.frame_count,
            fps=str(rate),
            outputs=findings,
            surface_ids=[s.key for s in layout.surfaces],
            preview_order="later authored surfaces cover earlier surfaces at overlaps",
        )
        (work / "evidence.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        if output.exists():
            raise FileExistsError(output)
        work.rename(output)
    asset_directory(output)
    return receipt


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    args = parser.parse_args()
    print(json.dumps(export(args.layout, args.output, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe), indent=2))


if __name__ == "__main__":
    cli()

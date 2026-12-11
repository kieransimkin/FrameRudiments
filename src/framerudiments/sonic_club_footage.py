"""Pinned prepared RGB footage on the project's exact source-slice clock."""

import argparse
from functools import lru_cache
import json
import math
from pathlib import Path

from PIL import Image, ImageOps

from .io import fields, integer, number, read_json, sha256
from .video_adapters import MANIFEST_SCHEMA, _rate

MAX_FRAMES = 12_000
MAX_PIXELS = 8_388_608
MAX_REF_BYTES = 2 * 1024**3


class PreparedClubFootage:
    """Read a prepared CFR manifest without invoking a decoder at render time."""

    def __init__(self, project, config):
        fields(config, {"manifest", "offset_seconds", "edge", "fit"}, "Club Lens footage")
        manifest = project.ref(config["manifest"])
        if manifest["bytes"] > 4 * 1024 * 1024:
            raise ValueError("Club Lens footage manifest exceeds 4 MiB")
        document = read_json(manifest["path"])
        fields(document, {"schema", "width", "height", "fps", "frames"}, "Club Lens frames manifest")
        if document.get("schema") != MANIFEST_SCHEMA:
            raise ValueError("Club Lens needs a framerudiments.video-frames.v1 manifest")
        self.width = integer(document.get("width"), "Footage width", minimum=16, maximum=8192)
        self.height = integer(document.get("height"), "Footage height", minimum=16, maximum=8192)
        if self.width * self.height > MAX_PIXELS:
            raise ValueError("Club Lens footage frame exceeds its pixel budget")
        self.rate = _rate(document["fps"])
        self.offset = number(
            config.get("offset_seconds", 0), "Club Lens footage offset", minimum=0, maximum=3600
        )
        self.fit = config.get("fit", "cover")
        self.edge = config.get("edge", "hold")
        if self.edge not in ("hold", "loop", "error") or self.fit not in ("cover", "contain"):
            raise ValueError("Footage edge must be hold/loop/error and fit must be cover/contain")
        rows = document.get("frames")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_FRAMES:
            raise ValueError("Club Lens footage needs 1..12000 pinned frames")
        folder = Path(manifest["path"]).parent
        refs = []
        examined = {}
        total = 0
        for row in rows:
            fields(row, {"path", "sha256"}, "Club Lens footage frame")
            if not isinstance(row.get("path"), str) or not isinstance(row.get("sha256"), str):
                raise ValueError("Prepared footage frame requires a path and its SHA-256")
            path = (folder / row["path"]).resolve()
            key = (str(path), row["sha256"])
            if key not in examined:
                item = project.ref(dict(path=str(path), sha256=row["sha256"]))
                total += item["bytes"]
                if total > MAX_REF_BYTES:
                    raise ValueError("Club Lens footage exceeds 2 GiB of unique prepared PNGs")
                examined[key] = item
            refs.append(examined[key])
        self.refs = tuple(refs)
        self._cached = lru_cache(maxsize=2)(self._frame)
        self.evidence = dict(
            manifest=manifest,
            size=[self.width, self.height],
            fps=str(self.rate),
            frames=len(self.refs),
            fit=self.fit,
            edge=self.edge,
            offset_seconds=self.offset,
            clock="source excerpt seconds relative to its first sample",
        )

    def index(self, elapsed):
        q = (elapsed + self.offset) * float(self.rate)
        nearest = round(q)
        i = nearest if abs(q - nearest) < 1e-8 else math.floor(q)
        if self.edge == "loop":
            return i % len(self.refs)
        if self.edge == "error" and not 0 <= i < len(self.refs):
            raise ValueError("Club Lens requested footage outside the prepared frame sequence")
        return min(len(self.refs) - 1, max(0, i))

    def _frame(self, index, size):
        ref = self.refs[index]
        if sha256(ref["path"]) != ref["sha256"]:
            raise ValueError("Prepared Club Lens footage frame changed during rendering")
        with Image.open(ref["path"]) as raw:
            if raw.format != "PNG" or raw.size != (self.width, self.height) or raw.mode != "RGB":
                raise ValueError("Prepared Club Lens frames must be fixed-size RGB PNGs")
            frame = raw.convert("RGBA")
        if self.fit == "cover":
            return ImageOps.fit(frame, size, method=Image.Resampling.LANCZOS)
        result = Image.new("RGBA", size)
        frame = ImageOps.contain(frame, size, method=Image.Resampling.LANCZOS)
        result.alpha_composite(frame, ((size[0] - frame.width) // 2, (size[1] - frame.height) // 2))
        return result

    def draw(self, canvas, elapsed):
        index = self.index(elapsed)
        canvas.alpha_composite(self._cached(index, canvas.size))
        return index


def write_footage_manifest(directory, fps, output=None):
    """Pin an existing sequential RGB PNG extraction as exact-rational CFR footage."""
    folder = Path(directory).resolve(strict=True)
    rate = _rate(fps)
    target = Path(output).resolve() if output else folder / "frames.json"
    if target.parent != folder or target.suffix.lower() != ".json":
        raise ValueError("Write the footage manifest as JSON alongside its frame files")
    frames = sorted(folder.glob("[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].png"))
    if not 1 <= len(frames) <= MAX_FRAMES:
        raise ValueError("Expected 1..12000 sequential PNGs named with eight decimal digits")
    first = int(frames[0].stem)
    rows = []
    dimensions = None
    total = 0
    for i, path in enumerate(frames):
        if int(path.stem) != first + i:
            raise ValueError("Prepared footage sequence has a missing frame")
        total += path.stat().st_size
        if total > MAX_REF_BYTES:
            raise ValueError("Club Lens footage exceeds 2 GiB of prepared PNGs")
        digest = sha256(path)
        with Image.open(path) as raw:
            if (
                raw.format != "PNG"
                or raw.mode != "RGB"
                or raw.width * raw.height > MAX_PIXELS
                or min(raw.size) < 16
            ):
                raise ValueError("Prepared footage needs bounded RGB PNG frames")
            if dimensions is None:
                dimensions = raw.size
            if raw.size != dimensions:
                raise ValueError("Prepared footage dimensions must not change")
        if sha256(path) != digest:
            raise ValueError("Prepared footage frame changed during manifest creation")
        rows.append(dict(path=path.name, sha256=digest))
    document = dict(
        schema=MANIFEST_SCHEMA, width=dimensions[0], height=dimensions[1], fps=str(rate), frames=rows
    )
    with target.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(document, indent=2) + "\n")
    return dict(path=str(target), sha256=sha256(target))


def cli():
    parser = argparse.ArgumentParser(description="Pin numbered RGB PNG frames for Club Lens footage.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--fps", required=True, help="Exact positive rational: e.g. 15 or 30000/1001")
    parser.add_argument("--output", type=Path, help="Optional JSON path beside the PNGs")
    args = parser.parse_args()
    print(json.dumps(write_footage_manifest(args.directory, args.fps, args.output)))


if __name__ == "__main__":
    cli()

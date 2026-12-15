"""Generate just the 32x pan joins, reusing one shared 16x parent for each."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from PIL import Image

from generate_atlases import load_atlases, normal_tiles
from generate_depths import SIDE, Depth, ModelRecipe, atomic_write, digest, save_json, writable_probe

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, viewport
from framerudiments.raster_shared_join import reunite_shared_join, split_shared_join


def join_times(config, flight):
    """One crossing on either side of the minimum zoom in the first pan leg."""
    if "shared_join_times" in config:
        times = tuple(config["shared_join_times"])
    else:
        middle = config["keyframes"][-2]["at"]
        stop = config["keyframes"][-1]["at"]
        times = (flight.start + (middle - flight.start) * 21 / 67, stop - (stop - middle) * 21 / 67)
    if len(times) != 2 or not flight.start < times[0] < times[1] <= flight.forward_last_frame / config["fps"]:
        raise ValueError("Shared joins need two increasing times within the first pan leg.")
    return times


def build_shared_joins(config, flight, anchors, atlas_manifest, output, recipe):
    extension = load_atlases(atlas_manifest, require_matched_detail=True)
    if not any(tile.zoom == 8 and not tile.core for tile in extension):
        raise ValueError("Shared 32x joins require the registered 8x sweep atlas as a parent guide.")
    base = AtlasCompositor(tile for tile in [*extension, *anchors] if tile.zoom <= 8)
    writable_probe(output)
    records = []
    for i, time in enumerate(join_times(config, flight), 1):
        centre, _, _ = flight.at(time)
        # Both branches use the same seed for 16x and for 32x as the anchor
        # recipe; the new join is generated once, not once per side.
        view16 = viewport(centre, 16)
        seed = Image.fromarray(
            np.uint8(np.clip(np.rint(base.draw(view16, (SIDE // 2, SIDE // 2), 8,
                lambda: np.zeros((SIDE // 2, SIDE // 2, 3), np.uint8))), 0, 255))
        )
        parent, _ = recipe(seed, Depth("join", 5, (0.5, 0.5), 0.55, 0.50, 2032), config["prompt"])
        quarter = SIDE // 4
        parent_crop = parent.crop((quarter, quarter, SIDE - quarter, SIDE - quarter))
        image, _ = recipe(parent_crop, Depth("join", 6, (0.5, 0.5), 0.60, 0.50, 2033), config["prompt"])
        if parent.size != (SIDE, SIDE) or image.size != (SIDE, SIDE):
            raise ValueError("The shared join recipe must produce native-size 16x and 32x images.")
        overlap = SIDE // 4
        filenames = {}
        for name, tile in zip(("parent", "left", "right"), (parent_crop, *split_shared_join(image, overlap)), strict=True):
            path = output / f"join-{i:02d}-{name}.png"
            atomic_write(path, lambda temp: tile.save(temp, format="PNG"))
            filenames[name] = {"file": path.name, "sha256": digest(path)}
        records.append({"time": time, "world_xywh": viewport(centre, 32).xywh(), "overlap": overlap, **filenames})
        print(f"Generated shared 16x → 32x join {i}/2", flush=True)
    manifest = output / "shared-joins.json"
    save_json(manifest, {"version": 1, "prompt": config["prompt"], "joins": records})
    load_shared_joins(manifest)
    return manifest


def load_shared_joins(manifest):
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data["version"] != 1:
        raise ValueError("Unknown shared join manifest version.")
    tiles = []
    for row in data["joins"]:
        halves = []
        for part in ("left", "right"):
            record = row[part]
            name = Path(record["file"])
            if name.name != record["file"]:
                raise ValueError("Join image must be a local basename.")
            path = manifest.parent / name
            if digest(path) != record["sha256"]:
                raise ValueError(f"Shared join checksum mismatch: {name}")
            with Image.open(path) as img:
                halves.append(img.convert("RGB"))
        image = reunite_shared_join(*halves, row["overlap"])
        x, y, w, h = row["world_xywh"]
        if image.size != (SIDE, SIDE) or abs(w - 1/32) > 1e-10 or abs(h - 1/32) > 1e-10:
            raise ValueError("Shared join must be a native registered 32x tile.")
        tiles.append(RegisteredTile(Rect(x, y, x+w, y+h), 32, image, join_feather=0.13))
    return tiles


def main():
    from build_flight import camera, model_files

    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("timeline", "anchors", "atlas-manifest", "model-dir", "output-dir"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    cli.add_argument("--device", choices=("auto", "cuda", "cpu"))
    args = cli.parse_args()
    cfg = json.loads(args.timeline.read_text(encoding="utf-8"))
    flight = camera(cfg)
    anchors = normal_tiles(flight.project(cfg), args.anchors)
    span, sd = model_files(args.model_dir, offline=True)
    with ExitStack() as stack:
        recipe = ModelRecipe(stack, span, sd, 4, device=args.device)
        print(build_shared_joins(cfg, flight, anchors, args.atlas_manifest, args.output_dir, recipe))


if __name__ == "__main__":
    main()

"""Full-coverage prompted pan atlas generation using true native parent crops."""

import json
from hashlib import sha256
from dataclasses import replace
from math import log


from generate_depths import SIDE, Depth, atomic_write, digest, pixels, save_json, writable_probe
from swept_extension import shutter_poses

from framerudiments.raster_native_sweep import native_crop_sweep
from framerudiments.raster_moves_monitor import (child_node, emit, emit_output, image_node,
                                                 interested, monitored_zoom, region_id, registered_anchor_id)
from PIL import Image
from framerudiments.raster_pan_atlas import viewport
from framerudiments.raster_swept_detail import partition_swept_plan, plan_swept_depths

PREVIOUS_NATIVE_PASS = "shared-native-parent-sweep-v1"
NATIVE_PASS = "persistent-native-depth-v2"


def reveal_start(depth, floor):
    return max(0.75 * floor, 0.42 * depth)


def reveal_opacity(detail_zoom, depth, floor):
    """A continuous octave-scale reveal, driven by maximum zoom reached."""
    start = reveal_start(depth, floor)
    if detail_zoom <= start:
        return 0.0
    if detail_zoom >= depth:
        return 1.0
    t = log(detail_zoom / start) / log(depth / start)
    return t**3 * (10 + t * (-15 + 6 * t))


def detail_zoom_at(flight, t, z):
    # The authored approach is monotone. At pan-start it has already
    # reached the maximum; no later zoom or clipped view can undo that.
    return z if t < flight.start else max(z, flight.at(flight.start)[1])


def persistent_plan(project, flight, anchors, *, side=1536):
    pan = shutter_poses(project, flight)
    base = plan_swept_depths(pan, anchors, side=side)
    floor = min(base.output_depths)
    fps = project["fps"]
    begin = max(0, int(getattr(flight, "intro_start", 0) * fps))
    end = round(flight.start * fps)
    approach = (
        flight.at(max(0, (i + offset) / fps))[:2]
        for i in range(begin, end + 1) for offset in (-0.3, 0, 0.3)
    )
    poses = (*pan, *((p, z) for p, z in approach if z > reveal_start(floor, floor)))
    plan = plan_swept_depths(poses, anchors, side=side)
    plan = replace(plan, output_depths=tuple(z for z in plan.output_depths if z >= floor))
    if plan.output_depths != base.output_depths or any(
        not plan.bounds.contains(viewport(p, z)) for p, z in poses
    ):
        raise ValueError("Persistent depth must cover the full opening and sliding view at every active shutter sample.")
    return plan, poses


@monitored_zoom
def build_native_sweep(project, flight, anchors, output, recipe):
    plan, _ = persistent_plan(project, flight, [(tile.zoom, tile.bounds) for tile in anchors], side=SIDE)
    # Preflight before expensive work. Partitioning only happens AFTER one
    # shared canvas is generated/stiched at a depth.
    writable_probe(output)
    parts = partition_swept_plan(plan, side=SIDE)
    guide = anchors[plan.anchor_index].image.crop(plan.parent_box)
    rows = []
    parent_id = registered_anchor_id(anchors[plan.anchor_index], anchors)
    for z in plan.stages:
        world = plan.bounds.xywh()
        node = region_id("native-pan", z, world)
        canvas = [2*guide.width, 2*guide.height]
        before = pixels(guide)
        stage_values = {
            "algorithm": NATIVE_PASS,
            "zoom": z,
            "parent_sha256": before,
            "model": recipe.identity,
            "prompt": project["prompt"],
            "world_xywh": plan.bounds.xywh(),
        }
        key = sha256(json.dumps(stage_values, sort_keys=True).encode()).hexdigest()[:20]
        folder = output / "windows" / f"{z}x-{key}"
        seed = 2028 + z.bit_length() - 1
        depth = Depth(
            "shared-pan",
            z.bit_length(),
            (0.5, 0.5),
            (0.175, 0.30, 0.425, 0.55, 0.60)[min(4, z.bit_length() - 2)],
            0.50,
            seed,
        )

        def generate(crop, box):
            name = f"window-{box[0]}-{box[1]}"
            path, receipt = folder / (name + ".png"), folder / (name + ".json")
            if path.is_file() and receipt.is_file():
                stored = json.loads(receipt.read_text(encoding="utf8"))
                if stored["sha256"] != digest(path):
                    raise ValueError(f"Shared pan checkpoint corrupt: {path}")
                return path
            with child_node(name, f"{z}× native parent window {box[:2]}", "window"):
                image, _ = recipe(crop, depth, project["prompt"])
                if image.size == (SIDE, SIDE):
                    emit_output(image)
            if image.size != (SIDE, SIDE):
                raise ValueError("Native sweep expects an exact-size model result.")
            atomic_write(path, lambda p: image.save(p, format="PNG", compress_level=2))
            save_json(receipt, {"sha256": digest(path), "parent_crop_sha256": pixels(crop)})
            print(f"{z}x shared-pan native parent crop at {box[:2]}", flush=True)
            return path

        def fragment(handle, box):
            if not interested():
                return
            x,y,r,b = box
            with Image.open(handle) as image:
                if image.size == (SIDE, SIDE):
                    emit(image, "tile", role="fragment", canvas=canvas,
                         rect=[2*x,2*y,SIDE,SIDE], core=[2*x,2*y,2*(r-x),2*(b-y)])

        with image_node(node, f"{z}× shared native pan", "pan", z, world, (parent_id,)):
            guide = native_crop_sweep(guide, generate, window=SIDE // 2, overlap=SIDE // 6,
                                      on_fragment=fragment)
            emit_output(guide)
        parent_id = node
        if z not in plan.output_depths:
            continue
        density = z * SIDE
        for i, part in enumerate(parts, 1):
            a, b, c, d = (
                round(v * density)
                for v in (
                    part.bounds.x0 - plan.bounds.x0,
                    part.bounds.y0 - plan.bounds.y0,
                    part.bounds.x1 - plan.bounds.x0,
                    part.bounds.y1 - plan.bounds.y0,
                )
            )
            image = guide.crop((a, b, c, d)).convert("RGB")
            path = output / f"shared-atlas-{z:02d}x-{i:02d}.png"
            atomic_write(path, lambda p: image.save(p, format="PNG", compress_level=2))
            with image_node(region_id("native-atlas", z, part.bounds.xywh()),
                            f"{z}× atlas partition {i}", "atlas", z, part.bounds.xywh(), (node,)):
                emit_output(image)
            rows.append(
                dict(
                    zoom=z,
                    file=path.name,
                    world_xywh=part.bounds.xywh(),
                    sha256=digest(path),
                    parent_sha256=before,
                )
            )
    manifest = output / "atlases.json"
    save_json(
        manifest,
        dict(
            prompt=project["prompt"],
            pixels_per_normal_tile=SIDE,
            detail_pass=NATIVE_PASS,
            detail_strength=0.50,
            atlas_plan=plan.report(),
            atlases=rows,
        ),
    )
    return manifest

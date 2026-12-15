"""Full-coverage prompted pan atlas generation using true native parent crops."""

import json
from hashlib import sha256


from generate_depths import SIDE, Depth, atomic_write, digest, pixels, save_json, writable_probe
from swept_extension import shutter_poses

from framerudiments.raster_native_sweep import native_crop_sweep
from framerudiments.raster_pan_atlas import viewport
from framerudiments.raster_swept_detail import partition_swept_plan, plan_swept_depths

NATIVE_PASS = "shared-native-parent-sweep-v1"


def build_native_sweep(project, flight, anchors, output, recipe):
    poses = shutter_poses(project, flight)
    plan = plan_swept_depths(poses, [(tile.zoom, tile.bounds) for tile in anchors], side=SIDE)
    if not plan.output_depths or any(not plan.bounds.contains(viewport(p, z)) for p, z in poses):
        raise ValueError("Native shared pan atlas must cover every camera and shutter sample.")
    # Preflight before expensive work. Partitioning only happens AFTER one
    # shared canvas is generated/stiched at a depth.
    writable_probe(output)
    parts = partition_swept_plan(plan, side=SIDE)
    guide = anchors[plan.anchor_index].image.crop(plan.parent_box)
    rows = []
    for z in plan.stages:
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
            image, _ = recipe(crop, depth, project["prompt"])
            if image.size != (SIDE, SIDE):
                raise ValueError("Native sweep expects an exact-size model result.")
            atomic_write(path, lambda p: image.save(p, format="PNG", compress_level=2))
            save_json(receipt, {"sha256": digest(path), "parent_crop_sha256": pixels(crop)})
            print(f"{z}x shared-pan native parent crop at {box[:2]}", flush=True)
            return path

        guide = native_crop_sweep(guide, generate, window=SIDE // 2, overlap=SIDE // 6)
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

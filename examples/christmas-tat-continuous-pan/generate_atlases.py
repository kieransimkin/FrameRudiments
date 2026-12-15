"""Build extra prompt-conditioned world coverage at each depth of the continuous pan."""

import argparse
from contextlib import ExitStack
import json
from math import log2
from pathlib import Path

import numpy as np
from PIL import Image

from framerudiments.raster_pan_atlas import AtlasCompositor, Rect, RegisteredTile, plan_atlases
from framerudiments.raster_moves_monitor import emit_output, image_node, monitored_zoom, region_id

from generate_depths import ModelRecipe, STRUCTURE, atomic_write, digest, pixels, save_json, writable_probe
from render_smooth import SmoothFlight
from render import registered_layers


ALGORITHM = "world-pan-coverage-v1"


def normal_tiles(project, manifest):
    result = []
    for layer in registered_layers(project, manifest):
        x, y, s = layer.bounds
        result.append(RegisteredTile(Rect(x, y, x + s, y + s), round(1 / s), layer.texture, core=True))
    return result


def atlas_rows(project, region_limit, flight=None):
    flight = flight if flight is not None else SmoothFlight(project)
    frames, fps = (project[k] for k in ("frame_count", "fps"))
    # The planner samples the exact same poses as the encoder's shutter.
    poses = tuple(
        flight.at(min((frames - 1) / fps, max(0.0, (i + o) / fps)))[:2]
        for i in range(min(frames, getattr(flight, "forward_last_frame", frames - 1) + 1))
        for o in (-0.3, 0, 0.3)
    )
    return plan_atlases(poses, region_limit=region_limit)


def shaped_atlas(model, parent, span, depth, seed, prompt):
    """Apply a joint prompt to the whole expanded window and retain native texture.

    An atlas guide is not a replacement for RasterMoves: the 2× SPAN atlas
    is the high-resolution base. Composite the registered prompt residual
    from the guide over the model-upscaled parent, rather than magnifying a
    low-resolution diffusion image to fill the atlas.
    """
    fitted = parent.copy()
    fitted.thumbnail((512, 512), Image.Resampling.LANCZOS)
    x = (512 - fitted.width) // 2
    y = (512 - fitted.height) // 2
    arr = np.asarray(fitted)
    pad = np.pad(arr, ((y, 512 - y - fitted.height), (x, 512 - x - fitted.width), (0, 0)), mode="edge")
    guidance = Image.fromarray(pad)
    strength = STRUCTURE[round(log2(depth))]
    edited = model.edit(guidance, seed, 5, max(0.2, strength), prompt=prompt)
    part = edited.crop((x, y, x + fitted.width, y + fitted.height))
    # Fade very low strength exactly as in the anchor generator.
    change = (np.asarray(part, np.float32) - arr.astype(np.float32)) * min(1.0, strength / 0.20) * 0.82
    shaped = np.asarray(span, np.float32).copy()
    for channel in range(3):
        delta = Image.fromarray(change[..., channel]).resize(span.size, Image.Resampling.BICUBIC)
        shaped[..., channel] += np.asarray(delta)
    return Image.fromarray(np.uint8(np.clip(np.rint(shaped), 0, 255))), float(np.sqrt(np.mean(change**2)))


@monitored_zoom
def generate(
    project,
    source_manifest,
    out,
    span_file,
    sd_dir,
    pixels_per_tile,
    region_limit,
    *,
    flight=None,
    recipe=None,
):
    anchors = normal_tiles(project, source_manifest)
    root = next(x.image for x in anchors if x.zoom == 1)
    source_info = json.loads(source_manifest.read_text(encoding="utf-8"))
    prompt = source_info.get("prompt", "snails")
    plan = atlas_rows(project, region_limit, flight)
    rows = []
    atlases = []
    writable_probe(out)
    with ExitStack() as stack:
        model = recipe if recipe is not None else ModelRecipe(stack, span_file, sd_dir, 6)
        for depth, boxes in plan.items():
            for k, bounds in enumerate(boxes, 1):
                # Extending a depth starts from its actual coarser Knot
                # atlas/anchors. Fall back to the full-cover model pass only
                # outside coarser coverage, e.g. halo beyond the swept path.
                src = AtlasCompositor([x for x in [*atlases, *anchors] if x.zoom < depth])
                dims = tuple(
                    max(16, round(w * depth * pixels_per_tile / 2)) for w in (bounds.width, bounds.height)
                )
                parent = Image.fromarray(
                    np.uint8(
                        np.clip(
                            np.rint(
                                src.draw(
                                    bounds, dims, depth, lambda: root.resize(dims, Image.Resampling.LANCZOS)
                                )
                            ),
                            0,
                            255,
                        )
                    )
                )
                name = f"pan-atlas-{depth:02d}x-{k:02d}.png"
                path = out / name
                receipt = path.with_suffix(".json")
                seed = 2027 + round(log2(depth)) + 1 + 1009 * (k - 1)
                settings = dict(
                    algorithm=ALGORITHM,
                    depth=depth,
                    world_xywh=list(bounds.xywh()),
                    parent_sha256=pixels(parent),
                    prompt=prompt,
                    seed=seed,
                    models=model.identity,
                )
                world = bounds.xywh()
                node = region_id("atlas", depth, world)
                # Composite parent may draw from multiple coarser regions.
                parents = tuple(region_id("atlas", t.zoom, t.bounds.xywh()) for t in atlases if t.zoom < depth)[-32:]
                if not parents:
                    parents = ("anchor:root",)
                cached = receipt.exists()
                if cached:
                    prev = json.loads(receipt.read_text(encoding="utf-8"))
                    if prev["settings"] != settings or digest(path) != prev["sha256"]:
                        raise ValueError(f"Atlas checkpoint changed: {path}")
                    with Image.open(path) as im:
                        texture = im.convert("RGB")
                else:
                    print(
                        f"Generating {depth}× atlas {k}/{len(boxes)} ({dims[0] * 2}×{dims[1] * 2})",
                        flush=True,
                    )
                    with image_node(node, f"{depth}× expanded atlas {k}", "atlas", depth, world, parents):
                        span = model.up.upscale_image(
                            parent,
                            scale=2,
                            tile=192,
                            overlap=20,
                            tile_pad=16,
                            force_tiling=True,
                            record_report=True,
                        ).convert("RGB")
                        texture, change = shaped_atlas(model, parent, span, depth, seed, prompt)
                    atomic_write(path, lambda p: texture.save(p, format="PNG", compress_level=2))
                    prev = dict(settings=settings, sha256=digest(path), prompt_residual_rms=change)
                    save_json(receipt, prev)
                    print(f"Ready {depth}× atlas {k}/{len(boxes)}; prompt RMS {change:.2f}", flush=True)
                with image_node(node, f"{depth}× expanded atlas {k}", "atlas", depth, world, parents):
                    emit_output(texture, cached=cached)
                atlases.append(RegisteredTile(bounds, depth, texture))
                rows.append(
                    dict(zoom=depth, file=name, world_xywh=list(bounds.xywh()), sha256=prev["sha256"])
                )
    save_json(
        out / "atlases.json", {"prompt": prompt, "pixels_per_normal_tile": pixels_per_tile, "atlases": rows}
    )


def load_atlases(manifest, *, require_matched_detail=False):
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if require_matched_detail and (
        data.get("detail_pass") not in {
            "anchor-detail-world-grid-v1",
            "anchor-detail-world-grid-strands-v1",
            "anchor-detail-world-grid-strands-guarded-v2",
            "anchor-detail-world-grid-crossing-v1",
            "shared-native-parent-sweep-v1",
            "persistent-native-depth-v2",
        }
        or data.get("pixels_per_normal_tile") != 1536
        or data.get("detail_strength") != (0.67 if data.get("detail_pass") == "anchor-detail-world-grid-crossing-v1" else 0.50)
    ):
        raise ValueError(
            "Structure-only atlases are a draft. Refine them first or opt in with --allow-structure-draft."
        )
    layers = []
    for row in data["atlases"]:
        filename = Path(row["file"])
        if filename.name != row["file"]:
            raise ValueError("Atlas manifest needs local basenames.")
        path = manifest.parent / filename
        if digest(path) != row["sha256"]:
            raise ValueError(f"Atlas checksum mismatch: {path}")
        x, y, w, h = row["world_xywh"]
        with Image.open(path) as im:
            if require_matched_detail:
                density = row["zoom"] * data["pixels_per_normal_tile"]
                if abs(im.width - w * density) > 1e-6 or abs(im.height - h * density) > 1e-6:
                    raise ValueError(f"Matched atlas was rescaled or misplaced: {path}")
            layers.append(RegisteredTile(Rect(x, y, x + w, y + h), row["zoom"], im.convert("RGB")))
    if data.get("detail_pass") in {"shared-native-parent-sweep-v1", "persistent-native-depth-v2"}:
        from framerudiments.raster_native_sweep import verify_stitched_atlases

        plan = data["atlas_plan"]
        x, y, w, h = plan["source_xywh"]
        verify_stitched_atlases(layers, Rect(x, y, x+w, y+h), plan["output_depths"],
                                data["pixels_per_normal_tile"])
    return layers


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--project", type=Path, default=Path(__file__).with_name("timeline.json"))
    cli.add_argument("--assets", type=Path)
    cli.add_argument("--span-file", type=Path)
    cli.add_argument("--sd-dir", type=Path)
    cli.add_argument("--output-dir", type=Path)
    cli.add_argument("--pixels-per-tile", type=int, default=1536, help="Legacy draft pixels per normal tile.")
    cli.add_argument("--legacy-regions", action="store_true", help="Use the earlier per-visit draft generator.")
    cli.add_argument("--region-limit", type=float, default=3.15)
    cli.add_argument("--plan-only", action="store_true")
    args = cli.parse_args()
    project = json.loads(args.project.read_text(encoding="utf-8"))
    if args.legacy_regions:
        if args.plan_only:
            print(json.dumps({z: [r.xywh() for r in v] for z, v in atlas_rows(project, args.region_limit).items()},
                             indent=2))
            return
        if args.pixels_per_tile < 128:
            cli.error("Legacy drafts require at least 128 pixels per normal tile.")
    else:
        from framerudiments.raster_swept_detail import plan_swept_depths
        from generate_depths import depth_plan
        from swept_extension import ZoomOutFlight, generate_swept, planned_anchors, shutter_poses, sweep_report

        if project.get("flight") == "zoom-out":
            flight = ZoomOutFlight(project)
            project = flight.project(project)
            depths = flight.depths()
        else:
            flight = SmoothFlight(project)
            depths = depth_plan(project)
        poses = shutter_poses(project, flight)
        if args.plan_only:
            print(json.dumps(sweep_report(plan_swept_depths(poses, planned_anchors(depths))),indent=2))
            return
        if args.pixels_per_tile != 1536:
            cli.error("Swept drafts are generated at native resolution. Use --legacy-regions to change draft size.")

    if not all((args.assets, args.span_file, args.sd_dir, args.output_dir)):
        cli.error("Atlas generation requires prepared anchors, local weights, and an output directory.")
    if args.legacy_regions:
        generate(project,args.assets,args.output_dir,args.span_file,args.sd_dir,args.pixels_per_tile,args.region_limit)
    else:
        anchors=normal_tiles(project,args.assets)
        prompt=json.loads(args.assets.read_text(encoding="utf-8"))["prompt"]
        generate_swept(anchors,poses,args.output_dir,args.span_file,args.sd_dir,prompt)


if __name__ == "__main__":
    main()

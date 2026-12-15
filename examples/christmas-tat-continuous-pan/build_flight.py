"""Build the whole Christmas Tat ping-pong flight from cover art and camera keys."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
from tempfile import mkdtemp
from types import SimpleNamespace
from urllib.request import urlopen

from generate_atlases import atlas_rows, generate, load_atlases, normal_tiles
from generate_depths import ModelRecipe, SD_REVISION, SPAN_SHA256, atomic_write, build_depths, depth_plan
from generate_depths import digest, load_rgb, writable_probe
from ping_pong import PingPongFlight
from refine_atlases import AlignedDetail, refine_all
from render import registered_layers
from render_smooth import render
from swept_extension import ZoomOutFlight, generate_swept, planned_anchors, shutter_poses, sweep_report
from framerudiments.raster_swept_detail import plan_swept_depths
from framerudiments.raster_moves_monitor import monitored_zoom

HERE = Path(__file__).resolve().parent
SPAN_NAME = "4xSPANkendata_fp32.onnx"
SPAN_URL = "https://raw.githubusercontent.com/terrainer/AI-Upscaling-Models/main/4xSPANkendata/" + SPAN_NAME
SD_URL = f"https://huggingface.co/stabilityai/sd-turbo/resolve/{SD_REVISION}/"


def fetch_verified(path, url, expected, offline):
    if path.is_file():
        if digest(path) != expected:
            raise ValueError(f"Model checksum mismatch: {path}. Supply a clean model cache.")
        return
    if offline:
        raise FileNotFoundError(f"Offline model cache is missing {path}.")
    print(f"Downloading verified model file: {path.name}", flush=True)

    def download(temp):
        with urlopen(url, timeout=90) as response, temp.open("wb") as file:
            shutil.copyfileobj(response, file)
        if digest(temp) != expected:
            raise ValueError(f"Downloaded model did not match the pinned checksum: {path.name}")

    atomic_write(path, download)


def model_files(directory, *, offline=False):
    span, sd = directory / SPAN_NAME, directory / "sd-turbo"
    manifest = json.loads((HERE / "model-hashes.json").read_text(encoding="utf-8"))
    if manifest["sd_turbo_revision"] != SD_REVISION:
        raise ValueError("The SD-Turbo download and hash manifest must pin the same revision.")
    fetch_verified(span, SPAN_URL, SPAN_SHA256, offline)
    for name, expected in manifest["files"].items():
        fetch_verified(sd / name, SD_URL + name, expected, offline)
    return span, sd


def camera(config):
    return ZoomOutFlight(config) if config.get("flight") == "zoom-out" else PingPongFlight(config)


@monitored_zoom
def build(
    source, config, output, work, models, threads, *, offline=False, strand_detail=False,
    fine_detail_only=False, legacy_regions=False, fresh_images=False, diffusion_device=None, shared_pan_joins=False,
    legacy_pan_atlas=False
):
    if threads < 1:
        raise ValueError("Use at least one CPU thread.")
    cover = load_rgb(source)
    if cover.width != cover.height:
        raise ValueError("Supply the square, uncropped cover image.")
    prompt = config["prompt"]
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("The timeline needs a nonempty prompt.")
    flight = camera(config)
    project = flight.project(config)
    if shared_pan_joins and (legacy_regions or isinstance(flight, ZoomOutFlight)):
        raise ValueError("Shared 32x joins require the swept ping-pong timeline.")
    if output.suffix.lower() != ".mp4" or output.resolve() == source.resolve():
        raise ValueError("Choose a separate MP4 output path.")
    depths = flight.depths() if isinstance(flight,ZoomOutFlight) else depth_plan(project)
    if legacy_regions and isinstance(flight,ZoomOutFlight):
        raise ValueError("The deep zoom-out timeline requires the swept depth generator")
    native = not (legacy_pan_atlas or legacy_regions or shared_pan_joins or strand_detail or fine_detail_only
                  or isinstance(flight, ZoomOutFlight))
    if native:
        from native_pan_sweep import persistent_plan
        persistent_plan(project, flight, planned_anchors(depths))
    elif not legacy_regions:
        plan_swept_depths(shutter_poses(project,flight),planned_anchors(depths))
    for folder in (work, output.resolve().parent):
        writable_probe(folder)
    if fresh_images:
        work = Path(mkdtemp(prefix="fresh-images-",dir=work))
        print(f"Fresh generated-image folder: {work}",flush=True)
    if not offline:
        writable_probe(models)
    span, sd = model_files(models, offline=offline)
    draft_dir = work / ("structure" if legacy_regions else "swept-structure-v1")
    final_dir = work / (
        "matched-strand-detail" if strand_detail else "matched-detail" if fine_detail_only else "matched-crossing"
    )
    if not legacy_regions:
        final_dir = final_dir.with_name("swept-"+final_dir.name)
    join_manifest = None
    engine = draft = None
    with ExitStack() as stack:
        recipe = ModelRecipe(stack, span, sd, threads, device=diffusion_device)
        assets = build_depths(cover, digest(source), depths, prompt, work / "anchors", recipe)
        anchors = normal_tiles(project, assets)
        if native:
            from native_pan_sweep import build_native_sweep

            atlas_manifest = build_native_sweep(project, flight, anchors, work / "shared-native-pan", recipe)
        else:
            if legacy_regions:
                generate(project, assets, draft_dir, span, sd, 1024, 3.15, flight=flight, recipe=recipe)
            else:
                generate_swept(anchors, shutter_poses(project, flight), draft_dir, span, sd, prompt, recipe=recipe)
            draft = load_atlases(draft_dir / "atlases.json")
            engine = AlignedDetail(
                recipe, anchors, draft, prompt, final_dir / "detail-cache",
                strand_detail=strand_detail, fine_detail_only=fine_detail_only,
            )
            engine.monitor_parent_prefix = "atlas" if legacy_regions else "swept"
            refine_all(engine, draft, final_dir)
            atlas_manifest = final_dir / "atlases.json"
            if shared_pan_joins:
                from shared_pan_joins import build_shared_joins

                join_manifest = build_shared_joins(
                    config, flight, anchors, atlas_manifest, work / "shared-pan-joins", recipe
                )
    # Release large model and atlas working sets before opening the renderer.
    if engine is not None:
        engine.residual.cache_clear()
    del engine, anchors, draft, recipe
    args = SimpleNamespace(
        underlay=None,
        atlas_manifest=atlas_manifest,
        allow_structure_draft=False,
        output=output,
        extensions_from=None if legacy_regions else flight.start,
        join_manifest=join_manifest,
    )
    render(args, project, flight, registered_layers(project, assets))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="Original square cover artwork")
    cli.add_argument("--timeline", type=Path, default=HERE / "ping-pong.json")
    cli.add_argument("--output", type=Path, default=Path("christmas-tat-ping-pong.mp4"))
    cli.add_argument("--work-dir", type=Path, help="Generated checkpoints; default: next to the output")
    cli.add_argument("--model-dir", type=Path, default=HERE.parents[1] / "models" / "christmas-tat")
    cli.add_argument("--threads", type=int, default=6)
    cli.add_argument("--device", choices=("auto", "cuda", "cpu"),
                     help="SD-Turbo device; defaults to auto (CUDA when usable).")
    cli.add_argument("--offline", action="store_true", help="Use already cached, hash-verified weights only")
    cli.add_argument(
        "--plan-only", action="store_true", help="Check the timeline and atlas plan without models"
    )
    cli.add_argument("--fresh-images", action="store_true", help="Use a new empty image folder; keep the model cache.")
    cli.add_argument("--legacy-regions", action="store_true", help="Use the older per-visit draft generator.")
    detail_mode = cli.add_mutually_exclusive_group()
    detail_mode.add_argument("--strand-detail", action="store_true", help="Use the earlier guarded strand pass.")
    detail_mode.add_argument("--fine-detail-only", action="store_true", help="Use only the legacy fine-detail pass.")
    cli.add_argument("--shared-pan-joins", action="store_true", help="Generate shared-parent tiles over the two 32x joins.")
    cli.add_argument("--legacy-pan-atlas", action="store_true", help="Restore the previous broad guide and crossing pass.")
    args = cli.parse_args()
    config = json.loads(args.timeline.read_text(encoding="utf-8"))
    if args.plan_only:
        flight = camera(config)
        project = flight.project(config)
        if args.legacy_regions and isinstance(flight,ZoomOutFlight):
            cli.error("The deep zoom-out timeline requires the swept depth generator")
        if args.legacy_regions:
            atlases = {z:[r.xywh() for r in regions] for z,regions in atlas_rows(project,3.15,flight).items()}
            plan = dict(atlases=atlases)
        else:
            depths = flight.depths() if isinstance(flight,ZoomOutFlight) else depth_plan(project)
            if not (args.legacy_pan_atlas or args.shared_pan_joins or args.strand_detail or args.fine_detail_only
                    or isinstance(flight, ZoomOutFlight)):
                from native_pan_sweep import persistent_plan
                plan, _ = persistent_plan(project, flight, planned_anchors(depths))
            else:
                plan = plan_swept_depths(shutter_poses(project, flight), planned_anchors(depths))
            plan = sweep_report(plan)
        print(json.dumps(dict(frames=project["frame_count"],fps=config["fps"],
                              sharp_frames=sorted(flight.sharp_frames),**plan),indent=2))
        return
    if args.source is None:
        cli.error("--source is required for rendering")
    work = args.work_dir or args.output.with_suffix(".work")
    build(
        args.source, config, args.output, work, args.model_dir, args.threads,
        offline=args.offline, strand_detail=args.strand_detail, fine_detail_only=args.fine_detail_only,
        legacy_regions=args.legacy_regions, fresh_images=args.fresh_images, diffusion_device=args.device,
        shared_pan_joins=args.shared_pan_joins, legacy_pan_atlas=args.legacy_pan_atlas,
    )


if __name__ == "__main__":
    main()

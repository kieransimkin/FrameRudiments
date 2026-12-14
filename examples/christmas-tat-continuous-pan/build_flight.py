"""Build the whole Christmas Tat ping-pong flight from cover art and camera keys."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from urllib.request import urlopen

from generate_atlases import atlas_rows, generate, load_atlases, normal_tiles
from generate_depths import ModelRecipe, SD_REVISION, SPAN_SHA256, atomic_write, build_depths, depth_plan
from generate_depths import digest, load_rgb, writable_probe
from ping_pong import PingPongFlight
from refine_atlases import AlignedDetail, refine_all
from render import registered_layers
from render_smooth import render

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


def build(source, config, output, work, models, threads, *, offline=False, strand_detail=False):
    if threads < 1:
        raise ValueError("Use at least one CPU thread.")
    cover = load_rgb(source)
    if cover.width != cover.height:
        raise ValueError("Supply the square, uncropped cover image.")
    prompt = config["prompt"]
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("The timeline needs a nonempty prompt.")
    flight = PingPongFlight(config)
    project = flight.project(config)
    if output.suffix.lower() != ".mp4" or output.resolve() == source.resolve():
        raise ValueError("Choose a separate MP4 output path.")
    for folder in (work, output.resolve().parent):
        writable_probe(folder)
    if not offline:
        writable_probe(models)
    span, sd = model_files(models, offline=offline)
    draft_dir = work / "structure"
    final_dir = work / ("matched-strand-detail" if strand_detail else "matched-detail")
    with ExitStack() as stack:
        recipe = ModelRecipe(stack, span, sd, threads)
        assets = build_depths(cover, digest(source), depth_plan(project), prompt, work / "anchors", recipe)
        generate(
            project,
            assets,
            draft_dir,
            span,
            sd,
            1024,
            3.15,
            flight=flight,
            recipe=recipe,
        )
        anchors = normal_tiles(project, assets)
        draft = load_atlases(draft_dir / "atlases.json")
        engine = AlignedDetail(
            recipe, anchors, draft, prompt, final_dir / "detail-cache", strand_detail=strand_detail
        )
        refine_all(engine, draft, final_dir)
    # Release large model and atlas working sets before opening the renderer.
    engine.residual.cache_clear()
    del engine, anchors, draft, recipe
    args = SimpleNamespace(
        underlay=None,
        atlas_manifest=final_dir / "atlases.json",
        allow_structure_draft=False,
        output=output,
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
    cli.add_argument("--offline", action="store_true", help="Use already cached, hash-verified weights only")
    cli.add_argument(
        "--plan-only", action="store_true", help="Check the timeline and atlas plan without models"
    )
    cli.add_argument("--strand-detail", action="store_true", help="Run an extra strand-scale model pass.")
    args = cli.parse_args()
    config = json.loads(args.timeline.read_text(encoding="utf-8"))
    if args.plan_only:
        flight = PingPongFlight(config)
        project = flight.project(config)
        plan = atlas_rows(project, 3.15, flight)
        print(
            json.dumps(
                {
                    "frames": project["frame_count"],
                    "fps": config["fps"],
                    "sharp_frames": sorted(flight.sharp_frames),
                    "atlases": {z: [r.xywh() for r in regions] for z, regions in plan.items()},
                },
                indent=2,
            )
        )
        return
    if args.source is None:
        cli.error("--source is required for rendering")
    work = args.work_dir or args.output.with_suffix(".work")
    build(
        args.source, config, args.output, work, args.model_dir, args.threads,
        offline=args.offline, strand_detail=args.strand_detail,
    )


if __name__ == "__main__":
    main()

import argparse
import json
import os
import sys
import subprocess

from . import __version__
from .demo import create_demo, create_rudiment_demo, create_spectrum_demo, create_rangoli_demo
from .io import write_json
from .project import Project
from .rudiment_renderers import default_renderers
from .render import preflight, render
from .work_cache import cache_status
from .asset_ipc import asset_job


@asset_job("cli")
def main(argv=None):
    parser = argparse.ArgumentParser(description="FrameRudiments: traceable Shorts and lyric visualisers")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("visualisers", help="Show pinned optional effect engines and presets")
    cache = commands.add_parser("cache-status", help="Inspect a FrameRudiments working-cache root")
    cache.add_argument(
        "--work-cache",
        default=os.environ.get("FRAMERUDIMENTS_WORK_CACHE"),
        required=os.environ.get("FRAMERUDIMENTS_WORK_CACHE") is None,
    )
    cache.add_argument("--expect-empty", action="store_true")
    setup = commands.add_parser(
        "effects-setup", help="Explicitly download/build a pinned optional effect runtime"
    )
    setup.add_argument("engine", choices=("butterchurn", "projectm"))
    setup.add_argument("directory")
    setup.add_argument("--cmake-arg", action="append", default=[])
    setup.add_argument("--parallel", type=int, default=4)
    libraries = commands.add_parser(
        "presets-install", help="Install separately pinned upstream executable preset libraries"
    )
    libraries.add_argument("directory")
    libraries.add_argument("--pack", action="append", default=[])
    libraries.add_argument("--cache", help="Optional folder of exact checksum-pinned archives")
    profiling = commands.add_parser(
        "presets-profile",
        help="Replay sample covers/lyrics, static cards and audio; capture and profile preset response",
    )
    profiling.add_argument("suite")
    profiling.add_argument("catalogue")
    profiling.add_argument("--output", required=True)
    profiling.add_argument("--intervals", nargs="+", type=float, default=[0, 1, 2, 4])
    profiling.add_argument("--image", action="append", default=[])
    profiling.add_argument("--audio-mode", action="append", choices=("programme", "silence"), default=[])
    profiling.add_argument("--id", action="append", default=[])
    profiling.add_argument("--limit", type=int)
    profiling.add_argument("--resume", action="store_true")
    profiling.add_argument("--retry-failed", action="store_true")
    profiling.add_argument(
        "--prism-python", help="Python with released PrismMoves and PixelCue installed; no model downloads"
    )
    profiling.add_argument("--model", action="append", choices=("clip", "dinov2", "blip", "ocr"), default=[])
    profiling.add_argument("--max-edge", type=int, default=256)
    commands.add_parser("renderers", help="List available built-in rudiment renderers")
    controls = commands.add_parser('effect-controls', help='Audit the full native effect/control catalogue without rendering')
    controls.add_argument('--section', choices=('renderers', 'graph', 'materials', 'visual', 'temporal',
                                                'particles', 'full_frame', 'composition'))
    controls.add_argument('--output', help='Write the JSON catalogue to this path')
    behaviours = commands.add_parser("sprite-behaviours", help="Export presets and generate hybrid sprite recipes")
    behaviours.add_argument("--generate", type=int, default=0, help="Add up to 256 seeded hybrid recipes")
    behaviours.add_argument("--seed", type=int, default=0)
    behaviours.add_argument("--output", help="Write JSON to this path instead of standard output")
    commands.add_parser("sprites", help="List installed sprite atlases and their checksums")
    isf = commands.add_parser("inspect-isf", help="Read declared ISF shader inputs without running GLSL")
    isf.add_argument("shader", help="Local ISF fragment file")
    isf.add_argument("--expect-sha256", help="Require a matching SHA-256 for the entire file")
    commands.add_parser("gl-transitions", help="List bundled GL Transitions shaders and project pins")
    video = commands.add_parser("inspect-video", help="Inspect exact decoded video presentation times")
    video.add_argument("source")
    video.add_argument("--sha256", required=True, help="Required source video SHA-256")
    video.add_argument("--ffprobe")
    video.add_argument("--frames", action="store_true", help="Print all decoded frame times")
    interp = commands.add_parser("interpolate-video", help="Prepare motion-interpolated footage at higher FPS")
    interp.add_argument("source")
    interp.add_argument("--sha256", required=True)
    interp.add_argument("--fps", required=True, help="Exact output rate, e.g. 60 or 60000/1001")
    interp.add_argument("--output", required=True, help="A new directory for the PNG sequence and manifest")
    interp.add_argument("--ffmpeg")
    interp.add_argument("--ffprobe")
    frame = commands.add_parser("extract-video-frame", help="Decode one pinned video frame to PNG")
    frame.add_argument("source")
    frame.add_argument("--sha256", required=True)
    frame.add_argument("--output", required=True, help="A new PNG file")
    moment = frame.add_mutually_exclusive_group(required=True)
    moment.add_argument("--index", type=int, help="Zero-based decoded presentation ordinal")
    moment.add_argument("--at", help="Exact rational seconds from first presentation")
    frame.add_argument("--policy", choices=("floor", "ceil", "nearest"), default="floor")
    frame.add_argument("--ffmpeg")
    frame.add_argument("--ffprobe")
    export = commands.add_parser("encode-video", help="Encode pinned RGB PNGs at exact rational FPS")
    export.add_argument("manifest", help="Ordered, SHA-pinned frames JSON")
    export.add_argument("--output", required=True, help="A new video-only MP4 file")
    export.add_argument("--ffmpeg")
    export.add_argument("--ffprobe")
    export.add_argument("--preset", default="fast")
    export.add_argument("--crf", type=int, default=20)
    demo = commands.add_parser("demo", help="Create a synthetic audio/image/recording project")
    demo.add_argument("directory")
    demo_views = demo.add_mutually_exclusive_group()
    demo_views.add_argument("--rangoli", action="store_true", help="Native Bezier petal rings and high-quality text")
    demo_views.add_argument(
        "--spectrum",
        action="store_true",
        help="Analyse a synthetic sweep with optional StemLab 1.6+ and render its spectrum",
    )
    demo_views.add_argument(
        "--rudiments", action="store_true", help="Show particles, bars, waveforms and XY paths"
    )
    demo.add_argument("--effect", action="append", choices=("butterchurn", "projectm"), default=[])
    demo.add_argument("--effect-preset", choices=("feedback", "kaleidoscope", "julia"), default="feedback")
    demo.add_argument("--font", required=True)
    demo.add_argument("--width", type=int, default=360)
    demo.add_argument("--height", type=int, default=640)
    plan = commands.add_parser("plan", help="Validate pinned inputs and export the frame ledger")
    plan.add_argument("project")
    plan.add_argument("--output", required=True)
    timing = commands.add_parser("timing", help="Resolve explicit musical or clock timing against a pinned project")
    timing.add_argument("project")
    timing.add_argument("--position", required=True, help='JSON time, e.g. {"beats":"3/2"}')
    timing.add_argument("--duration", help='JSON span, e.g. {"ticks":24} or {"pips":96}')
    timing.add_argument("--domain", choices=("source", "output"), default="output")
    artwork = commands.add_parser("inspect-artwork-cues", help="Find the native output frames for artwork cues")
    artwork.add_argument("project")
    artwork.add_argument("--cycle", type=int, default=1, help="One-based excerpt repeat; defaults to 1")
    artwork.add_argument("--layer", help="Exact artwork layer id; defaults to all timed artwork layers")
    artwork.add_argument("--output", help="New JSON report; defaults to standard output")
    artwork.add_argument("--video", help="Compare the planned cue frames against a local exported video")
    artwork.add_argument("--video-sha256", help="Require this SHA-256 for the video")
    artwork.add_argument("--ffprobe", help="Use this ffprobe binary to index the video")
    artwork.add_argument("--require-video-match", action="store_true",
                         help="Exit nonzero after reporting if any video timestamp or the frame count differs")
    artwork.add_argument("--cue-stills", metavar="DIRECTORY", help="Decode selected landed cues to PNGs in a new folder")
    artwork.add_argument("--cue", action="append", default=[], help="Exact cue name for --cue-stills; repeat as needed")
    artwork.add_argument("--ffmpeg", help="Use this ffmpeg binary to decode cue stills")
    temporal = commands.add_parser(
        "inspect-temporal", help="Inspect exact native frame dependencies without rendering pixels"
    )
    temporal.add_argument("project")
    temporal.add_argument("--frame", type=int, action="append", required=True,
                          help="Encoded frame to inspect; repeat up to 64 times")
    temporal.add_argument("--output", help="New JSON report; defaults to standard output")
    for name in ("preflight", "render"):
        item = commands.add_parser(name)
        item.add_argument("project")
        item.add_argument("--output", required=True, help="A new evidence/output directory; never overwrites")
        item.add_argument("--ffmpeg")
        item.add_argument("--ffprobe")
        item.add_argument(
            "--progress-seconds",
            type=float,
            default=10.0,
            help="Seconds between atomic progress heartbeats (default: 10)",
        )
        layer_mode = item.add_mutually_exclusive_group()
        layer_mode.add_argument('--layer-cache', metavar='DIRECTORY',
                                help='Persistent per-layer pixels, reusable across project edits')
        layer_mode.add_argument('--no-layer-cache', dest='layer_cache', action='store_const', const=False,
                                help='Disable per-layer pixel reuse for comparison')
        if name == "preflight":
            item.add_argument(
                "--max-frames",
                type=int,
                help="Compose only this many initial sequential frames; later frames remain unvalidated",
            )
        else:
            item.add_argument("--preset", default="fast")
            item.add_argument("--crf", type=int, default=20)
            chunk_mode = item.add_mutually_exclusive_group()
            chunk_mode.add_argument(
                "--chunked", dest="chunked", action="store_true", help="Force sequential chunks"
            )
            chunk_mode.add_argument(
                "--single-pass", dest="chunked", action="store_false", help="Disable automatic chunks"
            )
            item.set_defaults(chunked=None)
            item.add_argument(
                "--chunk-seconds", type=float, default=30.0, help="Approximate chunk duration"
            )
            item.add_argument("--resume", action="store_true", help="Resume a finalized chunk prefix")
            item.add_argument(
                "--min-free-gib", type=float, default=0.5,
                help="Free-space floor; pause below it and recheck every five minutes"
            )
            item.add_argument(
                "--work-cache",
                default=os.environ.get("FRAMERUDIMENTS_WORK_CACHE"),
                help="Fast working-cache root; may also use FRAMERUDIMENTS_WORK_CACHE",
            )
            item.add_argument(
                "--reserve-gib",
                type=float,
                help="Complete peak cache bytes to reserve at both cache and final locations",
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            factory = (
                create_rangoli_demo
                if args.rangoli
                else create_spectrum_demo
                if args.spectrum
                else create_rudiment_demo
                if args.rudiments
                else create_demo
            )
            path = factory(args.directory, args.font, width=args.width, height=args.height)
            if args.effect:
                from .demo import add_demo_effects

                add_demo_effects(path, args.effect, args.effect_preset)
            print(path)
        elif args.command == "visualisers":
            from .visualiser_setup import runtime_pins, format_result

            print(format_result(runtime_pins()))
        elif args.command == "cache-status":
            result = cache_status(args.work_cache)
            print(json.dumps(result, sort_keys=True))
            if args.expect_empty and not result["empty"]:
                return 2
        elif args.command == "effects-setup":
            from .visualiser_setup import setup_butterchurn, setup_projectm, format_result

            if not 1 <= args.parallel <= 64:
                raise ValueError("Build parallelism must be in [1,64]")
            result = (
                setup_butterchurn(args.directory)
                if args.engine == "butterchurn"
                else setup_projectm(args.directory, cmake_args=args.cmake_arg, parallel=args.parallel)
            )
            print(format_result(result))
        elif args.command == "presets-install":
            from .preset_library import PACKS, install_library

            result = install_library(args.directory, packs=args.pack or tuple(PACKS), cache=args.cache)
            print(json.dumps(dict(presets=len(result["presets"]), textures=len(result["textures"]))))
        elif args.command == "presets-profile":
            from .preset_profiling import CARDS, profile_presets

            result = profile_presets(
                args.suite,
                args.catalogue,
                args.output,
                intervals=args.intervals,
                images=args.image or ("cover-lyrics", *CARDS),
                audio_modes=args.audio_mode or ("programme", "silence"),
                ids=args.id,
                limit=args.limit,
                resume=args.resume,
                retry_failed=args.retry_failed,
                prism_python=args.prism_python,
                models=args.model,
                max_edge=args.max_edge,
            )
            print(
                json.dumps(dict(presets=len(result), captures=sum(x["state"] == "captured" for x in result)))
            )
            if any(
                x["state"] != "captured" or args.prism_python and x["analysis_state"] != "completed"
                for x in result
            ):
                return 2
        elif args.command == "renderers":
            print(json.dumps(default_renderers().names))
        elif args.command == 'effect-controls':
            from .effect_controls_catalogue import effect_controls_catalogue
            result = effect_controls_catalogue(args.section)
            if args.output:
                write_json(args.output, result)
            else:
                print(json.dumps(result, sort_keys=True, allow_nan=False))
        elif args.command == "sprite-behaviours":
            from .sprite_group_controls import behaviour_catalogue
            result = behaviour_catalogue(args.generate, args.seed)
            if args.output:
                write_json(args.output, result)
            else:
                print(json.dumps(result, indent=2, allow_nan=False))
        elif args.command == "sprites":
            from .sprite_renderers import _manifest

            print(json.dumps(_manifest()["themes"], sort_keys=True))
        elif args.command == "inspect-isf":
            from .isf_metadata import inspect_isf

            print(json.dumps(inspect_isf(args.shader, expected_sha256=args.expect_sha256),
                             indent=2, allow_nan=False))
        elif args.command == "gl-transitions":
            from .bundled_gl_transitions import shader_catalogue

            print(json.dumps(shader_catalogue(), indent=2))
        elif args.command == "inspect-video":
            from .video_adapters import VideoInput

            video = VideoInput.open(args.source, sha256=args.sha256, ffprobe=args.ffprobe)
            print(json.dumps(video.document(include_frames=args.frames), indent=2, allow_nan=False))
        elif args.command == "interpolate-video":
            from .video_interpolation import interpolate_video

            result = interpolate_video(args.source, args.output, sha256=args.sha256, fps=args.fps,
                                       ffmpeg=args.ffmpeg, ffprobe=args.ffprobe)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "extract-video-frame":
            from .video_adapters import extract_png

            result = extract_png(args.source, args.output, sha256=args.sha256,
                                 index=args.index, time=args.at, policy=args.policy,
                                 ffmpeg=args.ffmpeg, ffprobe=args.ffprobe)
            print(json.dumps(result, sort_keys=True, allow_nan=False))
        elif args.command == "encode-video":
            from .video_adapters import encode_manifest

            result = encode_manifest(args.manifest, args.output, ffmpeg=args.ffmpeg,
                                     ffprobe=args.ffprobe, preset=args.preset, crf=args.crf)
            print(json.dumps({"output": result["output"], "sha256": result["output_sha256"],
                              "verified": result["verified"]}, sort_keys=True, allow_nan=False))
        elif args.command == "inspect-temporal":
            from .temporal_inspection import inspect_temporal, write_inspection

            if args.output:
                output = __import__("pathlib").Path(args.output)
                if output.exists() or output.is_symlink():
                    raise ValueError("Temporal inspection output already exists")
                from .preview_stream_profile import temporary_preflight

                temporary_preflight(output.parent)
            result = inspect_temporal(args.project, args.frame)
            if args.output:
                write_inspection(args.output, result)
                print(args.output)
            else:
                print(json.dumps(result, indent=2, allow_nan=False))
        elif args.command == "inspect-artwork-cues":
            from pathlib import Path
            from .preview_stream_profile import temporary_preflight
            from .sonic_cue_inspection import inspect_artwork_cues, write_artwork_cues

            if args.require_video_match and not args.video:
                raise ValueError("--require-video-match requires --video")
            if args.output:
                output = Path(args.output)
                if output.exists() or output.is_symlink():
                    raise ValueError("Artwork cue report output already exists")
                if args.cue_stills and output.resolve().is_relative_to(Path(args.cue_stills).resolve()):
                    raise ValueError("--output must be outside the new --cue-stills folder")
                temporary_preflight(output.parent)
            result = inspect_artwork_cues(args.project, cycle=args.cycle, layer_id=args.layer, video=args.video,
                                          video_sha256=args.video_sha256, ffprobe=args.ffprobe,
                                          cue_stills=args.cue_stills, cue_names=args.cue, ffmpeg=args.ffmpeg)
            if args.output:
                write_artwork_cues(args.output, result)
                print(args.output)
            else:
                print(json.dumps(result, indent=2, allow_nan=False))
            if args.require_video_match and not result["exported_video"]["exact_frame_grid"]:
                raise ValueError("Exported video does not match the native frame grid; see the cue report")
        elif args.command == "timing":
            from .io import parse_json
            from .musical_timing import TICKS_PER_BEAT, PIPS_PER_BEAT
            from .timeline import half_up

            project = Project.load(args.project)
            value = project.timing.position(parse_json(args.position), domain=args.domain)
            report = {"domain": args.domain, "seconds": float(value),
                      "exact_seconds": str(value), "frame": half_up(value * project.fps),
                      "ticks_per_beat": TICKS_PER_BEAT, "pips_per_beat": PIPS_PER_BEAT}
            if args.duration is not None:
                duration = parse_json(args.duration)
                exact_span = project.timing.duration(duration, start=value, domain=args.domain)
                report.update(duration_seconds=float(exact_span), exact_duration_seconds=str(exact_span),
                              duration_frames=project.timing.frames(duration, start=value, domain=args.domain))
            print(json.dumps(report, indent=2, allow_nan=False))
        elif args.command == "plan":
            output = __import__("pathlib").Path(args.output)
            if output.exists():
                raise ValueError("Plan output already exists")
            project = Project.load(args.project)
            from .compositor import Compositor

            compositor = Compositor(project)
            try:
                summary = project.summary()
                summary['temporal_schedule'] = compositor.temporal_contract()
                feedback = compositor.feedback_contract()
                if feedback is not None:
                    summary['feedback'] = feedback
                project.verify_inputs()
                write_json(output, summary)
            finally:
                compositor.close()
            print(output)
        else:
            runner = preflight if args.command == "preflight" else render
            extra = (
                {
                    "preset": args.preset,
                    "crf": args.crf,
                    "chunked": args.chunked,
                    "chunk_seconds": args.chunk_seconds,
                    "resume": args.resume,
                    "min_free_bytes": round(args.min_free_gib * 1024**3),
                    "work_cache": args.work_cache,
                    "reserve_bytes": (
                        round(args.reserve_gib * 1024**3) if args.reserve_gib is not None else None
                    ),
                }
                if args.command == "render"
                else {"max_frames": args.max_frames}
            )
            if args.layer_cache is not None:
                extra['layer_cache'] = args.layer_cache
            result = runner(
                args.project,
                args.output,
                ffmpeg=args.ffmpeg,
                ffprobe=args.ffprobe,
                progress_interval_seconds=args.progress_seconds,
                **extra,
            )
            print(json.dumps({"state": result["state"], "frames": result["frames"], "output": args.output}))
        return 0
    except (ValueError, OSError, RuntimeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        print(f"FrameRudiments: {exc}", file=sys.stderr)
        return 2

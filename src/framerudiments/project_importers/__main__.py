"""Command line for editor-independent project import and parity evidence."""
import argparse
import json
from pathlib import Path
import sys
from subprocess import TimeoutExpired
import wave
from zipfile import BadZipFile

from ..io import read_json
from . import importer_for, publish, registry, report
from .parity import compare,compare_project_samples


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    catalog=commands.add_parser("audit-filmora-catalog",help="Inventory the installed Filmora resources and existing native comparisons")
    catalog.add_argument("--install-root",required=True,type=Path)
    catalog.add_argument("--profile-root",required=True,type=Path)
    catalog.add_argument("--output",required=True,type=Path)
    preview=commands.add_parser("filmora-catalog-graph",help="Build an ordinary native EffectGraph for a catalogue comparison")
    preview.add_argument("catalog",type=Path)
    preview.add_argument("--entry",required=True)
    preview.add_argument("--progress",type=float,default=.5)
    preview.add_argument("--profile-root",type=Path,help="Original local Filmora resource root for pinned comparisons")
    preview.add_argument("--install-root",type=Path,help="Original versioned Filmora installation for built-in assets")
    preview.add_argument("--sample-rate",type=int,default=48000)
    preview.add_argument("--audio-channels",type=int,choices=(1,2),default=2)
    preview.add_argument("--bpm",help="Explicit tempo for beat-timed audio modulation and automation")
    preview.add_argument("--visual-controls",type=Path,help="JSON object of explicit installed visual control values")
    preview.add_argument("--source-matte",action="store_true",help="Require an explicit existing source matte graph input")
    motion_duration=preview.add_mutually_exclusive_group()
    motion_duration.add_argument("--duration-beats",help="Exact motion duration in beats (preferred at known BPM)")
    motion_duration.add_argument("--duration-seconds",help="Exact motion duration in seconds")
    preview.add_argument("--start-beat",default="0",help="Absolute programme beat for a beat-clock motion")
    preview.add_argument("--canvas-width",type=int,default=1920)
    preview.add_argument("--canvas-height",type=int,default=1080)
    decoded = commands.add_parser("prepare-audio-source")
    decoded.add_argument("source",type=Path)
    decoded.add_argument("--output",required=True,type=Path)
    decoded.add_argument("--stream-index",required=True,type=int)
    decoded.add_argument("--ffmpeg",default="ffmpeg")
    decoded.add_argument("--ffprobe",default="ffprobe")
    decoded.add_argument("--max-bytes",type=int,default=256*1024**2)
    mix = commands.add_parser("mix-audio")
    mix.add_argument("manifest", type=Path)
    mix.add_argument("--output", required=True, type=Path)
    for name in ("inspect", "convert", "audit-media", "audit-reference", "audit-clip", "audit-audio", "audit-stack", "audit-still", "extract-subtitles"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--editor", choices=sorted(registry()))
        if name == "extract-subtitles":
            cmd.add_argument("--output",required=True,type=Path)
        if name == "audit-media":
            cmd.add_argument("--media-root", required=True, action="append", type=Path)
            cmd.add_argument("--relocate", nargs=2, action="append", default=[], metavar=("OLD", "NEW"))
            cmd.add_argument("--write-map", type=Path,
                             help="Export only unique authorized candidates to a new converter media-map JSON")
        if name == "audit-reference":
            cmd.add_argument("--reference", required=True, type=Path)
            cmd.add_argument("--ffprobe", default="ffprobe")
        if name in ("audit-clip", "audit-audio", "audit-still"):
            cmd.add_argument("--timeline-id", type=int, required=True)
            cmd.add_argument("--track-index", type=int, required=True)
            cmd.add_argument("--clip-index", type=int, required=True)
            cmd.add_argument("--media", type=Path, required=True)
            if name == "audit-clip":
                cmd.add_argument("--ffprobe")
                cmd.add_argument("--decode-samples", action="store_true")
        if name == "audit-stack":
            cmd.add_argument("--timeline-id", type=int, required=True)
            cmd.add_argument("--frame", type=int, required=True)
        if name == "convert":
            from .filmora_chroma import PROFILES as CHROMA_PROFILES
            from .filmora_color import PROFILES as COLOR_PROFILES
            from .filmora_rgbcurve import PROFILE as RGB_PROFILE
            from .filmora_huecurve import PROFILE as HUE_PROFILE
            from .filmora_sharpen import PROFILE as SHARP_PROFILE
            from .filmora_wheels import PROFILE as WHEEL_PROFILE
            from .filmora_hdr import PROFILE as HDR_PROFILE
            from .filmora_effects import PROFILES as EFFECTS_PROFILES
            from .filmora_compound import PROFILE as COMPOUND_PROFILE, BACKGROUND_PROFILE
            from .filmora_adjustment import PROFILE as ADJUSTMENT_PROFILE
            from .filmora_retime import PROFILES as RETIME_PROFILES
            from .filmora_audio_retime import PROFILE as AUDIO_RETIME_PROFILE, GRID_PROFILE
            cmd.add_argument("--nested-profile",choices=(COMPOUND_PROFILE,))
            cmd.add_argument("--nested-track-order",choices=("file-forward","file-reverse"))
            cmd.add_argument("--audio-retime-profile",choices=(AUDIO_RETIME_PROFILE,),help="Explicit PCM varispeed, not pitch-preserving")
            cmd.add_argument("--audio-grid-profile",choices=(GRID_PROFILE,),help="Explicit nearest sample boundary placement")
            from .filmora_audio_effects import PROFILES as AUDIO_EFFECTS_PROFILES
            cmd.add_argument("--audio-effects-profile",choices=AUDIO_EFFECTS_PROFILES,
                             help="Explicit root audio volume, fade and edge transition comparison candidates")
            from .filmora_audio_layout import PROFILE as AUDIO_LAYOUT_PROFILE, RATE_PROFILE
            cmd.add_argument("--audio-layout-profile",choices=(AUDIO_LAYOUT_PROFILE,),
                             help="Explicit observed mono duplication and float32 quantization candidate")
            cmd.add_argument("--audio-rate-profile",choices=(RATE_PROFILE,),
                             help="Explicit native band-limited source-rate conversion")
            cmd.add_argument("--audio-stream-map",type=Path,
                             help="Explicit original source UUID/Filmora streamId to prepared decode receipt bindings")
            cmd.add_argument("--retime-profile",choices=RETIME_PROFILES,help="Explicit affine visual offset candidate and direction")
            from .filmora_interpolation import PROFILES as INTERPOLATION_PROFILES
            cmd.add_argument("--frame-interpolation-profile",choices=INTERPOLATION_PROFILES,
                             help="Explicit unverified Filmora token-3 source interpolation comparison")
            from .filmora_cutout import PROFILE as CUTOUT_PROFILE
            cmd.add_argument("--cutout-profile",choices=(CUTOUT_PROFILE,),help="Explicit static matte and neon glow comparison")
            from .filmora_transitions import PROFILES as TRANSITION_PROFILES
            cmd.add_argument("--transition-profile",choices=TRANSITION_PROFILES,help="Explicit unverified standard edge or centered dissolve comparison")
            cmd.add_argument("--adjustment-profile",choices=(ADJUSTMENT_PROFILE,),help="Explicit type-8 backdrop optical candidate")
            cmd.add_argument("--subtitle-style-map",type=Path,help="Explicit hash-bound native lyric styles with pinned fonts")
            cmd.add_argument("--compound-background-profile",choices=(BACKGROUND_PROFILE,),
                             help="Explicit unverified native type-2 background trial")
            cmd.add_argument("--frame-grid-reference",type=Path,
                             help="Existing editor render used only for explicit metadata-backed output frame count")
            cmd.add_argument("--reference-ffprobe",default="ffprobe")
            cmd.add_argument("--installed-asset-root",
                             help="Local Filmora Download/Filmora directory; defaults to detected Windows location for eligible profiles")
            cmd.add_argument("--effects-profile", choices=EFFECTS_PROFILES,
                             help="Explicit ordered post-placement static optical effect candidate")
            cmd.add_argument("--hdr-profile", choices=(HDR_PROFILE,),
                             help="Explicit SDR log-luminance zone grading candidate")
            cmd.add_argument("--wheel-profile", choices=(WHEEL_PROFILE,),
                             help="Explicit native three-zone RGB-stop/HSL wheel candidate")
            cmd.add_argument("--sharpen-profile", choices=(SHARP_PROFILE,),
                             help="Explicit signed source sharpen and inactive colour-chain candidate")
            cmd.add_argument("--hue-curve-profile", choices=(HUE_PROFILE,),
                             help="Explicit Filmora cross-property HSL Bezier candidate")
            cmd.add_argument("--tone-curve-profile", choices=(RGB_PROFILE,),
                             help="Explicit Filmora RGBY cubic Bezier candidate")
            cmd.add_argument("--color-profile", choices=COLOR_PROFILES,
                             help="Explicit Filmora global SDR correction candidate")
            from .filmora_transform import PROFILE
            cmd.add_argument("--chroma-profile", choices=CHROMA_PROFILES,
                             help="Explicit Filmora RGB24 native distance and edge candidate")
            cmd.add_argument("--transform-profile", choices=(PROFILE,),
                             help="Explicit Filmora normalized canvas, clip-time Hermite affine candidate")
            cmd.add_argument("--audio-tail-silence", action="store_true",
                             help="Explicit candidate for a verified PCM source tail of at most 100 ms")
            cmd.add_argument("--omit-muted-audio", action="store_true",
                             help="Omit explicitly muted neutral audio clips without opening their media")
            cmd.add_argument("--numeric-zero-normal", action="store_true",
                             help="Explicit Filmora PIP numeric zero to native normal candidate")
            cmd.add_argument("--still-fit", choices=("exact", "contain-transparent", "contain-black", "cover", "stretch"),
                             help="Explicit Filmora still fit candidate")
            cmd.add_argument("--visual-track-order", nargs="+",
                             help="Filmora explicit bottom-to-top track indices, or file-forward/file-reverse")
            cmd.add_argument("--media-map", required=True, type=Path)
            cmd.add_argument("--output", required=True, type=Path)
    cmd = commands.add_parser("compare")
    for name in ("reference-frames", "candidate-frames", "reference-audio", "candidate-audio",
                 "reference-fps", "candidate-fps"):
        cmd.add_argument("--" + name, required=True)
    sampled=commands.add_parser("compare-project-samples",help="Render selected native frames and compare exact original reference PTS")
    sampled.add_argument("project",type=Path)
    sampled.add_argument("--reference",required=True,type=Path)
    sampled.add_argument("--frame",type=int,action="append",required=True)
    sampled.add_argument("--ffmpeg",default="ffmpeg")
    sampled.add_argument("--ffprobe",default="ffprobe")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            result = {name: list(adapter.extensions) for name, adapter in registry().items()}
        elif args.command == "audit-filmora-catalog":
            from .filmora_catalog import scan_installed_catalog, annotate_native_comparisons
            inventory=annotate_native_comparisons(scan_installed_catalog(args.install_root,args.profile_root))
            with args.output.open("x",encoding="utf-8") as stream:
                json.dump(inventory,stream,ensure_ascii=False,indent=2,allow_nan=False)
                stream.write("\n")
            result={k:v for k,v in inventory.items() if k!="entries"}
            result["entries"]=len(inventory["entries"])
            result["output"]=str(args.output)
        elif args.command == "filmora-catalog-graph":
            from .filmora_catalog import catalog_preview_graph
            result=catalog_preview_graph(read_json(args.catalog),args.entry,args.progress,
                                         profile_root=args.profile_root,install_root=args.install_root,
                                         sample_rate=args.sample_rate,source_matte=args.source_matte,
                                         duration_beats=args.duration_beats,duration_seconds=args.duration_seconds,
                                         start_beat=args.start_beat,canvas=(args.canvas_width,args.canvas_height),
                                         audio_channels=args.audio_channels,bpm=args.bpm,
                                         visual_controls=read_json(args.visual_controls) if args.visual_controls else None)
        elif args.command == "prepare-audio-source":
            from ..audio_decode import prepare_decoded_audio
            receipt,path=prepare_decoded_audio(args.source,args.output,stream_index=args.stream_index,
                ffmpeg=args.ffmpeg,ffprobe=args.ffprobe,max_bytes=args.max_bytes)
            result={**receipt,"receipt_path":str(path)}
        elif args.command == "mix-audio":
            from ..audio_mix import render_mix
            receipt, path = render_mix(read_json(args.manifest), args.output, base=args.manifest.resolve().parent)
            result = {**receipt, "receipt_path": str(path)}
        elif args.command == "compare-project-samples":
            result=compare_project_samples(args.project,args.reference,args.frame,ffmpeg=args.ffmpeg,ffprobe=args.ffprobe)
        elif args.command == "compare":
            result = compare(args.reference_frames, args.candidate_frames, args.reference_audio,
                             args.candidate_audio, reference_fps=args.reference_fps,
                             candidate_fps=args.candidate_fps)
        else:
            adapter = importer_for(args.source, args.editor)
            if args.command == "inspect":
                result = report(adapter.inspect(args.source))
            elif args.command == "extract-subtitles":
                if adapter.name!="filmora":
                    raise ValueError("This editor has no subtitle extraction adapter")
                extraction=adapter.extract_subtitles(args.source)
                with args.output.open("x",encoding="utf-8") as stream:
                    json.dump(extraction,stream,ensure_ascii=False,indent=2,allow_nan=False)
                    stream.write("\n")
                result={"editor":adapter.name,"source_sha256":extraction["source_sha256"],
                        "subtitle_track_count":extraction["subtitle_track_count"],"cue_count":extraction["cue_count"],
                        "output":str(args.output),"output_parity":"unverified"}
            elif args.command == "audit-stack":
                if adapter.name != "filmora":
                    raise ValueError("This adapter does not support stack audit")
                result = adapter.audit_stack(args.source, args.timeline_id, args.frame)
            elif args.command == "audit-still":
                if adapter.name != "filmora":
                    raise ValueError("This adapter does not support still audit")
                result = adapter.audit_still(args.source, args.timeline_id, args.track_index, args.clip_index, args.media)
            elif args.command == "audit-audio":
                if adapter.name != "filmora":
                    raise ValueError("This adapter does not support audio clip audit")
                result = adapter.audit_audio(args.source, args.timeline_id, args.track_index, args.clip_index, args.media)
            elif args.command == "audit-clip":
                if adapter.name != "filmora":
                    raise ValueError("This adapter does not support clip audit")
                result = adapter.audit_clip(args.source, args.timeline_id, args.track_index, args.clip_index,
                                            args.media, ffprobe=args.ffprobe, decode=args.decode_samples)
            elif args.command == "audit-reference":
                from .reference import audit_reference, reference_metadata
                plan = adapter.inspect(args.source)
                result = audit_reference(plan.inventory, reference_metadata(args.reference, args.ffprobe))
                result.update({"editor": adapter.name, "source_sha256": plan.source_sha256})
            elif args.command == "audit-media":
                if adapter.name != "filmora":
                    raise ValueError("This adapter does not support media audit")
                from .filmora_metadata import media_candidates
                plan = adapter.inspect(args.source)
                candidates = media_candidates(plan.inventory, args.media_root, args.relocate)
                mapping = {uid: row["candidate"] for uid, row in candidates.items()
                           if row["status"] == "candidate"}
                result = {"editor": adapter.name, "source_sha256": plan.source_sha256,
                          "status": "proposals-only", "media": candidates,
                          "resolved_count":len(mapping), "referenced_count":len(candidates),
                          "ambiguous_count":sum(row["status"]=="ambiguous" for row in candidates.values()),
                          "unresolved_count":sum(row["status"]=="unresolved" for row in candidates.values())}
                if args.write_map is not None:
                    if not mapping:
                        raise ValueError("No uniquely resolved media candidates to export")
                    # Explicit user request: never include ambiguous/missing paths.
                    # Native compile will still validate and pin each used source.
                    with args.write_map.open("x",encoding="utf-8") as stream:
                        json.dump(mapping,stream,ensure_ascii=False,indent=2,allow_nan=False)
                        stream.write("\n")
                    result["media_map"]={"path":str(args.write_map.resolve()),"count":len(mapping),
                                         "complete":len(mapping)==len(candidates),
                                         "status":"candidate-paths-not-identity-proof"}
            else:
                mapping = read_json(args.media_map)
                if not isinstance(mapping, dict) or any(not isinstance(v, str) for v in mapping.values()):
                    raise ValueError("Media map must map source UUID strings to local paths")
                media = {k: args.media_map.resolve().parent / v for k, v in mapping.items()}
                options = {}
                if (args.visual_track_order is not None or args.still_fit is not None or args.numeric_zero_normal
                        or args.audio_tail_silence or args.omit_muted_audio or args.transform_profile is not None
                        or args.chroma_profile is not None or args.color_profile is not None
                        or args.tone_curve_profile is not None or args.hue_curve_profile is not None or args.sharpen_profile is not None or args.wheel_profile is not None or args.hdr_profile is not None or args.effects_profile is not None or args.frame_grid_reference is not None or args.nested_profile is not None or args.nested_track_order is not None or args.compound_background_profile is not None or args.subtitle_style_map is not None or args.adjustment_profile is not None or args.retime_profile is not None or args.audio_retime_profile is not None or args.audio_grid_profile is not None or args.audio_effects_profile is not None or args.audio_layout_profile is not None or args.audio_stream_map is not None or args.audio_rate_profile is not None or args.frame_interpolation_profile is not None or args.transition_profile is not None or args.cutout_profile is not None or args.installed_asset_root is not None):
                    if adapter.name != "filmora":
                        raise ValueError("This adapter does not support explicit Filmora fit or track order")
                    if args.nested_profile is not None:
                        options["nested_profile"]=args.nested_profile
                    if args.nested_track_order is not None:
                        options["nested_track_order"]=args.nested_track_order
                    if args.compound_background_profile is not None:
                        options["compound_background_profile"]=args.compound_background_profile
                    if args.audio_retime_profile is not None:
                        options["audio_retime_profile"]=args.audio_retime_profile
                    if args.audio_grid_profile is not None:
                        options["audio_grid_profile"]=args.audio_grid_profile
                    if args.audio_effects_profile is not None:
                        options["audio_effects_profile"]=args.audio_effects_profile
                    if args.audio_layout_profile is not None:
                        options["audio_layout_profile"]=args.audio_layout_profile
                    if args.audio_stream_map is not None:
                        options["audio_stream_map"]=args.audio_stream_map
                    if args.audio_rate_profile is not None:
                        options["audio_rate_profile"]=args.audio_rate_profile
                    if args.cutout_profile is not None:
                        options["cutout_profile"]=args.cutout_profile
                    if args.transition_profile is not None:
                        options["transition_profile"]=args.transition_profile
                    if args.frame_interpolation_profile is not None:
                        options["frame_interpolation_profile"]=args.frame_interpolation_profile
                    if args.retime_profile is not None:
                        options["retime_profile"]=args.retime_profile
                    if args.adjustment_profile is not None:
                        options["adjustment_profile"]=args.adjustment_profile
                    if args.subtitle_style_map is not None:
                        from .filmora_subtitles import validate_subtitle_style_map
                        style_map=read_json(args.subtitle_style_map)
                        bound=validate_subtitle_style_map(style_map,args.subtitle_style_map.resolve().parent)
                        options["subtitle_style_map"]=[{"template_sha256":k[0],"animation_sha256":k[1],
                            "layout_sha256":k[2],"style":style} for k,style in bound.items()]
                    if args.frame_grid_reference is not None:
                        options["frame_grid_reference"]=args.frame_grid_reference
                        options["reference_ffprobe"]=args.reference_ffprobe
                    if args.visual_track_order is not None:
                        order = args.visual_track_order
                        options["visual_track_order"] = (order[0] if len(order) == 1 and
                                                         order[0] in ("file-forward", "file-reverse")
                                                         else [int(i) for i in order])
                    if args.still_fit is not None:
                        options["still_fit"] = args.still_fit
                    if args.numeric_zero_normal:
                        options["numeric_zero_normal"] = True
                    if args.effects_profile is not None:
                        options["effects_profile"] = args.effects_profile
                    if args.hdr_profile is not None:
                        options["hdr_profile"] = args.hdr_profile
                    if args.wheel_profile is not None:
                        options["wheel_profile"] = args.wheel_profile
                    if args.sharpen_profile is not None:
                        options["sharpen_profile"] = args.sharpen_profile
                    if args.hue_curve_profile is not None:
                        options["hue_curve_profile"] = args.hue_curve_profile
                    if args.tone_curve_profile is not None:
                        options["tone_curve_profile"] = args.tone_curve_profile
                    if args.color_profile is not None:
                        options["color_profile"] = args.color_profile
                    if args.chroma_profile is not None:
                        options["chroma_profile"] = args.chroma_profile
                    if args.transform_profile is not None:
                        options["transform_profile"] = args.transform_profile
                    if args.audio_tail_silence:
                        options["audio_tail_silence"] = True
                    if args.omit_muted_audio:
                        options["omit_muted_audio"] = True
                if adapter.name == "filmora" and (args.installed_asset_root is not None
                        or args.effects_profile is not None or args.transition_profile is not None):
                    options["installed_asset_root"] = args.installed_asset_root or "auto"
                plan = adapter.compile(args.source, media, **options)
                result = report(plan) if plan.blockers else publish(plan, args.output)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if (args.command == "convert" and result["blockers"]
                     or args.command == "compare" and result["status"] != "exact-decoded-match"
                     or args.command == "compare-project-samples" and result["status"] != "sampled-exact") else 0
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, ZeroDivisionError,
            BadZipFile, wave.Error, EOFError, TimeoutExpired) as exc:
        print(f"FrameRudiments project import: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

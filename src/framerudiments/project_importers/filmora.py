"""Evidence-bounded, read-only Filmora WFP adapter.

Observed format: Filmora 15.6.4 / 15.7.11; see docs/project-importers.md.
Never extract ZIP entries or follow project-authored filesystem paths.
"""
from fractions import Fraction
from pathlib import Path
from subprocess import TimeoutExpired
import wave
from zipfile import ZipFile

from ..io import parse_json
from ..image_clip import still_header
from .filmora_project import (AUDIO_METADATA_FIELDS, audio_defaults_candidate, observed_project_profiles,
                              root_candidate, timeline_candidate, track_candidate)
from .filmora_basic import (OBSERVED_VISUAL_METADATA_FIELDS, default_basic_candidate,
                            observed_visual_profile, visual_metadata_candidate)
from ..video_clip import fit_scales, ClipClock
from ..audio_mix import SCHEMA as AUDIO_MIX_SCHEMA, sample_grid_candidate, validate_mix
from . import ImportPlan, digest, pin
from .filmora_metadata import (geometry_evidence, inventory_details, native_pip_candidate,
                               resolve_visual_track_order, safe_timeline_member, speed_kind,
                               stack_evidence, unit_clip_clock, visual_overlap_counts)

TICKS = 10_000_000
MAX_METADATA = 16 * 1024 * 1024
MAX_ARCHIVE = 512 * 1024 * 1024
MAX_CLIPS = 4096
INFO = "ProjectFolder/project_info.json"


def _object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _array(value, label, limit=MAX_CLIPS):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"Invalid or oversized {label}")
    return value


def _int(value, label):
    if type(value) is not int or not 0 <= value <= TICKS * 43200:
        raise ValueError(f"Invalid {label}")
    return value


def _member(archive, name):
    matches = [entry for entry in archive.infolist() if entry.filename == name]
    if len(matches) != 1 or matches[0].file_size > MAX_METADATA or matches[0].flag_bits & 1:
        raise ValueError("Missing, duplicate, encrypted or oversized WFP metadata")
    with archive.open(matches[0]) as handle:
        data = handle.read(MAX_METADATA + 1)
    if len(data) > MAX_METADATA:
        raise ValueError("WFP metadata exceeds limit")
    return _object(parse_json(data.decode("utf-8-sig")), name)


def _read(source):
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.stat().st_size > MAX_ARCHIVE:
        raise ValueError("Expected a local WFP archive below 512 MiB")
    before = digest(source)
    with ZipFile(source) as archive:
        if len(archive.infolist()) > 20000:
            raise ValueError("Too many WFP archive members")
        info = _member(archive, INFO)
        media_id = info.get("timeline_mediaId")
        document = _member(archive, safe_timeline_member(media_id))
    if digest(source) != before:
        raise ValueError("Source project changed during import")
    timelines = _array(document.get("timelineInfos"), "timelineInfos", 256)
    duration = _int(info.get("project_timeline_duration"), "duration")
    resolution = _array(info.get("project_timeline_resolution"), "resolution", 2)
    rate = _array(info.get("project_timeline_framerate"), "frame rate", 2)
    if len(resolution) != 2 or len(rate) != 2 or any(type(x) is not int or x <= 0 for x in resolution + rate):
        raise ValueError("Invalid Filmora project dimensions or frame rate")
    tracks = []
    count = 0
    for t in timelines:
        t = _object(t, "timeline")
        for track in _array(t.get("trackInfos"), "trackInfos", 128):
            track = _object(track, "track")
            clips = _array(track.get("clipList"), "clipList")
            count += len(clips)
            if count > MAX_CLIPS:
                raise ValueError("Too many Filmora clips")
            summary = []
            for clip in clips:
                clip = _object(clip, "clip")
                summary.append({key: clip.get(key) for key in
                                ("thisUId", "type", "sourceUuid", "streamId",
                                 "tlBegin", "tlEnd", "inPoint", "outPoint", "timelineId")})
                summary[-1]["effect_chains"] = len(_array(clip.get("effectChainList", []), "effectChainList"))
                summary[-1]["fields"] = sorted(clip)
            tracks.append({"timeline_id": t.get("timelineId"), "type": track.get("trackType"),
                           "clips": summary, "fields": sorted(track)})
    inventory = {"version": info.get("project_editor_modify_version"),
                 "resolution": resolution, "fps": rate, "duration_ticks": duration,
                 "ticks_per_second": TICKS, "timeline_count": len(timelines), "tracks": tracks}
    inventory.update(inventory_details(info, document, timelines, tracks, TICKS, MAX_CLIPS))
    inventory["observed_project_profiles"] = observed_project_profiles(document, timelines, inventory)
    from .filmora_nested import nested_timeline_graph
    inventory["nested_timeline_graph"] = nested_timeline_graph(document,timelines)
    from .filmora_subtitles import subtitle_inventory
    inventory["subtitle_inventory"]=subtitle_inventory(timelines)
    return before, inventory, document, timelines


# Only fields understood by the initial neutral-clip candidate profile.
# Additional fields, even when they look innocuous, need a documented mapping.
CLIP_FIELDS = {"thisUId", "type", "sourceUuid", "filename", "streamId",
               "tlBegin", "tlEnd", "inPoint", "outPoint", "effectChainList"}


STILL_FITS = ("exact", "contain-transparent", "contain-black", "cover", "stretch")


def still_resource(resource, stream_id, size):
    """Observed Filmora still-media metadata with no temporal source frames."""
    rows = [v for v in resource.get("vidStreamInfo", []) if v.get("vidStreamId") == stream_id]
    if len(rows) != 1:
        return False
    row = rows[0]
    return (resource.get("streamType") == 5 and resource.get("mediaLength") == 0
            and resource.get("audioStreamCount") == 0 and resource.get("videoStreamCount") == 1
            and (row.get("width"), row.get("height")) == tuple(size)
            and row.get("totalFrames") == 0 and row.get("streamLength") == 0 and row.get("rotation") == 0)


def still_fit_candidate(size, canvas, requested):
    if requested is not None and requested not in STILL_FITS:
        raise ValueError("Unknown explicit still fit profile")
    if requested is None:
        if tuple(size) == tuple(canvas):
            requested = "exact"
        elif size[0] * canvas[1] == size[1] * canvas[0]:
            requested = "contain-transparent"
        else:
            raise ValueError("Different still aspect ratio requires an explicit fit/letterbox candidate")
    mode = "contain" if requested.startswith("contain-") else requested
    fit_scales(size, canvas, mode)
    result = {"geometry": {"fit": mode, "expected_source_size": list(size)}}
    if requested == "contain-black":
        result["canvas_fill"] = "#000000"
    return result


def source_grade_fields(basic):
    """One typed source-grade mapping for media and isolated compound clips."""
    layer={}
    for record,field in (("chroma","chroma_key"),("color","color_correction"),("tone_curves","tone_curves"),
                         ("hue_curves","hue_curves"),("sharpen","source_sharpen"),
                         ("color_wheels","color_wheels"),("zone_grade","zone_grade")):
        native=basic.get(record,{}).get("native")
        if native is not None:
            layer[field]=native
    if basic.get("color",{}).get("animation") is not None:
        layer["color_animation"]=basic["color"]["animation"]
    if basic.get("source_effect_order"):
        layer["source_effect_order"]=basic["source_effect_order"]
    return layer


def visual_media_candidate(clip,ref,basic,canvas,resource,*,still_fit=None,numeric_zero_normal=False,retime=None,interpolation=None,transition=None,metadata=None):
    """Shared typed candidate for a normal source-backed visual clip."""
    width,height=canvas
    clock={"ticks_per_second":TICKS,"timeline_start":clip["tlBegin"],"timeline_end":clip["tlEnd"],
           "source_in":clip["inPoint"],"source_out":clip["outPoint"]}
    declared=[v for v in resource.get("vidStreamInfo",[]) if v.get("vidStreamId")==clip.get("streamId")]
    if Path(ref["path"]).suffix.lower() in {".mp4",".mov",".mkv",".webm"}:
        layer={"type":"video-clip","asset":ref,**clock,"stream":0}
        if len(declared)==1:
            sw,sh=declared[0].get("width"),declared[0].get("height")
            if all(type(v) is int and v>0 for v in (sw,sh)):
                if sw*height!=sh*width:
                    raise ValueError("Different source aspect ratio requires qualified editor fit mapping")
                layer["geometry"]={"fit":"contain","expected_source_size":[sw,sh]}
    else:
        size,_=still_header(ref["path"])
        if clip["inPoint"]!=0 and not still_resource(resource,clip["streamId"],size):
            raise ValueError("Nonzero still trim requires declared constant-still resource evidence")
        if declared and (len(declared)!=1 or (declared[0].get("width"),declared[0].get("height"))!=size):
            raise ValueError("Still source differs from declared resource geometry")
        layer={"type":"image-clip","asset":ref,**clock,**still_fit_candidate(size,canvas,still_fit)}
    if interpolation is not None and interpolation["native"] is not None:
        if layer["type"]!="video-clip":
            raise ValueError("Frame interpolation is only supported on a video source")
        layer["frame_interpolation"]=interpolation["native"]
    if transition is not None and transition["native"] is not None:
        layer["opacity_envelope"]=transition["native"]
    if "pipBuf" in clip or "pipBufSize" in clip:
        pip=native_pip_candidate(clip,numeric_zero_normal=numeric_zero_normal)
        layer["blend_mode"]=pip["blend_mode"]
        layer.setdefault("geometry",{})["opacity"]=pip["opacity"]
    if basic.get("transform"):
        layer.setdefault("geometry",{}).update(basic["transform"]["geometry"])
    layer.update(source_grade_fields(basic))
    cutout=(metadata or {}).get("active_cutout")
    if cutout:
        if layer["type"]!="image-clip" or list(size)!=[cutout["mask"]["width"],cutout["mask"]["height"]]:
            raise ValueError("Active static cutout requires matching still source dimensions")
        layer["source_matte"]=cutout["native_matte"]
        layer["source_style"]=cutout["native_style"]
        layer["source_effect_order"]=["source_matte",*layer.get("source_effect_order",[]),"source_style"]
    effects=[e["native"] for e in basic.get("clip_effects",[]) if e["native"] is not None]
    if effects:
        layer["clip_optics"]=effects
    if retime is not None:
        from .filmora_retime import validate_static_retimed_effects
        validate_static_retimed_effects(layer)
        layer["retime"]=retime["native"]
    return layer


class FilmoraImporter:
    name = "filmora"

    def extract_subtitles(self,source):
        from .filmora_subtitles import subtitle_inventory
        sha,_,_,timelines=_read(source)
        return {"schema":"framerudiments.imported-subtitle-cues.v1","editor":self.name,"source_sha256":sha,
                **subtitle_inventory(timelines,include_content=True)}
    extensions = (".wfp",)

    def inspect(self, source):
        sha, inventory, _, _ = _read(source)
        return ImportPlan(self.name, sha, inventory, None, ("Inspection only; compile to assess coverage",))

    def audit_clip(self, source, timeline_id, track_index, clip_index, media_path, *, ffprobe=None, decode=False):
        """Verify a nominated forward-unit video clip's actual source PTS, not effects."""
        from hashlib import sha256 as hash_bytes
        from ..encoding import binaries, probe
        from ..video_adapters import VideoInput
        from ..video_clip import display_end, source_frame

        sha, inv, _, timelines = _read(source)
        matches = [t for t in timelines if t.get("timelineId") == timeline_id]
        if len(matches) != 1 or track_index < 0 or clip_index < 0:
            raise ValueError("Choose an unambiguous timeline and nonnegative track/clip indices")
        t = matches[0]
        if track_index >= len(t["trackInfos"]) or clip_index >= len(t["trackInfos"][track_index]["clipList"]):
            raise ValueError("Filmora track or clip index out of range")
        track = t["trackInfos"][track_index]
        clip = track["clipList"][clip_index]
        if track.get("trackType") != 1 or clip.get("type") != 1 or clip.get("streamId") != 0:
            raise ValueError("This audit supports an explicit visual media clip with stream zero only")
        if Path(media_path).suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm"}:
            raise ValueError("Select the actual local video source, not a still image")
        if clip.get("sourceUuid") not in inv["resources"]:
            raise ValueError("Clip source UUID is missing from Filmora resource metadata")
        clock = unit_clip_clock(clip, TICKS)
        fps = Fraction(*next(row["fps"] for row in inv["timelines"] if row["id"] == timeline_id))
        ref = pin(media_path)
        ffmpeg, ffprobe = binaries(ffprobe=ffprobe)
        video = VideoInput.open(ref["path"], sha256=ref["sha256"], ffprobe=ffprobe)
        if video.stream_index != clip["streamId"]:
            raise ValueError("Filmora stream ID does not match actual selected video stream")
        resource = inv["resources"][clip["sourceUuid"]]
        declared = [v for v in resource["vidStreamInfo"] if v.get("vidStreamId") == clip["streamId"]]
        if len(declared) != 1:
            raise ValueError("Missing or ambiguous declared Filmora video stream")
        stream = declared[0]
        declared_rate = stream.get("frameRate")
        if (stream.get("width"), stream.get("height")) != (video.width, video.height):
            raise ValueError("Selected media does not match declared Filmora coded geometry")
        if isinstance(declared_rate, dict) and Fraction(declared_rate["num"], declared_rate["den"]) != video.nominal_rate:
            raise ValueError("Selected media does not match declared Filmora nominal rate")
        if type(stream.get("totalFrames")) is int and stream["totalFrames"] > 0 and stream["totalFrames"] != video.frame_count:
            raise ValueError("Selected media does not match declared Filmora frame count")
        streams = probe(video.path, ffprobe, timeout=30)["streams"]
        end, exclusive = display_end(video, streams)
        selected_stream = next(row for row in streams if row["index"] == video.stream_index)
        geometry = geometry_evidence(clip, (video.width, video.height), inv["resolution"], selected_stream)
        if exclusive and clock.source_end > end:
            raise ValueError("Source trim exceeds verified display extent")
        first, stop = clock.frame_interval(fps)
        if stop <= first:
            raise ValueError("Clip covers no project frame sample instants")
        samples = []
        for number in sorted({first, (first + stop - 1) // 2, stop - 1}):
            requested = clock.source_time(number, fps)
            index = source_frame(video, requested, end, end_exclusive=exclusive)
            sample = {"output_frame": number, "source_time": str(requested), "source_frame": index,
                      "source_pts": video.pts[index], "presentation_time": str(video.timestamps[index])}
            if decode:
                with video.read(index, ffmpeg=ffmpeg) as frame:
                    sample["decoded_rgb_sha256"] = hash_bytes(frame.tobytes()).hexdigest()
            samples.append(sample)
        if digest(source) != sha or digest(video.path) != ref["sha256"]:
            raise ValueError("Source project or selected media changed during clip audit")
        return {"status": "source-timing-candidate", "output_parity": "unverified", "project_sha256": sha,
                "source_uuid": clip["sourceUuid"], "media_identity": "explicit-current-file-sha256-not-historical-proof",
                "declared_stream_metadata_matches": True, "timeline_id": timeline_id, "track_index": track_index,
                "clip_index": clip_index, "video": video.document(), "fps": str(fps),
                "clock_ticks": [clock.timeline_start, clock.timeline_end, clock.source_in, clock.source_out],
                "output_frame_interval": [first, stop], "samples": samples, "geometry": geometry,
                "observed_visual_profile": observed_visual_profile(clip, timeline_id),
                "effects_unmapped": bool(clip.get("effectChainList")),
                "transition_unmapped": bool(clip.get("preTransition") or clip.get("postTransition"))}

    def audit_audio(self, source, timeline_id, track_index, clip_index, media_path):
        """Compare a nominated PCM source with Filmora's exact requested sample extent."""
        from hashlib import sha256 as hash_bytes

        sha, inv, _, timelines = _read(source)
        matches = [t for t in timelines if t.get("timelineId") == timeline_id]
        if len(matches) != 1 or track_index < 0 or clip_index < 0:
            raise ValueError("Choose an unambiguous timeline and nonnegative audio track/clip indices")
        t = matches[0]
        if track_index >= len(t["trackInfos"]) or clip_index >= len(t["trackInfos"][track_index]["clipList"]):
            raise ValueError("Filmora audio track or clip index out of range")
        track = t["trackInfos"][track_index]
        clip = track["clipList"][clip_index]
        if track.get("trackType") != 2 or clip.get("type") != 2:
            raise ValueError("Select a plain Filmora audio clip rather than a compound clip")
        ref = pin(media_path)
        if Path(ref["path"]).suffix.lower() != ".wav":
            raise ValueError("Select the actual local PCM WAV source for this audit")
        resource = inv["resources"].get(clip.get("sourceUuid"), {})
        declared = [s for s in resource.get("audStreamInfo", []) if s.get("audStreamId") == clip.get("streamId")]
        if len(declared) != 1:
            raise ValueError("Missing or ambiguous Filmora declared audio stream")
        stream = declared[0]
        from ..wav_float_audit import FloatWav
        from contextlib import ExitStack

        with ExitStack() as stack:
            try:
                wav = stack.enter_context(wave.open(ref["path"], "rb"))
                rate, channels, width, frames = wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()
                if wav.getcomptype() != "NONE" or width not in (2, 3, 4):
                    raise ValueError("Audio audit requires uncompressed PCM16/24/32")
                sample_format = f"pcm_s{width * 8}le"

                def block(start, count):
                    wav.setpos(start)
                    return wav.readframes(count)
            except wave.Error:
                float_wav = FloatWav.open(ref["path"])
                rate, channels, width, frames = float_wav.rate, float_wav.channels, float_wav.width, float_wav.frames
                sample_format = f"pcm_f{width * 8}le"
                block = float_wav.read_block
            if (stream.get("sampleRate"), stream.get("channels")) != (rate, channels):
                raise ValueError("Declared Filmora audio rate/channel metadata does not match selected WAV")
            if stream.get("bitDepth") is not None and stream["bitDepth"] != width * 8:
                raise ValueError("Filmora declared bit depth differs from selected WAV")
            source_in = Fraction(clip["inPoint"] * rate, TICKS)
            source_out = Fraction(clip["outPoint"] * rate, TICKS)
            project_rate = t.get("sampleRate", inv.get("sample_rate"))
            if type(project_rate) is not int or project_rate <= 0:
                raise ValueError("Missing project audio sample rate")
            tl_begin = Fraction(clip["tlBegin"] * project_rate, TICKS)
            tl_end = Fraction(clip["tlEnd"] * project_rate, TICKS)
            deficit = max(Fraction(0), source_out - frames)
            # Hash small available raw PCM blocks only (including untouched float
            # PCM bytes); do not infer any mixing or quantization policy.
            lo = min(max(0, int(source_in)), frames)
            hi = min(max(lo, int(source_out)), frames)
            blocks = []
            if hi > lo:
                n = min(256, hi - lo)
                for start in sorted({lo, (lo + hi - n) // 2, hi - n}):
                    raw = block(start, n)
                    if len(raw) != n * channels * width:
                        raise ValueError("Actual PCM block did not match header extent")
                    blocks.append({"source_start_sample": start, "sample_count": n,
                                   "pcm_sha256": hash_bytes(raw).hexdigest()})
        if digest(source) != sha or digest(ref["path"]) != ref["sha256"]:
            raise ValueError("Source project or audio changed during audit")
        try:
            unit_clip_clock(clip, TICKS)
            offset_agrees = True
        except (ValueError, KeyError, TypeError, OverflowError):
            offset_agrees = False
        try:
            default_profile = {"candidate": audio_defaults_candidate(clip, timeline_id), "status": "candidate"}
        except ValueError as exc:
            default_profile = {"candidate": None, "status": str(exc)}
        return {"status": "source-audio-audit", "output_parity": "unverified", "project_sha256": sha,
                "audio_default_profile": default_profile,
                "source_uuid": clip.get("sourceUuid"), "source_sha256": ref["sha256"],
                "media_identity": "explicit-current-file-sha256-not-historical-proof",
                "timeline_id": timeline_id, "track_index": track_index, "clip_index": clip_index,
                "track_mute": track.get("mute"), "declared_stream_metadata_matches": True,
                "project_sample_rate": project_rate, "source_sample_rate": rate, "source_channels": channels,
                "source_sample_width": width, "source_sample_format": sample_format, "actual_source_samples": frames,
                "timeline_begin_sample_ratio": str(tl_begin), "timeline_end_sample_ratio": str(tl_end),
                "source_in_sample_ratio": str(source_in), "source_out_sample_ratio": str(source_out),
                "samples_beyond_source_extent": str(deficit), "speed_kind": speed_kind(clip),
                "unit_speed_offsets_agree": offset_agrees, "effects_unmapped": bool(clip.get("effectChainList")),
                "sample_grid_candidates": {
                    "timeline_begin": sample_grid_candidate(clip["tlBegin"], TICKS, project_rate),
                    "timeline_end": sample_grid_candidate(clip["tlEnd"], TICKS, project_rate),
                    "source_in": sample_grid_candidate(clip["inPoint"], TICKS, rate),
                    "source_out": sample_grid_candidate(clip["outPoint"], TICKS, rate),
                },
                "source_policy_candidates": {
                    "source_tail_silence": bool(deficit),
                    "mono_duplicate_if_stereo": channels == 1,
                    "float_quantization": "pcm32_nearest_away" if sample_format == "pcm_f32le" else None,
                    "status": "requires-reference-evidence-not-auto-applied",
                },
                "source_pcm_blocks": blocks}

    def audit_still(self, source, timeline_id, track_index, clip_index, media_path):
        sha, inv, _, timelines = _read(source)
        matches = [t for t in timelines if t.get("timelineId") == timeline_id]
        rows = [t for t in inv["timelines"] if t["id"] == timeline_id]
        if len(matches) != 1 or len(rows) != 1 or track_index < 0 or clip_index < 0:
            raise ValueError("Choose an unambiguous still clip")
        tracks = matches[0]["trackInfos"]
        if track_index >= len(tracks) or clip_index >= len(tracks[track_index]["clipList"]):
            raise ValueError("Filmora still clip index out of range")
        track = tracks[track_index]
        clip = track["clipList"][clip_index]
        if track.get("trackType") != 1 or clip.get("type") != 1 or clip.get("streamId") != 0:
            raise ValueError("Select an explicit still media clip with stream zero")
        if clip.get("picSequence", False) is not False:
            raise ValueError("Image sequence is not a constant still")
        ref = pin(media_path)
        size, mode = still_header(ref["path"])
        if not still_resource(inv["resources"].get(clip.get("sourceUuid"), {}), clip["streamId"], size):
            raise ValueError("Selected PNG does not match declared constant-still resource")
        clock = unit_clip_clock(clip, TICKS)
        fps = Fraction(*rows[0]["fps"])
        if digest(source) != sha or digest(ref["path"]) != ref["sha256"]:
            raise ValueError("Source project or still changed during audit")
        return {"status": "constant-still-source-candidate", "output_parity": "unverified",
                "project_sha256": sha, "source_uuid": clip["sourceUuid"], "source_sha256": ref["sha256"],
                "timeline_id": timeline_id, "track_index": track_index, "clip_index": clip_index,
                "source_size": list(size), "source_mode": mode, "virtual_still_clock": True,
                "clock_ticks": [clock.timeline_start, clock.timeline_end, clock.source_in, clock.source_out],
                "output_frame_interval": list(clock.frame_interval(fps)), "fps": str(fps),
                "geometry": geometry_evidence(clip, size, inv["resolution"], {}),
                "observed_visual_profile": observed_visual_profile(clip, timeline_id),
                "effects_unmapped": bool(clip.get("effectChainList")),
                "transition_unmapped": bool(clip.get("preTransition") or clip.get("postTransition"))}

    def audit_stack(self, source, timeline_id, frame):
        sha, inv, _, timelines = _read(source)
        matches = [t for t in timelines if t.get("timelineId") == timeline_id]
        rows = [t for t in inv["timelines"] if t["id"] == timeline_id]
        if len(matches) != 1 or len(rows) != 1:
            raise ValueError("Choose an unambiguous timeline for stack audit")
        result = stack_evidence(matches[0], Fraction(*rows[0]["fps"]), frame, TICKS)
        return {**result, "timeline_id": timeline_id, "project_sha256": sha, "output_parity": "unverified"}

    def compile(self, source, media, *, visual_track_order=None, still_fit=None, numeric_zero_normal=False,
                audio_tail_silence=False, omit_muted_audio=False, transform_profile=None, chroma_profile=None, color_profile=None, tone_curve_profile=None, hue_curve_profile=None, sharpen_profile=None, wheel_profile=None, hdr_profile=None, effects_profile=None, frame_grid_reference=None, reference_ffprobe=None, nested_profile=None, nested_track_order=None, compound_background_profile=None, subtitle_style_map=None, adjustment_profile=None, retime_profile=None, audio_retime_profile=None, audio_grid_profile=None, audio_effects_profile=None, audio_layout_profile=None, audio_stream_map=None, audio_rate_profile=None, frame_interpolation_profile=None,transition_profile=None,cutout_profile=None,installed_asset_root=None):
        sha, inv, document, timelines = _read(source)
        blockers = []

        def blocked(message):
            blockers.append(message)
            blockers.extend(gap for gap in inv["conversion_gaps"] if gap not in blockers)
            return ImportPlan(self.name, sha, inv, None, tuple(blockers))

        if still_fit is not None and still_fit not in STILL_FITS:
            return blocked("Unknown explicit still fit profile")
        if type(numeric_zero_normal) is not bool:
            return blocked("Numeric zero blend candidate must be explicitly boolean")
        if type(audio_tail_silence) is not bool or type(omit_muted_audio) is not bool:
            return blocked("Audio candidate policies must be explicitly boolean")
        from .filmora_transform import PROFILE
        if transform_profile not in (None, PROFILE):
            return blocked("Unknown Filmora transform candidate profile")
        from .filmora_chroma import PROFILES as CHROMA_PROFILES
        if chroma_profile not in (None, *CHROMA_PROFILES):
            return blocked("Unknown Filmora chroma candidate profile")
        from .filmora_color import PROFILES as COLOR_PROFILES
        if color_profile not in (None, *COLOR_PROFILES):
            return blocked("Unknown Filmora color candidate profile")
        from .filmora_rgbcurve import PROFILE as RGB_PROFILE
        if tone_curve_profile not in (None,RGB_PROFILE):
            return blocked("Unknown Filmora RGB curve candidate profile")
        from .filmora_huecurve import PROFILE as HUE_PROFILE
        if hue_curve_profile not in (None,HUE_PROFILE):
            return blocked("Unknown Filmora hue curve candidate profile")
        from .filmora_sharpen import PROFILE as SHARP_PROFILE
        if sharpen_profile not in (None, SHARP_PROFILE):
            return blocked("Unknown Filmora sharpen candidate profile")
        from .filmora_wheels import PROFILE as WHEEL_PROFILE
        if wheel_profile not in (None, WHEEL_PROFILE):
            return blocked("Unknown Filmora color wheel candidate profile")
        from .filmora_hdr import PROFILE as HDR_PROFILE
        if hdr_profile not in (None, HDR_PROFILE):
            return blocked("Unknown Filmora HDR zone candidate profile")
        from .filmora_effects import PROFILES as EFFECTS_PROFILES
        if effects_profile not in (None, *EFFECTS_PROFILES):
            return blocked("Unknown Filmora visual effect candidate profile")
        from .filmora_interpolation import PROFILES as INTERPOLATION_PROFILES, FIELDS as INTERPOLATION_FIELDS, interpolation_candidate
        if frame_interpolation_profile not in (None,*INTERPOLATION_PROFILES):
            return blocked("Unknown FrameRudiments frame-interpolation comparison profile")
        inv["frame_interpolation_profile_candidate"]=frame_interpolation_profile
        from .filmora_transitions import PROFILES as TRANSITION_PROFILES, FIELDS as TRANSITION_FIELDS, transition_candidate, group_centered_dissolves
        if transition_profile not in (None,*TRANSITION_PROFILES):
            return blocked("Unknown Filmora transition comparison profile")
        inv["transition_profile_candidate"]=transition_profile
        if installed_asset_root is not None:
            from .filmora_local_assets import bind_installed_assets
            try:
                media, resolved = bind_installed_assets(timelines, media, root=installed_asset_root,
                    effects_profile=effects_profile, transition_profile=transition_profile)
            except (ValueError, TypeError, OSError) as exc:
                return blocked(f"Installed asset resolution blocked: {exc}")
            inv["installed_asset_resolution"]=resolved
        inv["effects_profile_candidate"] = effects_profile
        inv["hdr_profile_candidate"] = hdr_profile
        inv["wheel_profile_candidate"] = wheel_profile
        inv["sharpen_profile_candidate"] = sharpen_profile
        inv["hue_curve_profile_candidate"] = hue_curve_profile
        inv["tone_curve_profile_candidate"] = tone_curve_profile
        inv["color_profile_candidate"] = color_profile
        inv["chroma_profile_candidate"] = chroma_profile
        inv["transform_profile_candidate"] = transform_profile
        inv["audio_tail_silence_candidate"] = audio_tail_silence
        inv["omit_muted_audio_candidate"] = omit_muted_audio
        inv["numeric_zero_normal_candidate"] = numeric_zero_normal
        inv["still_fit_candidate"] = still_fit
        grid=None
        if frame_grid_reference is not None:
            from .reference import reference_metadata, frame_grid_candidate
            try:
                reference=Path(frame_grid_reference).resolve(strict=True)
                before=reference.stat()
                metadata=reference_metadata(reference,reference_ffprobe or "ffprobe")
                after=reference.stat()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                    raise ValueError("Reference changed during metadata inspection")
                grid=frame_grid_candidate(inv,metadata)
            except (ValueError,OSError,TypeError,KeyError,TimeoutExpired) as exc:
                return blocked(f"Reference frame grid blocked: {exc}")
            inv["frame_grid_candidate"]=grid
        from .filmora_compound import PROFILE as COMPOUND_PROFILE, BACKGROUND_PROFILE, CompoundCompiler
        if nested_profile not in (None,COMPOUND_PROFILE) or nested_track_order not in (None,"file-forward","file-reverse"):
            return blocked("Unknown compound profile or nested track order")
        if compound_background_profile not in (None,BACKGROUND_PROFILE) or (compound_background_profile is not None and nested_profile is None):
            return blocked("Compound background profile requires explicit supported nested profile")
        inv["compound_background_profile_candidate"]=compound_background_profile
        if nested_profile is None and (len(timelines)!=1 or nested_track_order is not None):
            return blocked("Nested or multiple timelines need a qualified mapping")
        compound=None
        root_timeline=timelines[0]
        if nested_profile is not None:
            graph=inv["nested_timeline_graph"]
            if graph["errors"]:
                return blocked("Compound dependency graph blocked: "+", ".join(graph["errors"]))
            root_timeline=next(t for t in timelines if t["timelineId"]==graph["root"])
            inv["nested_profile_candidate"]=nested_profile
        try:
            root_profile = root_candidate(document, [t.get("timelineId") for t in timelines])
            timeline_profile = timeline_candidate(root_timeline, inv, is_current=True)
        except ValueError as exc:
            return blocked(f"Project/timeline profile blocked: {exc}")
        inv["project_profile_candidate"] = {"root": root_profile, "timeline": timeline_profile}
        if timeline_profile.get("sample_rate") is not None:
            inv["sample_rate"] = timeline_profile["sample_rate"]
        fps = Fraction(*inv["fps"])
        width, height = inv["resolution"]
        duration = Fraction(inv["duration_ticks"], TICKS)
        if fps.denominator != 1 or not 1 <= fps <= 120:
            return blocked("Native project requires integer FPS; rational-rate support is pending")
        if not all(16 <= x <= 7680 and x % 2 == 0 for x in (width, height)):
            return blocked("Unsupported native canvas dimensions")
        if duration<=0 or (grid is None and (duration*fps).denominator!=1):
            return blocked("Duration is not an exact native frame count; explicit reference frame grid required")
        from .filmora_retime import PROFILES as RETIME_PROFILES, visual_clock_candidate
        if retime_profile not in (None,*RETIME_PROFILES):
            return blocked("Unknown explicit visual retime profile")
        inv["retime_profile_candidate"]=retime_profile
        from .filmora_audio_retime import PROFILE as AUDIO_RETIME_PROFILE, GRID_PROFILE, audio_clock_candidate, grid_position, mix_retime, mix_rate_conversion
        if audio_retime_profile not in (None,AUDIO_RETIME_PROFILE) or audio_grid_profile not in (None,GRID_PROFILE):
            return blocked("Unknown explicit audio retime or sample grid profile")
        inv["audio_retime_profile_candidate"]=audio_retime_profile
        inv["audio_grid_profile_candidate"]=audio_grid_profile
        from .filmora_audio_effects import PROFILES as AUDIO_EFFECTS_PROFILES, native_effect_graph
        if audio_effects_profile not in (None,*AUDIO_EFFECTS_PROFILES):
            return blocked("Unknown explicit audio effects profile")
        inv["audio_effects_profile_candidate"]=audio_effects_profile
        from .filmora_audio_layout import PROFILE as AUDIO_LAYOUT_PROFILE, RATE_PROFILE, source_layout
        from ..audio_mix import _source_header
        if audio_layout_profile not in (None,AUDIO_LAYOUT_PROFILE):
            return blocked("Unknown explicit audio layout profile")
        inv["audio_layout_profile_candidate"]=audio_layout_profile
        if audio_rate_profile not in (None,RATE_PROFILE) or (audio_rate_profile is not None and audio_layout_profile is None):
            return blocked("Explicit audio rate conversion requires native PCM layout profile")
        inv["audio_rate_profile_candidate"]=audio_rate_profile
        from .filmora_audio_streams import stream_bindings,resolve_stream
        bindings={}
        if audio_stream_map is not None:
            if audio_layout_profile is None:
                return blocked("Embedded audio requires explicit native PCM layout profile")
            try:
                bindings=stream_bindings(audio_stream_map)
            except (ValueError,KeyError,TypeError,OSError) as exc:
                return blocked(f"Audio stream map blocked: {exc}")
        stream_receipts=[]
        resolved_streams={}
        from .filmora_adjustment import PROFILE as ADJUSTMENT_PROFILE
        if adjustment_profile not in (None,ADJUSTMENT_PROFILE) or (adjustment_profile is not None and effects_profile is None):
            return blocked("Adjustment candidate requires explicit supported optical effect profile")
        inv["adjustment_profile_candidate"]=adjustment_profile
        subtitle_bindings=None
        if subtitle_style_map is not None:
            from .filmora_subtitles import validate_subtitle_style_map
            try:
                subtitle_bindings=validate_subtitle_style_map(subtitle_style_map,Path(source).resolve().parent)
            except (ValueError,TypeError,KeyError,OSError) as exc:
                return blocked(f"Subtitle style mapping blocked: {exc}")
        output_limit=grid["reference_frame_count"] if grid else None
        video, audio = [], []
        transition_audio_entries=[]
        pinned_media = {}
        visual_profiles = {}
        audio_profiles = []
        track_profiles = []
        excluded_tracks = []
        excluded_audio = []
        excluded_frame_grid = []
        audio_tails = []
        if nested_profile is not None:
            profiles={"transform_profile":transform_profile,"chroma_profile":chroma_profile,"color_profile":color_profile,
                      "tone_curve_profile":tone_curve_profile,"hue_curve_profile":hue_curve_profile,
                      "sharpen_profile":sharpen_profile,"wheel_profile":wheel_profile,"hdr_profile":hdr_profile,
                      "effects_profile":effects_profile,"effect_assets":media}
            compound=CompoundCompiler(timelines,inv,media,pinned_media,profiles=profiles,still_fit=still_fit,
                numeric_zero_normal=numeric_zero_normal,track_order=nested_track_order,omit_muted_audio=omit_muted_audio,
                background_profile=compound_background_profile,subtitle_bindings=subtitle_bindings,adjustment_profile=adjustment_profile,retime_profile=retime_profile,audio_retime_profile=audio_retime_profile,frame_interpolation_profile=frame_interpolation_profile,transition_profile=transition_profile,source_archive=source,cutout_profile=cutout_profile)
        tracks = root_timeline["trackInfos"]
        for track_index, track in enumerate(tracks):
            kind = track.get("trackType")
            paired = track_index + 1 < len(tracks) and tracks[track_index + 1].get("trackType") == 1
            try:
                profile = track_candidate(track, track_index, timeline_profile["bus_uid"], paired_visual=paired)
            except ValueError as exc:
                return blocked(f"Track {track_index} profile blocked: {exc}")
            track_profiles.append({"track_index": track_index, **profile})
            muted = profile["mute"]
            if kind == 1 and not profile["visible"]:
                excluded_tracks.append({"track_index": track_index, "reason": "explicit-hidden-visual-track",
                                        "clip_count": len(track["clipList"])})
                continue
            for clip_index, clip in enumerate(track["clipList"]):
                kind = track["trackType"]
                if kind==1 and clip.get("type")==8 and adjustment_profile is not None:
                    from .filmora_adjustment import adjustment_candidate
                    try:
                        layer,evidence=adjustment_candidate(clip,root_timeline["timelineId"],(width,height),
                            profile=adjustment_profile,transform_profile=transform_profile,effects_profile=effects_profile,effect_assets=media,
                            numeric_zero_normal=numeric_zero_normal)
                        begin,end=clip["tlBegin"],clip["tlEnd"]
                        if end>inv["duration_ticks"]:
                            raise ValueError("Effect-only clip exceeds root programme")
                        if output_limit is not None and ClipClock(TICKS,begin,end,clip["inPoint"],clip["outPoint"]).frame_interval(fps,output_limit=output_limit)[0]>=output_limit:
                            raise ValueError("Effect-only clip has no output samples on selected grid")
                        visual_profiles[(track_index,clip_index)]={"adjustment":evidence}
                        video.append((begin,end,track_index,clip_index,layer))
                    except (ValueError,KeyError,TypeError,OverflowError,OSError) as exc:
                        return blocked(f"Effect-only clip blocked: {exc}")
                    continue
                if kind==1 and clip.get("type")==22 and subtitle_bindings is not None:
                    from .filmora_subtitles import subtitle_layer_candidate
                    try:
                        layer,evidence=subtitle_layer_candidate(clip,root_timeline["timelineId"],(width,height),
                            subtitle_bindings,numeric_zero_normal=numeric_zero_normal,transform_profile=transform_profile)
                        begin,end=clip["tlBegin"],clip["tlEnd"]
                        if end>inv["duration_ticks"]:
                            raise ValueError("Subtitle clip exceeds root programme")
                        if output_limit is not None and ClipClock(TICKS,begin,end,clip["inPoint"],clip["outPoint"]).frame_interval(fps,output_limit=output_limit)[0]>=output_limit:
                            raise ValueError("Subtitle clip has no output samples on selected grid")
                        visual_profiles[(track_index,clip_index)]={"subtitle":evidence}
                        video.append((begin,end,track_index,clip_index,layer))
                    except (ValueError,KeyError,TypeError,OverflowError,OSError) as exc:
                        return blocked(f"Subtitle clip blocked: {exc}")
                    continue
                if compound is not None and clip.get("type") in (6,16):
                    try:
                        if clip["tlEnd"]>inv["duration_ticks"]:
                            raise ValueError("Compound clip exceeds root programme")
                        layer,entries,evidence=compound.occurrence(clip,root_timeline["timelineId"],kind,(width,height),
                            muted,(root_timeline["timelineId"],))
                        compound.receipts.append({"parent":root_timeline["timelineId"],"track_index":track_index,
                                                 "clip_index":clip_index,**evidence})
                        if layer is not None:
                            begin,end=clip["tlBegin"],clip["tlEnd"]
                            if output_limit is not None and ClipClock(TICKS,begin,end,clip["inPoint"],clip["outPoint"]).frame_interval(fps,output_limit=output_limit)[0]>=output_limit:
                                raise ValueError("Compound occurrence has no output samples on selected grid")
                            video.append((begin,end,track_index,clip_index,layer))
                            visual_profiles[(track_index,clip_index)]={"compound":evidence}
                        audio.extend((*entry,None,None) for entry in entries)
                    except (ValueError,KeyError,TypeError,OverflowError,OSError) as exc:
                        return blocked(f"Compound sequence blocked: {exc}")
                    continue
                allowed_clip = CLIP_FIELDS | (({"pipBuf", "pipBufSize", "speed", "picSequence"} | OBSERVED_VISUAL_METADATA_FIELDS | INTERPOLATION_FIELDS | TRANSITION_FIELDS)
                                              if kind == 1 else AUDIO_METADATA_FIELDS)
                if (set(clip) - allowed_clip or clip.get("type") != kind
                        or clip.get("streamId") not in ((0,) if kind == 1 else (0, 1))):
                    return blocked("Unknown clip settings, effect chain, type or stream selection")
                begin, end, trim, out = (_int(clip.get(k), k) for k in
                                         ("tlBegin", "tlEnd", "inPoint", "outPoint"))
                if not 0 <= begin < end <= inv["duration_ticks"] or out - trim != end - begin:
                    return blocked("Trim, speed or timeline range outside neutral candidate profile")
                if kind == 1:
                    if clip.get("picSequence", False) is not False:
                        return blocked("Image sequence needs a qualified native mapping")
                    try:
                        retime=visual_clock_candidate(clip,retime_profile)
                        interpolation=interpolation_candidate(clip,frame_interpolation_profile)
                        transition=transition_candidate(clip,transition_profile,TICKS,assets=media)
                        visual_profiles[(track_index, clip_index)] = {
                            "basic_effects": default_basic_candidate(
                                    clip, transform_profile=transform_profile, canvas=(width, height),
                                    chroma_profile=chroma_profile, color_profile=color_profile,
                                    tone_curve_profile=tone_curve_profile, hue_curve_profile=hue_curve_profile, sharpen_profile=sharpen_profile, wheel_profile=wheel_profile, hdr_profile=hdr_profile, effects_profile=effects_profile,effect_assets=media),
                            "metadata": visual_metadata_candidate(clip, root_timeline["timelineId"],source_archive=source,cutout_profile=cutout_profile),
                            "retime":retime,"source_interpolation":interpolation,"transition":transition}
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        return blocked(f"Visual clip profile blocked: {exc}")
                else:
                    try:
                        audio_profile = audio_defaults_candidate(clip, root_timeline["timelineId"],effects_profile=audio_effects_profile,
                            muted_omission_programme_end=inv["duration_ticks"] if muted and omit_muted_audio else None)
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        return blocked(f"Audio clip profile blocked: {exc}")
                    audio_profiles.append({"track_index": track_index, "clip_index": clip_index, **audio_profile})
                source_id = clip.get("sourceUuid")
                if not isinstance(source_id, str) or not source_id:
                    return blocked("Invalid source UUID")
                if kind==1 and output_limit is not None:
                    try:
                        first,stop=ClipClock(TICKS,begin,end,trim,out).frame_interval(fps,output_limit=output_limit)
                    except ValueError as exc:
                        return blocked(str(exc))
                    if first>=stop:
                        excluded_frame_grid.append({"track_index":track_index,"clip_index":clip_index,
                            "timeline_ticks":[begin,end],"source_ticks":[trim,out],"source_uuid":source_id,
                            "visual_profile":visual_profiles[(track_index,clip_index)],
                            "reason":"no-sampled-frames-on-explicit-output-grid"})
                        continue
                if kind == 2 and muted and omit_muted_audio:
                    try:
                        from .filmora_audio_retime import muted_audio_clock_candidate
                        clock_evidence=muted_audio_clock_candidate(clip,audio_retime_profile)
                        if clock_evidence is not None and audio_profile.get("authored_effects"):
                            raise ValueError("Muted short-end discrepancy requires neutral audio controls")
                    except (ValueError, TypeError, KeyError, OverflowError) as exc:
                        return blocked(f"Muted audio clock blocked: {exc}")
                    centered=audio_profile.get("muted_centered_transition")
                    if centered is not None:
                        centered={**centered,"adjacent_clip_indices":[i for i,other in enumerate(track["clipList"])
                            if i!=clip_index and other.get("tlBegin")==end],"track_mute_verified":True}
                    excluded_audio.append({"track_index": track_index, "clip_index": clip_index,
                                           "source_uuid": source_id, "reason": "explicit-muted-neutral-audio-track",
                                           **({"clock_evidence":clock_evidence} if clock_evidence is not None else {}),
                                           **({"muted_centered_transition":centered} if centered is not None else {})})
                    continue
                if source_id not in media:
                    return blocked("Explicit local media mapping required for every used source UUID")
                if source_id not in pinned_media:
                    pinned_media[source_id] = pin(media[source_id])
                ref = pinned_media[source_id]
                if kind == 1:
                    basic=visual_profiles[(track_index,clip_index)]["basic_effects"]
                    try:
                        layer=visual_media_candidate(clip,ref,basic,(width,height),inv["resources"].get(source_id,{}),
                            still_fit=still_fit,numeric_zero_normal=numeric_zero_normal,retime=visual_profiles[(track_index,clip_index)]["retime"],
                            interpolation=visual_profiles[(track_index,clip_index)]["source_interpolation"],
                            transition=visual_profiles[(track_index,clip_index)]["transition"],metadata=visual_profiles[(track_index,clip_index)]["metadata"])
                    except (ValueError,OSError) as exc:
                        return blocked(f"Visual media candidate blocked: {exc}")
                    video.append((begin,end,track_index,clip_index,layer))
                    transition=visual_profiles[(track_index,clip_index)]["transition"] or {}
                    for sound in transition.get("transition_audio",[]):
                        if audio_layout_profile is None:
                            return blocked("Transition audio requires explicit native PCM layout profile")
                        span=Fraction(sound["source_samples"],sound["source_rate"])
                        retime={"mode":"affine-forward","source_start":"0","source_end":str(span)}
                        transition_audio_entries.append((sound["begin_ticks"],sound["end_ticks"],0,span*TICKS,sound["decoded"],
                                      muted,False,retime,[sound["gain_stage"]],sound["decode_receipt"]))
                else:
                    decode_receipt=None
                    if Path(ref["path"]).suffix.lower() != ".wav":
                        if audio_stream_map is None:
                            return blocked("Neutral audio mix requires checksum-pinned PCM WAV sources")
                        try:
                            key=(source_id,clip["streamId"])
                            if key not in resolved_streams:
                                resolved_streams[key]=resolve_stream(bindings,source_id,clip["streamId"],ref,inv["resources"].get(source_id))
                                stream_receipts.append(resolved_streams[key][2])
                            ref,decode_receipt,_=resolved_streams[key]
                        except (ValueError,KeyError,TypeError,OSError) as exc:
                            return blocked(f"Embedded audio blocked: {exc}")
                    try:
                        tail = None
                        audio_retime=None
                        from .filmora_metadata import speed_kind
                        if speed_kind(clip) not in ("implicit_unit_candidate","explicit_unit_candidate"):
                            audio_retime=audio_clock_candidate(clip,audio_retime_profile)
                            audio_profiles[-1]["retime"]=audio_retime
                        if audio_tail_silence and audio_retime is None:
                            if audio_layout_profile is not None:
                                rate,_,_,available,_ = _source_header(ref["path"])
                            else:
                                with wave.open(ref["path"], "rb") as stream:
                                    if stream.getcomptype() != "NONE" or stream.getsampwidth() not in (2,3,4):
                                        return blocked("PCM source tail requires validated PCM")
                                    rate,available=stream.getframerate(),stream.getnframes()
                            start_sample,_ = grid_position(trim,rate,audio_grid_profile)
                            end_sample,_ = grid_position(out,rate,audio_grid_profile)
                            if end_sample > available:
                                if start_sample >= available or end_sample - available > rate // 10:
                                    return blocked("PCM source tail exceeds bounded verified silence policy")
                                tail = Fraction(available, rate)
                                audio_tails.append({"track_index": track_index, "clip_index": clip_index,
                                                    "source_uuid": source_id, "source_sha256": ref["sha256"],
                                                    "actual_source_samples": available, "sample_rate": rate,
                                                    "requested_end_sample": end_sample,
                                                    "silence_samples": end_sample - available,
                                                    "policy": "explicit-short-source-tail-silence-candidate"})
                        if audio_retime is None:
                            audio_clock_candidate(clip,audio_retime_profile,pcm_tail_end=tail)
                    except (ValueError, KeyError, TypeError, OverflowError, wave.Error, OSError, EOFError) as exc:
                        return blocked(f"Audio clip clock blocked: {exc}")
                    audio.append((begin,end,trim,out,ref,muted,tail is not None,audio_retime["native"] if audio_retime else None,audio_profile.get("authored_effects"),decode_receipt))
        if compound is not None:
            inv["project_profile_candidate"]["compound_occurrences"]=compound.receipts
        inv["project_profile_candidate"]["tracks"] = track_profiles
        inv["project_profile_candidate"]["excluded_tracks"] = excluded_tracks
        inv["project_profile_candidate"]["audio_clips"] = audio_profiles
        inv["project_profile_candidate"]["audio_streams"]=stream_receipts
        inv["project_profile_candidate"]["excluded_audio_clips"] = excluded_audio
        inv["project_profile_candidate"]["audio_tail_silence"] = audio_tails
        inv["project_profile_candidate"]["excluded_frame_grid_clips"] = excluded_frame_grid
        if not video:
            return blocked("Native programme needs visual clips")
        try:
            video,transition_groups=group_centered_dissolves(video,{k:v.get("transition") for k,v in visual_profiles.items()},(width,height),TICKS)
        except ValueError as exc:
            return blocked(f"Centered dissolve blocked: {exc}")
        if transition_groups:
            for group in transition_groups:
                track=group["track_index"]
                indices=group["clip_indices"]
                group["source_profiles"]=[visual_profiles[(track,i)] for i in indices]
            inv["project_profile_candidate"]["source_dissolve_groups"]=transition_groups
        overlaps = visual_overlap_counts([(begin, track, end) for begin, end, track, _, _ in video])
        tracks = sorted({v[2] for v in video})
        if overlaps["same_track"]:
            return blocked("Within-track overlapping visual clips need a qualified transition or compositing mapping")
        if visual_track_order is None:
            if overlaps["different_track"]:
                return blocked("Overlapping visual tracks require explicit bottom-to-top paint order")
            video.sort(key=lambda item: (item[0], item[2], item[3]))
            inv["composition_candidate"] = {"policy": "disjoint-time-order", "track_order_bottom_to_top": None}
        else:
            try:
                paint_order = resolve_visual_track_order(tracks, visual_track_order)
            except ValueError as exc:
                return blocked(str(exc))
            rank = {track: i for i, track in enumerate(paint_order)}
            video.sort(key=lambda item: (rank[item[2]], item[0], item[3]))
            inv["composition_candidate"] = {"policy": "explicit-track-order-candidate-not-editor-qualified",
                                            "track_order_bottom_to_top": paint_order}
        inv["composition_candidate"]["layer_sources"] = [
            {"layer_id": f"filmora-clip-{i}", "track_index": track, "clip_index": clip,
             "timeline_ticks": [begin, end], "visual_profile": visual_profiles[(track, clip)]}
            for i, (begin, end, track, clip, _) in enumerate(video)]
        if not audio:
            return blocked("Native programme needs at least one pinned PCM audio clip")
        audio.extend(transition_audio_entries)
        from .filmora_reactive_effects import has_programme_port,programme_graph
        graph_driven=any(has_programme_port(layer) for _,_,_,_,layer in video)
        try:
            layout_by_path={}
            if audio_layout_profile is not None:
                first_rate,first_channels,_,first_frames,first_fmt=_source_header(audio[0][4]["path"])
                sample_rate=timeline_profile.get("sample_rate") or inv.get("sample_rate") or first_rate
                channels=timeline_profile.get("channels") or first_channels
                sample_count,programme_grid=grid_position(inv["duration_ticks"],sample_rate,audio_grid_profile)
                for entry in audio:
                    ref=entry[4]
                    key=(ref["path"],ref["sha256"])
                    if key not in layout_by_path:
                        layout_by_path[key]=source_layout(ref["path"],sample_rate,channels,rate_profile=audio_rate_profile)
                whole_source=(first_fmt=="integer" and first_rate==sample_rate and first_channels==channels
                              and first_frames==sample_count)
                inv["project_profile_candidate"]["audio_source_layouts"]=[
                    {"source_sha256":key[1],**evidence} for key,(_,evidence) in layout_by_path.items()]
            else:
                with wave.open(audio[0][4]["path"], "rb") as stream:
                    sample_rate = inv.get("sample_rate") or stream.getframerate()
                    sample_count,programme_grid = grid_position(inv["duration_ticks"],sample_rate,audio_grid_profile)
                    channels = stream.getnchannels()
                    if timeline_profile.get("channels") not in (None, channels):
                        return blocked("Audio source channels differ from declared timeline channels")
                    whole_source = (stream.getcomptype() == "NONE" and stream.getframerate() == sample_rate
                                    and stream.getnframes() == sample_count)
            # Preserve the original single-source workflow without a needless copy.
            audio_doc = {"sample_rate": sample_rate, "start_sample": 0, "end_sample": sample_count,
                         "fade_seconds": 0}
            audio_mix = None
            grid_evidence=[]
            if (not graph_driven and len(audio) == 1 and audio[0][:4] == (0, inv["duration_ticks"], 0, inv["duration_ticks"])
                    and not audio[0][5] and audio[0][7] is None and audio[0][8] is None and audio[0][9] is None and whole_source):
                audio_doc["source"] = audio[0][4]
            else:
                clips = []
                effect_evidence=[]
                for i, (begin,end,trim,out,ref,muted,tail_silence,retime,stages,decode_receipt) in enumerate(audio):
                    start,start_grid=grid_position(begin,sample_rate,audio_grid_profile)
                    stop,stop_grid=grid_position(end,sample_rate,audio_grid_profile)
                    if stop<=start:
                        return blocked("Audio clip has no samples on selected grid")
                    source_grid=None
                    layout,layout_evidence=layout_by_path.get((ref["path"],ref["sha256"]),({},None))
                    native_rate=layout_evidence["sample_rate"] if layout_evidence else sample_rate
                    if native_rate!=sample_rate and tail_silence:
                        return blocked("Rate-converted source tail needs an explicit composed silence policy")
                    if native_rate!=sample_rate and retime is None:
                        # Keep authored native source endpoints, not snapped source indices.
                        _,source_a=grid_position(trim,native_rate,audio_grid_profile)
                        _,source_b=grid_position(out,native_rate,audio_grid_profile)
                        source_start,native_retime=mix_rate_conversion(trim,out,native_rate,sample_rate)
                        source_grid={"exact_source_start_sample":native_retime["source_start"],
                                     "exact_source_end_sample":native_retime["source_end"],
                                     "native_rate":native_rate,"start_grid_candidate":source_a,"end_grid_candidate":source_b,
                                     "output_duration_error_samples":str(Fraction(stop-start)-Fraction((out-trim)*sample_rate,TICKS))}
                    elif retime is None:
                        source_start,source_a=grid_position(trim,sample_rate,audio_grid_profile)
                        source_stop,source_b=grid_position(out,sample_rate,audio_grid_profile)
                        discrepancy=source_start+stop-start-source_stop
                        if discrepancy and (audio_grid_profile is None or abs(discrepancy)>1):
                            return blocked("Audio trim does not preserve exact 1x sample duration")
                        source_grid={"start":source_a,"end":source_b,"unit_end_adjustment_samples":discrepancy}
                        native_retime=None
                    else:
                        source_start,native_retime=mix_retime(retime,native_rate,sample_rate)
                    effect_graph,controls=native_effect_graph(stages,sample_rate,stop-start)
                    if controls:
                        effect_evidence.append({"id":f"filmora-audio-{i}","controls":controls,"output_parity":"unverified"})
                    clips.append({"id":f"filmora-audio-{i}","source":ref,**layout,
                                  "timeline_start_sample":start,"source_start_sample":source_start,
                                  "sample_count":stop-start,"mute":muted,"source_tail_silence":tail_silence,
                                  **({"retime":native_retime} if native_retime is not None else {}),
                                  **({"effect_graph":effect_graph} if effect_graph is not None else {}),
                                  **({"decode_receipt":decode_receipt} if decode_receipt is not None else {})})
                    if audio_grid_profile is not None:
                        grid_evidence.append({"id":f"filmora-audio-{i}","start":start_grid,"end":stop_grid,
                                              "source":source_grid})
                inv["project_profile_candidate"]["audio_effects"]=effect_evidence
                audio_mix, _ = validate_mix({"schema": AUDIO_MIX_SCHEMA, "sample_rate": sample_rate,
                                             "sample_count": sample_count, "channels": channels,
                                             "clips": clips, **({"effect_graph":programme_graph(sample_rate)} if graph_driven else {})}, Path(source).resolve().parent)
                if graph_driven:
                    inv["project_profile_candidate"]["reactive_programme_graph"]={"policy":"native-master-visual-only-rms-comparison",
                        "effect_graph":audio_mix["effect_graph"],"output_parity":"unverified"}
            if audio_grid_profile is not None:
                inv["project_profile_candidate"]["audio_sample_grid"]={"profile":audio_grid_profile,
                    "programme_end":programme_grid,"clips":grid_evidence}
        except (ValueError, OSError, wave.Error, EOFError, ZeroDivisionError) as exc:
            return blocked(f"Neutral audio mix cannot be conformed: {exc}")
        # The observed reactive profile is a programme-clock single-source
        # comparison. Do not silently bind a different or processed mix.
        from .filmora_reactive_effects import PROFILE as REACTIVE_PROFILE
        if effects_profile==REACTIVE_PROFILE and "effect-audio-source" in media:
            audible=[entry for entry in audio if not entry[5]]
            if (len(audible)!=1 or audible[0][0]!=0 or audible[0][2]!=0 or audible[0][1]!=audible[0][3]
                    or audible[0][1]<inv["duration_ticks"] or any(audible[0][j] for j in (6,7,8,9))):
                return blocked("Reactive comparison requires one unprocessed full-programme soundtrack")
            try:
                drive_source=pin(media["effect-audio-source"])
            except (ValueError,OSError) as exc:
                return blocked(f"Reactive soundtrack binding blocked: {exc}")
            if drive_source["sha256"]!=audible[0][4]["sha256"]:
                return blocked("Reactive comparison soundtrack pin differs from authored programme")
        layers = [{"id": f"filmora-clip-{i}", **layer}
                  for i, (_, _, _, _, layer) in enumerate(video)]
        if output_limit is not None and abs(Fraction(output_limit)-Fraction(sample_count,sample_rate)*fps)>1:
            return blocked("Reference output grid would differ from exact audio duration by more than one frame")
        project = {"schema": "framerudiments.project.v1", "purpose": "visualiser",
                   "width": width, "height": height, "fps": int(fps),
                   "fps_reason": "Original Filmora output grid",
                   "audio": audio_doc,
                   "clock": {"bpm": 60, "status": "synthetic",
                             "authority": "Non-musical computational placeholder; no beat-driven effects"},
                   "render_quality": {"enabled": False},
                   "background": {"colour": "#000000"}, "layers": layers}
        if output_limit is not None:
            project.update(output_frame_count=output_limit,
                output_frame_count_reason="Explicit metadata-verified reference floor/ceil frame grid; authored audio and clip clocks preserved")
        return ImportPlan(self.name, sha, inv, project, (), audio_mix)

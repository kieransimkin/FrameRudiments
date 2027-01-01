"""Evidence-bounded, read-only Filmora WFP adapter.

Observed format: Filmora 15.6.4 / 15.7.11; see docs/project-importers.md.
Never extract ZIP entries or follow project-authored filesystem paths.
"""
from fractions import Fraction
from pathlib import Path
import wave
from zipfile import ZipFile

from PIL import Image

from ..io import parse_json
from . import ImportPlan, digest, pin
from .filmora_metadata import inventory_details, safe_timeline_member, unit_clip_clock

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
    return before, inventory, document, timelines


# Only fields understood by the initial neutral-clip candidate profile.
# Additional fields, even when they look innocuous, need a documented mapping.
CLIP_FIELDS = {"thisUId", "type", "sourceUuid", "filename", "streamId",
               "tlBegin", "tlEnd", "inPoint", "outPoint", "effectChainList"}
TRACK_FIELDS = {"trackType", "trackTag", "clipList"}
TIMELINE_FIELDS = {"timelineId", "type", "trackInfos"}
ROOT_FIELDS = {"timelineInfos", "resources"}


class FilmoraImporter:
    name = "filmora"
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
        end, exclusive = display_end(video, probe(video.path, ffprobe, timeout=30)["streams"])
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
                "output_frame_interval": [first, stop], "samples": samples,
                "effects_unmapped": bool(clip.get("effectChainList")),
                "transition_unmapped": bool(clip.get("preTransition") or clip.get("postTransition"))}

    def compile(self, source, media):
        sha, inv, document, timelines = _read(source)
        blockers = []

        def blocked(message):
            blockers.append(message)
            blockers.extend(gap for gap in inv["conversion_gaps"] if gap not in blockers)
            return ImportPlan(self.name, sha, inv, None, tuple(blockers))

        if len(timelines) != 1:
            return blocked("Nested or multiple timelines need a qualified mapping")
        if set(document) - ROOT_FIELDS or set(timelines[0]) - TIMELINE_FIELDS:
            return blocked("Unknown root/timeline settings; native conformance not established")
        fps = Fraction(*inv["fps"])
        width, height = inv["resolution"]
        duration = Fraction(inv["duration_ticks"], TICKS)
        if fps.denominator != 1 or not 1 <= fps <= 120:
            return blocked("Native project requires integer FPS; rational-rate support is pending")
        if not all(16 <= x <= 7680 and x % 2 == 0 for x in (width, height)):
            return blocked("Unsupported native canvas dimensions")
        if duration <= 0 or (duration * fps).denominator != 1:
            return blocked("Duration is not an exact native frame count")
        video, audio = [], []
        for track in timelines[0]["trackInfos"]:
            if set(track) - TRACK_FIELDS or track.get("trackType") not in (1, 2):
                return blocked("Unknown track settings or track type")
            for clip in track["clipList"]:
                kind = track["trackType"]
                if (set(clip) - CLIP_FIELDS or clip.get("type") != kind
                        or clip.get("effectChainList") or clip.get("streamId") != (0 if kind == 1 else 1)):
                    return blocked("Unknown clip settings, effect chain, type or stream selection")
                begin, end, trim, out = (_int(clip.get(k), k) for k in
                                         ("tlBegin", "tlEnd", "inPoint", "outPoint"))
                if not 0 <= begin < end <= inv["duration_ticks"] or out - trim != end - begin:
                    return blocked("Trim, speed or timeline range outside neutral candidate profile")
                source_id = clip.get("sourceUuid")
                if not isinstance(source_id, str) or source_id not in media:
                    return blocked("Explicit local media mapping required for every used source UUID")
                ref = pin(media[source_id])
                if kind == 1:
                    if Path(ref["path"]).suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}:
                        # Native exact-clock full-canvas layer makes the candidate;
                        # its actual decoder/geometry/trim are verified by publish.
                        layer = {"type": "video-clip", "asset": ref, "ticks_per_second": TICKS,
                                 "timeline_start": begin, "timeline_end": end,
                                 "source_in": trim, "source_out": out, "stream": 0}
                        video.append((begin, end, layer))
                        continue
                    if any((Fraction(t, TICKS) * fps).denominator != 1 for t in (begin, end)):
                        return blocked("Still clip boundary is not exactly on the native frame grid")
                    if trim != 0:
                        return blocked("Still-image trim outside neutral candidate profile")
                    with Image.open(ref["path"]) as image:
                        if (image.format != "PNG" or image.size != (width, height)
                                or image.mode != "RGB" or getattr(image, "n_frames", 1) != 1
                                or any(k in image.info for k in ("icc_profile", "gamma", "transparency"))):
                            return blocked("Only neutral, full-canvas opaque RGB PNG clips are mapped")
                        image.load()
                    video.append((begin, end, {"type": "sprite", "asset": ref,
                                              "center": [width / 2, height / 2], "width": width,
                                              "start_seconds": begin / TICKS, "end_seconds": end / TICKS}))
                else:
                    if trim != 0:
                        return blocked("Audio trim outside neutral candidate profile")
                    audio.append((begin, end, ref))
        video.sort(key=lambda item: item[0])
        if not video or any(a[1] > b[0] for a, b in zip(video, video[1:])):
            return blocked("Overlapping visual clips need a qualified compositing order")
        if len(audio) != 1 or audio[0][:2] != (0, inv["duration_ticks"]):
            return blocked("Initial native profile requires one full-programme PCM WAV audio clip")
        with wave.open(audio[0][2]["path"], "rb") as stream:
            sample_rate = stream.getframerate()
            sample_count = duration * sample_rate
            if (stream.getcomptype() != "NONE" or sample_count.denominator != 1
                    or stream.getnframes() != sample_count):
                return blocked("Audio must match the exact programme sample clock")
        layers = [{"id": f"filmora-clip-{i}", **layer}
                  for i, (_, _, layer) in enumerate(video)]
        project = {"schema": "framerudiments.project.v1", "purpose": "visualiser",
                   "width": width, "height": height, "fps": int(fps),
                   "fps_reason": "Original Filmora output grid",
                   "audio": {"source": audio[0][2], "sample_rate": sample_rate,
                             "start_sample": 0, "end_sample": int(sample_count), "fade_seconds": 0},
                   "clock": {"bpm": 60, "status": "synthetic",
                             "authority": "Non-musical computational placeholder; no beat-driven effects"},
                   "render_quality": {"enabled": False},
                   "background": {"colour": "#000000"}, "layers": layers}
        return ImportPlan(self.name, sha, inv, project, ())

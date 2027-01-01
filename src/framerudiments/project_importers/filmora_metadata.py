"""Lossless clocks and capability inventory for observed Filmora WFP metadata.

This is an inspection aid, not a renderer or permission to trust archive paths.
No effect is treated as neutral merely because its identifier is recognised.
"""
from collections import Counter
from fractions import Fraction
from pathlib import Path
import os
import re
from urllib.parse import unquote, urlsplit

from ..io import parse_json
from ..video_clip import ClipClock, fit_scales
from .filmora_basic import CROP_ID, crop_profile, observed_visual_profile


_GUID = r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"


def safe_timeline_member(value):
    """Allow legacy bare tokens and the exact brace-wrapped UUID archive form."""
    if not isinstance(value, str) or not (
        re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) or re.fullmatch(r"\{" + _GUID + r"\}", value)
    ):
        raise ValueError("Invalid Filmora timeline routing identifier")
    return f"ProjectFolder/Medias/{value}/timeline.wesproj"


def _clock(value, fps, ticks_per_second):
    if type(value) is not int or value < 0 or value > ticks_per_second * 43200:
        raise ValueError("Invalid Filmora clock value")
    exact = Fraction(value, ticks_per_second) * fps
    nearest = (2 * exact.numerator + exact.denominator) // (2 * exact.denominator)
    error = abs(Fraction(nearest, 1) / fps * ticks_per_second - value)
    # Integer Filmora ticks may round a frame boundary by one 100ns tick.
    # Never convert genuine subframe edits to the nearest frame silently.
    return {"ticks": value, "frame_ratio": [exact.numerator, exact.denominator],
            "nearest_frame": nearest, "grid": "exact" if not error else
            "rounded_tick" if error <= 1 else "off_grid"}


def _rate(timeline, fallback):
    raw = timeline.get("frameRate")
    if raw is None:
        return fallback
    if not isinstance(raw, dict) or any(type(raw.get(key)) is not int or raw[key] <= 0
                                        for key in ("num", "den")):
        raise ValueError("Invalid Filmora timeline frameRate")
    return Fraction(raw["num"], raw["den"])


def _effects(clip, limit):
    result = []
    total = 0
    for chain in clip.get("effectChainList", []):
        if not isinstance(chain, dict):
            raise ValueError("Invalid Filmora effect chain")
        effects = chain.get("effectList", [])
        if not isinstance(effects, list) or len(effects) > limit:
            raise ValueError("Invalid/oversized Filmora effect list")
        total += len(effects)
        if total > limit:
            raise ValueError("Too many effects on Filmora clip")
        rows = []
        for e in effects:
            if not isinstance(e, dict):
                raise ValueError("Invalid Filmora effect entry")
            rows.append({"id": e.get("id"), "type": e.get("type"), "enable": e.get("enable"),
                         "fields": sorted(e), "parameter_count": len(e.get("paramList", []))
                         if isinstance(e.get("paramList", []), list) else None})
        result.append({"name": chain.get("name"), "effects": rows, "fields": sorted(chain)})
    return result


def _resources(document, limit):
    resources = document.get("resources", [])
    if not isinstance(resources, list) or len(resources) > limit:
        raise ValueError("Invalid/oversized Filmora resource list")
    result = {}
    for r in resources:
        if not isinstance(r, dict):
            raise ValueError("Invalid Filmora resource entry")
        uid = r.get("sourceUuid")
        if not isinstance(uid, str) or not uid or uid in result:
            raise ValueError("Missing/duplicate Filmora resource UUID")
        # Keep only fields needed for conform; exclude camera GPS and other metadata.
        safe = {k: r.get(k) for k in ("filename", "mediaLength", "streamType",
                                     "audioStreamCount", "videoStreamCount")}
        for kind, fields in (("vidStreamInfo", ("vidStreamId", "width", "height", "frameRate",
                                                 "streamLength", "startTimestamp", "totalFrames", "rotation")),
                             ("audStreamInfo", ("audStreamId", "sampleRate", "channels", "streamLength",
                                                 "startTimestamp", "bitsDepth", "bitDepth"))):
            streams = r.get(kind, [])
            if not isinstance(streams, list) or len(streams) > 64 or any(not isinstance(v, dict) for v in streams):
                raise ValueError("Invalid/oversized Filmora stream metadata")
            safe[kind] = [{k: v.get(k) for k in fields if k in v} for v in streams]
        result[uid] = safe
    return result



def speed_kind(clip):
    """Conservative classification, not an inferred Filmora retiming curve."""
    speed = clip.get("speed")
    if speed is None:
        return "implicit_unit_candidate"
    if not isinstance(speed, dict) or set(speed) - {"offset", "offsetEnd", "reverse", "speedParam"}:
        return "unknown"
    if speed.get("reverse") is True:
        return "reverse"
    if speed.get("reverse") is not False or not isinstance(speed.get("speedParam"), str):
        return "unknown"
    try:
        curve = parse_json(speed["speedParam"])
        if not isinstance(curve, dict) or set(curve) - {"Version", "ParameterType", "keyframeSets", "MD5", "_totalTime", "reverse"}:
            return "unknown"
        if curve.get("reverse") == 1:
            return "reverse"
        if curve.get("Version") != 3 or curve.get("ParameterType") != 0:
            return "unknown"
        keys = curve.get("keyframeSets")
        if not isinstance(keys, list) or not keys or len(keys) > 4096 or any(not isinstance(k, dict) for k in keys):
            return "unknown"
        times = [Fraction(str(k["_time"])) for k in keys]
        if times[0] != 0 or any(a >= b for a, b in zip(times, times[1:])):
            return "unknown"
        for k in keys:
            if set(k) - {"_time", "Interpolation", "_value", "_leftDerivative", "_rightDerivative"}:
                return "unknown"
            if k.get("Interpolation") != 6:
                return "unknown"
            if any(type(k.get(field, 0)) not in (int, float) for field in ("_value", "_leftDerivative", "_rightDerivative")):
                return "unknown"
            if k["_value"] != 1 or k.get("_leftDerivative", 0) != 0 or k.get("_rightDerivative", 0) != 0:
                return "retimed"
        return "explicit_unit_candidate"
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError):
        return "unknown"


def unit_clip_clock(clip, ticks_per_second, *, pcm_tail_end=None):
    if speed_kind(clip) not in {"implicit_unit_candidate", "explicit_unit_candidate"}:
        raise ValueError("Clip speed is not an established forward unit-speed candidate")
    clock = ClipClock(ticks_per_second, *(clip[k] for k in ("tlBegin", "tlEnd", "inPoint", "outPoint")))
    # The raw integer trim fields remain authoritative. Only an explicitly
    # source-verified short PCM tail can explain a conflicting end offset.
    speed = clip.get("speed")
    if speed:
        for key, exact in (("offset", clock.source_begin), ("offsetEnd", clock.source_end)):
            value = speed.get(key)
            if type(value) not in (int, float):
                raise ValueError("Filmora speed offsets do not agree with the original integer source trim")
            actual = Fraction(str(value))
            if abs(actual - exact) <= Fraction(1, ticks_per_second):
                continue
            if (key == "offsetEnd" and pcm_tail_end is not None
                    and clock.source_begin < pcm_tail_end < exact
                    and exact - pcm_tail_end <= Fraction(1, 10)
                    and abs(actual - pcm_tail_end) <= Fraction(1, 1000)):
                continue
            raise ValueError("Filmora speed offsets do not agree with the original integer source trim")
    return clock


def visual_overlap_counts(intervals):
    """Count raw half-open visual overlaps, without assuming paint order."""
    from heapq import heappush, heappop

    active, tracks = [], Counter()
    counts = Counter({"clips": 0, "any_overlap": 0, "same_track": 0, "different_track": 0})
    for begin, track, end in sorted(intervals):
        if end <= begin:
            continue
        counts["clips"] += 1
        while active and active[0][0] <= begin:
            _, earlier = heappop(active)
            tracks[earlier] -= 1
        if active:
            counts["any_overlap"] += 1
        if tracks[track]:
            counts["same_track"] += 1
        if len(active) > tracks[track]:
            counts["different_track"] += 1
        heappush(active, (end, track))
        tracks[track] += 1
    return dict(counts)


def resolve_visual_track_order(track_indices, requested):
    """Return explicit bottom-to-top paint order; never infer an editor order."""
    known = sorted(set(track_indices))
    if requested == "file-forward":
        return known
    if requested == "file-reverse":
        return list(reversed(known))
    if (not isinstance(requested, (list, tuple))
            or any(type(i) is not int for i in requested)
            or sorted(requested) != known):
        raise ValueError("Visual track order must list every nonempty visual track exactly once")
    return list(requested)


def stack_evidence(timeline, fps, frame, ticks_per_second):
    """Exact active clip intervals and two source track-order hypotheses."""
    if type(frame) is not int or frame < 0 or Fraction(frame, 1) / fps > 43200:
        raise ValueError("Stack audit frame outside bounded nonnegative timeline")
    time = Fraction(frame, 1) / fps
    ticks = time * ticks_per_second
    rows = []
    tracks = set()
    for track_index, track in enumerate(timeline["trackInfos"]):
        if track.get("trackType") != 1:
            continue
        for clip_index, clip in enumerate(track["clipList"]):
            begin, end = clip.get("tlBegin"), clip.get("tlEnd")
            if type(begin) is not int or type(end) is not int or not begin <= ticks < end:
                continue
            tracks.add(track_index)
            unit_time = None
            try:
                clock = unit_clip_clock(clip, ticks_per_second)
                unit_time = str(clock.source_time(frame, fps))
            except (ValueError, KeyError, TypeError, OverflowError):
                pass
            try:
                pip = native_pip_candidate(clip) if "pipBuf" in clip else None
            except ValueError:
                pip = None
            rows.append({"track_index": track_index, "clip_index": clip_index,
                         "track_tag": track.get("trackTag"), "track_visible": track.get("visible"),
                         "clip_type": clip.get("type"), "source_uuid": clip.get("sourceUuid"),
                         "timeline_id": clip.get("timelineId"), "timeline_ticks": [begin, end],
                         "raw_unit_source_time": unit_time, "named_static_pip_candidate": pip,
                         "effect_ids": [str(e["id"]) for chain in _effects(clip, 4096) for e in chain["effects"]],
                         "transition_fields": [key for key in ("preTransition", "postTransition") if key in clip]})
    indices = sorted(tracks)
    return {"frame": frame, "fps": str(fps), "time": str(time), "tick_ratio": str(ticks),
            "active_visual_clips": rows, "active_visual_track_count": len(indices),
            "same_track_conflict": len(rows) != len(indices),
            "bottom_to_top_hypotheses": {"file-forward": indices, "file-reverse": indices[::-1]},
            "status": "raw-active-stack-not-qualified-paint-order"}

def inventory_details(info, document, timelines, summaries, ticks_per_second, limit):
    """Keep the ordered timeline graph, exact clocks, source IDs and feature gaps."""
    fps = Fraction(*info["project_timeline_framerate"])
    resources = _resources(document, limit)
    references = set()
    timeline_ids = [t.get("timelineId") for t in timelines]
    if len(set(timeline_ids)) != len(timeline_ids):
        # Old synthetic clients can contain repeated IDs. Refuse ambiguity for real
        # graph routing; retain older diagnostic behaviour if there is no current ID.
        if document.get("currentTimelineId") is not None:
            raise ValueError("Duplicate Filmora timeline identifier")
    current = document.get("currentTimelineId")
    if current is not None and current not in timeline_ids:
        raise ValueError("Filmora current timeline identifier is missing")
    if current is None and len(timelines) == 1:
        current = timeline_ids[0]
    timings, types, effects, transitions = Counter(), Counter(), Counter(), Counter()
    track_timings = Counter()
    speed_counts = Counter()
    audio_mute_counts = Counter()
    pip_counts, blend_tokens, visual_overlaps = Counter(), Counter(), Counter()
    visual_profile_counts = Counter()
    nested, timeline_rows, track_index = [], [], 0
    for t in timelines:
        tid = t.get("timelineId")
        rate = _rate(t, fps)
        rows = []
        visual_intervals = []
        for idx, tr in enumerate(t["trackInfos"]):
            summary = summaries[track_index]
            track_index += 1
            summary.update({"track_index": idx, "track_uuid": tr.get("uuid"),
                            "track_tag": tr.get("trackTag"), "mute": tr.get("mute"),
                            "visible": tr.get("visible"), "locked": tr.get("locked"),
                            "audio_bus_uuids": tr.get("busUuids")})
            if tr.get("trackType") == 2:
                state = "muted" if tr.get("mute") is True else "unmuted" if tr.get("mute") is False else "not-explicitly-muted" if tr.get("mute") is None else "unknown"
                audio_mute_counts[state] += len(tr["clipList"])
            for c, row in zip(tr["clipList"], summary["clips"], strict=True):
                types[str(c.get("type"))] += 1
                if tr.get("trackType") == 1 and c.get("type") == 1:
                    row["observed_visual_profile"] = observed_visual_profile(c, tid)
                    for label, evidence in row["observed_visual_profile"].items():
                        visual_profile_counts[f"{label}:{'candidate' if evidence['candidate'] else 'unmapped'}"] += 1
                    if all(e["candidate"] for e in row["observed_visual_profile"].values()):
                        visual_profile_counts["both:candidate"] += 1
                    if type(c.get("tlBegin")) is int and type(c.get("tlEnd")) is int:
                        visual_intervals.append((c["tlBegin"], idx, c["tlEnd"]))
                    if "pipBuf" in c:
                        try:
                            raw = c["pipBuf"]
                            if not isinstance(raw, str) or len(raw) > 65536:
                                raise ValueError("Invalid PIP buffer")
                            value = parse_json(raw)
                            token = value.get("BlendMode") if isinstance(value, dict) else None
                            if type(token) is int:
                                token = f"integer:{token}"
                            elif not isinstance(token, str) or len(token) > 128:
                                token = "unknown"
                            blend_tokens[token] += 1
                        except (ValueError, OverflowError):
                            blend_tokens["malformed"] += 1
                        try:
                            pip = native_pip_candidate(c)
                        except ValueError:
                            pip_counts["unmapped"] += 1
                            row["static_pip_candidate"] = None
                            try:
                                zero = native_pip_candidate(c, numeric_zero_normal=True)
                            except ValueError:
                                pass
                            else:
                                if zero["blend_mode"] == "normal":
                                    pip_counts["explicit_zero_normal_candidate"] += 1
                        else:
                            pip_counts["named_static_candidate"] += 1
                            row["static_pip_candidate"] = pip
                    else:
                        pip_counts["absent"] += 1
                row["clock"] = {key: _clock(c[key], rate, ticks_per_second) for key in
                                ("tlBegin", "tlEnd", "inPoint", "outPoint") if key in c}
                timings.update(f"{k}:{v['grid']}" for k, v in row["clock"].items())
                track_timings.update(f"{tr.get('trackType')}:{k}:{v['grid']}" for k, v in row["clock"].items())
                sample_rate = t.get("sampleRate", info.get("project_sample_rate"))
                if tr.get("trackType") == 2 and type(sample_rate) is int and sample_rate > 0:
                    row["timeline_sample_clock"] = {k: _clock(c[k], Fraction(sample_rate), ticks_per_second)
                                                    for k in ("tlBegin", "tlEnd") if k in c}
                uid = c.get("sourceUuid")
                if isinstance(uid, str) and uid:
                    references.add(uid)
                if c.get("timelineId") is not None:
                    nested.append({"parent": tid, "child": c["timelineId"], "clip": c.get("thisUId")})
                chains = _effects(c, limit)
                row["effects"] = chains
                for chain in chains:
                    effects.update(str(e["id"]) for e in chain["effects"])
                row["transitions"] = []
                for key in ("preTransition", "postTransition"):
                    if key in c:
                        value = c[key]
                        if not isinstance(value, dict):
                            raise ValueError("Invalid Filmora transition")
                        transitions[str(value.get("id"))] += 1
                        row["transitions"].append({"side": key, "id": value.get("id"),
                                                   "fields": sorted(value), "clock": {
                                                       k: _clock(value[k], rate, ticks_per_second)
                                                       for k in ("tlBegin", "tlEnd") if k in value},
                                                   "include_trim_frames": value.get("includeTrimFrames"),
                                                   "timeline_id": value.get("timelineId")})
                row["speed_fields"] = sorted(c["speed"]) if isinstance(c.get("speed"), dict) else []
                row["speed_kind"] = speed_kind(c)
                speed_counts[f"{tr.get('trackType')}:{row['speed_kind']}"] += 1
                try:
                    candidate_clock = unit_clip_clock(c, ticks_per_second)
                    row["unit_timing_candidate"] = {"frame_interval": list(candidate_clock.frame_interval(rate)),
                                                    "policy": "half-open output sample instants, not qualified Filmora parity"}
                except (ValueError, KeyError, TypeError, OverflowError):
                    row["unit_timing_candidate"] = None
            rows.append(idx)
        overlaps = visual_overlap_counts(visual_intervals)
        visual_overlaps.update(overlaps)
        timeline_rows.append({"id": tid, "type": t.get("type"), "current": tid == current,
                              "visual_overlap_counts": overlaps,
                              "visual_track_file_order": [i for i, tr in enumerate(t["trackInfos"])
                                                          if tr.get("trackType") == 1 and tr["clipList"]],
                              "fps": [rate.numerator, rate.denominator], "track_count": len(rows),
                              "clip_count": sum(len(tr["clipList"]) for tr in t["trackInfos"]),
                              "fields": sorted(t), "audio_buses": [
                                  {k: bus.get(k) for k in ("busUid", "gain", "balance")}
                                  for bus in t.get("audioBusInfos", []) if isinstance(bus, dict)]})
    gaps = []
    if len(timelines) != 1 or nested:
        gaps.append("Nested/multiple timeline graph needs native composition mapping")
    if effects:
        gaps.append(f"{sum(effects.values())} effect entries require evidence-backed mapping (including defaults)")
    if transitions:
        gaps.append(f"{sum(transitions.values())} transition placements require native timing and effect mapping")
    off_grid = sum(n for k, n in timings.items() if k.endswith(":off_grid"))
    if off_grid:
        gaps.append(f"{off_grid} source or timeline boundaries are genuinely off the video frame grid")
    if any(v for k, v in types.items() if k not in ("1", "2")):
        gaps.append("Non-neutral Filmora clip kinds require native mapping")
    return {"current_timeline_id": current, "timelines": timeline_rows,
            "duration_clock": _clock(info["project_timeline_duration"], fps, ticks_per_second),
            "sample_rate": info.get("project_sample_rate"), "color_space": info.get("project_color_space"),
            "clip_type_counts": dict(types), "clock_grid_counts": dict(timings),
            "clock_grid_counts_by_track_type": dict(track_timings), "speed_kind_counts": dict(speed_counts),
            "audio_clip_mute_counts": dict(audio_mute_counts),
            "visual_overlap_counts": dict(visual_overlaps), "pip_candidate_counts": dict(pip_counts),
            "pip_blend_token_counts": dict(blend_tokens),
            "observed_visual_profile_counts": dict(visual_profile_counts),
            "effect_id_counts": dict(effects), "transition_id_counts": dict(transitions),
            "nested_references": nested, "unresolved_nested_references": [r for r in nested if r["child"] not in timeline_ids],
            "resources": resources, "referenced_source_ids": sorted(references),
            "missing_resource_ids": sorted(references - resources.keys()), "conversion_gaps": gaps}


def media_candidates(inventory, roots, relocations=()):
    """Audit declared local URI paths only inside explicitly authorized roots.

    No recursive search, hashing, downloading, execution, or automatic relinking.
    The report is a proposal; conversion still needs a separate explicit map.
    """
    declared_roots = [Path(os.path.abspath(root)) for root in roots]
    roots = [root.resolve(strict=True) for root in declared_roots]
    if not roots or any(not root.is_dir() for root in roots):
        raise ValueError("Media roots must be existing directories")
    mappings = []
    for old, new in relocations:
        old = Path(old)
        new = Path(new).resolve(strict=True)
        if not old.is_absolute() or ".." in old.parts or not new.is_dir() or not any(
            new.is_relative_to(root) for root in roots
        ):
            raise ValueError("Relocation must map an absolute old root into an authorized media directory")
        mappings.append((old, new))
    result = {}
    for uid in inventory["referenced_source_ids"]:
        resource = inventory["resources"].get(uid, {})
        name = resource.get("filename")
        row = {"status": "unresolved", "candidate": None}
        if isinstance(name, str):
            try:
                parsed = urlsplit(name)
                if parsed.scheme == "file" and not parsed.query and not parsed.fragment:
                    raw = unquote(parsed.path)
                    if parsed.netloc:
                        # A UNC path is only a lexical candidate on Windows and
                        # can be accessed only under an explicitly supplied root.
                        if os.name != "nt" or not re.fullmatch(r"[A-Za-z0-9.-]+", parsed.netloc):
                            result[uid] = row
                            continue
                        raw = "//" + parsed.netloc + raw
                    elif re.match(r"^/[A-Za-z]:/", raw):
                        raw = raw[1:]
                    path = Path(raw)
                    if path.is_absolute() and ".." not in path.parts:
                        # Reject non-local anchors and out-of-root paths before filesystem I/O.
                        candidates = [path]
                        candidates.extend(new / path.relative_to(old) for old, new in mappings
                                          if path.is_relative_to(old))
                        matches = set()
                        for candidate in candidates:
                            if any(candidate.is_relative_to(root) for root in (*declared_roots, *roots)):
                                resolved = candidate.resolve(strict=False)
                                if any(resolved.is_relative_to(root) for root in roots) and resolved.is_file():
                                    matches.add(resolved)
                        if len(matches) == 1:
                            resolved = next(iter(matches))
                            row = {"status": "candidate", "candidate": str(resolved),
                                   "size_bytes": resolved.stat().st_size}
                        elif len(matches) > 1:
                            row = {"status": "ambiguous", "candidate": None,
                                   "matches": sorted(str(p) for p in matches)}
            except (ValueError, OSError):
                pass
        result[uid] = row
    return result


# Names with direct native colour-blend counterparts. Numeric editor enums
# and unknown tokens are deliberately not inferred.
NAMED_PIP_BLEND_CANDIDATES = {
    "Normal": "normal", "Multiply": "multiply", "Screen": "screen", "Overlay": "overlay",
    "Darken": "darken", "Lighten": "lighten", "Linear Dodge": "linear_dodge",
    "Vivid Light": "vivid_light", "Color Dodge": "color_dodge", "Color Burn": "color_burn",
    "Hard Light": "hard_light", "Soft Light": "soft_light", "Difference": "difference",
    "Exclusion": "exclusion", "Hue": "hue", "Saturation": "saturation",
    "Color": "color", "Luminosity": "luminosity",
}


def _empty_pip_opacity_keys(raw):
    """Recognize the exact observed Filmora v3 empty scalar keyframe container."""
    if raw == "":
        return True
    if not isinstance(raw, str) or len(raw) > 65536:
        return False
    try:
        data = parse_json(raw)
    except (ValueError, OverflowError):
        return False
    return (isinstance(data, dict)
            and set(data) == {"Version", "ParameterType", "keyframeSets", "MD5"}
            and type(data["Version"]) is int and data["Version"] == 3
            and type(data["ParameterType"]) is int and data["ParameterType"] == 0
            and isinstance(data["keyframeSets"], list) and not data["keyframeSets"]
            and data["MD5"] == "d41d8cd98f00b204e9800998ecf8427e")


def native_pip_candidate(clip, *, numeric_zero_normal=False):
    """Narrow, named static PIP payload; candidate, not editor pixel parity."""
    from math import isfinite

    raw = clip.get("pipBuf")
    if not isinstance(raw, str) or not 1 <= len(raw) <= 65536:
        raise ValueError("PIP buffer must be bounded JSON")
    # Both private real WFPs consistently store UTF-8 byte length plus
    # one (the serialized buffer size, consistent with a NUL terminator).
    # Also accept exact-length synthetic/older metadata, not other deltas.
    size = len(raw.encode("utf-8"))
    if "pipBufSize" in clip and (type(clip["pipBufSize"]) is not int
                                 or clip["pipBufSize"] not in (size, size + 1)):
        raise ValueError("PIP buffer size differs from serialized bytes")
    data = parse_json(raw)
    if (not isinstance(data, dict)
            or set(data) - {"Algorithm", "BlendMode", "BlenderName", "Enable", "Opacity", "OpacityKeyFrame"}
            or data.get("Algorithm") != "Bilinear" or data.get("BlenderName") != "video/blender/simple-pip"
            or data.get("Enable") is not True or not _empty_pip_opacity_keys(data.get("OpacityKeyFrame", ""))):
        raise ValueError("Unmapped PIP settings, algorithm or opacity animation")
    blend = data.get("BlendMode")
    if type(blend) is int and blend == 0 and numeric_zero_normal is True:
        mode = "normal"
    elif isinstance(blend, str) and blend in NAMED_PIP_BLEND_CANDIDATES:
        mode = NAMED_PIP_BLEND_CANDIDATES[blend]
    else:
        raise ValueError("Unqualified numeric or unknown PIP blend token")
    opacity = data.get("Opacity")
    if type(opacity) not in (int, float) or not isfinite(opacity) or not 0 <= opacity <= 100:
        raise ValueError("Invalid static PIP opacity")
    return {"blend_mode": mode, "opacity": opacity / 100}


def geometry_evidence(clip, source_size, project_canvas, stream):
    # Report observed geometry tokens and possible fit ratios, not a mapping.
    import math
    import json
    from decimal import Decimal
    from hashlib import sha256

    def scalar(value):
        return type(value) in (bool, str, int, float) and (
            not isinstance(value, str) or len(value) <= 128) and (
            type(value) is not float or math.isfinite(value))

    def object_string(value):
        if not isinstance(value, str) or len(value) > 65536:
            raise ValueError("Invalid Filmora geometry JSON")
        result = parse_json(value)
        if not isinstance(result, dict):
            raise ValueError("Filmora geometry JSON needs an object")
        return result

    pip = {}
    if "pipBuf" in clip:
        source = object_string(clip["pipBuf"])
        known = {"Algorithm", "BlendMode", "BlenderName", "Enable", "Opacity"}
        pip = {k: v for k, v in source.items() if k in known and scalar(v)}
        pip["other_fields"] = sorted(set(source) - known)
        pip["opacity_keyframe_payload_present"] = bool(source.get("OpacityKeyFrame"))
        pip["opacity_keyframes_present"] = not _empty_pip_opacity_keys(source.get("OpacityKeyFrame", ""))
    pip_candidate = None
    if "pipBuf" in clip:
        try:
            pip_candidate = {"candidate": native_pip_candidate(clip), "status": "named-static-native-candidate"}
        except ValueError as exc:
            pip_candidate = {"candidate": None, "status": str(exc)}
    transforms = []
    crops = []
    chroma = []
    colors = []
    for chain in clip.get("effectChainList", []):
        for effect in chain.get("effectList", []):
            if chain.get("name") == "Color":
                from .filmora_color import ADJUST_ID, ANIMATED_PROFILE, color_candidate
                from .filmora_rgbcurve import RGB_ID, rgb_curve_candidate
                from .filmora_huecurve import HUE_ID, hue_curve_candidate
                if effect.get("id") == ADJUST_ID:
                    try:
                        color_status = {"candidate": color_candidate(effect, profile=ANIMATED_PROFILE),
                                        "status": "candidate"}
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        color_status = {"candidate": None, "status": str(exc)}
                elif effect.get("id") == RGB_ID:
                    try:
                        color_status = {"candidate": rgb_curve_candidate(effect), "status": "candidate"}
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        color_status = {"candidate": None, "status": str(exc)}
                elif effect.get("id") == HUE_ID:
                    try:
                        color_status = {"candidate": hue_curve_candidate(effect), "status": "candidate"}
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        color_status = {"candidate": None, "status": str(exc)}
                else:
                    color_status = {"candidate": None, "status": "unmapped-color-effect"}
                colors.append({"id": effect.get("id"), "display": effect.get("display"),
                               "enabled_flag": effect.get("enable"),
                               "payload_sha256": sha256(json.dumps(effect, sort_keys=True,
                                   separators=(",", ":"), allow_nan=False).encode()).hexdigest(),
                               "parameters": [{"name": r.get("name"), "type": r.get("fxParam", {}).get("paramType")}
                                              for r in effect.get("paramList", []) if isinstance(r, dict)],
                               "status": "color-render-mapping-unverified", "native_candidate": color_status})
            if effect.get("id") == CROP_ID:
                crops.append(crop_profile(effect))
            if effect.get("id") == "A7B7429B-0DDA-46C0-8574-6FD16233F896":
                from .filmora_chroma import PEDESTAL_PROFILE, chroma_candidate
                try:
                    candidate = {"candidate": chroma_candidate(effect), "status": "candidate"}
                except (ValueError, KeyError, TypeError, OverflowError) as exc:
                    candidate = {"candidate": None, "status": str(exc)}
                try:
                    pedestal_candidate = {"candidate": chroma_candidate(effect, profile=PEDESTAL_PROFILE),
                                          "status": "candidate"}
                except (ValueError, KeyError, TypeError, OverflowError) as exc:
                    pedestal_candidate = {"candidate": None, "status": str(exc)}
                chroma.append({"id": effect["id"], "parameters": [
                    {"name": row.get("name"), "raw_value": row.get("fxParam", {}).get("unValue")}
                    for row in effect.get("paramList", [])
                    if scalar(row.get("name")) and scalar(row.get("fxParam", {}).get("unValue"))],
                    "animated_parameters": [row.get("name") for row in effect.get("paramMapList", [])],
                    "status": "editor-key-distance-parity-unverified", "native_candidate": candidate,
                    "pedestal_candidate": pedestal_candidate})
            if effect.get("id") != "video/effect/transform":
                continue
            static = []
            for row in effect.get("paramList", []):
                name, value = row.get("name"), row.get("fxParam", {}).get("unValue")
                if isinstance(name, str) and len(name) <= 128 and scalar(value):
                    static.append({"name": name, "value": value})
            curves = []
            for row in effect.get("paramMapList", []):
                if len(curves) >= 256:
                    raise ValueError("Too many Filmora transform curves")
                parameter = row.get("keyFrame", {}).get("parameter")
                data = object_string(parameter)
                # Validate once with the strict parser; then preserve the original
                # decimal number tokens rather than round-tripping binary floats.
                precise = json.loads(parameter, parse_float=Decimal)
                keys = data.get("keyframeSets")
                if not isinstance(keys, list) or len(keys) > 4096:
                    raise ValueError("Invalid or oversized Filmora transform keyframes")
                allowed = {"_time", "_value", "Interpolation", "_leftDerivative", "_rightDerivative"}
                if any(not isinstance(k, dict) for k in keys):
                    raise ValueError("Invalid Filmora transform keyframe")
                curves.append({"name": row.get("name"), "version": data.get("Version"),
                               "parameter_type": data.get("ParameterType"),
                               "parameter_sha256": sha256(parameter.encode("utf-8")).hexdigest(),
                               "exact_numeric_keys": [{k: str(v) for k, v in key.items()
                                                       if k in allowed - {"Interpolation"}
                                                       and (type(v) is int or isinstance(v, Decimal))}
                                                      for key in precise["keyframeSets"]],
                               "keys": [{k: v for k, v in key.items() if k in allowed and scalar(v)}
                                        for key in keys],
                               "other_key_fields": sorted({k for key in keys for k in key if k not in allowed})})
            transforms.append({"static": static, "curves": curves})
    return {"coded_source_size": list(source_size), "root_project_canvas": list(project_canvas),
            "sample_aspect_ratio": stream.get("sample_aspect_ratio"),
            "display_rotation": [side.get("rotation") for side in stream.get("side_data_list", [])
                                 if "rotation" in side],
            "native_fit_candidates": {mode: [str(v) for v in fit_scales(source_size, project_canvas, mode)]
                                      for mode in ("contain", "cover", "stretch")},
            "pip": pip, "pip_candidate": pip_candidate, "transforms": transforms, "crop_pan_zoom": crops, "chroma_key": chroma, "color_effects": colors,
            "frame_interpolation_type": clip.get("frameInterpType"),
            "status": "raw-observation-not-qualified-editor-render-mapping"}

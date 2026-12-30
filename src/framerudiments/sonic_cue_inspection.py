"""Inspect source-clock artwork cues and optionally compare exported video PTS."""

from bisect import bisect_left
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from .asset_ipc import asset_directory, asset_file, asset_job
from .particle_timing import EPSILON
from .project import Project
from .sonic_pack_impact import PULSE_IMPACT_MODES
from .sonic_visualisers import SonicVisualiserLayer


def _landmarks(show, impact):
    if impact.trigger < impact.seconds:
        yield ("lead", "Lead", impact.trigger, None, True, None)
    yield ("impact", impact.anchor, impact.seconds, None, True, None)
    if impact.release_name is not None or (impact.clear_name is not None and impact.release < impact.rejoin):
        yield ("release", impact.release_name or "Recovery", impact.release, None, True, None)
    if impact.clear_name is not None:
        yield ("clear", impact.clear_name, impact.rejoin, None, True, None)
    if show.timing.locked_rejoin and impact.rejoin < show.timing.end:
        yield ("rejoin", "Grid rejoin", impact.rejoin, None, True, None)
    program = show.variants.get(impact.anchor, {}).get("program")
    if program is not None:
        end = show.timing.activation_end(impact)
        for role, prop, key, seconds, valid in program.landmarks(impact.seconds, end):
            yield (role, key.name if role == "style_start" else key.end_name, seconds, prop, valid, None)
    if impact.seconds in show.timing.pose_tracks:
        _, poses = show.timing.pose_tracks[impact.seconds]
        for pose in poses:
            yield ("pose_start", pose.cue, pose.seconds, "pulse_phase", True, pose)
            yield ("pose_lock", pose.end_cue, pose.end_seconds, "pulse_phase", True, pose)


def _pose_observation(show, layer, ctx, impact, key, role, candidates):
    """The mark is landed only when the active renderer actually uses this pose."""
    for item in candidates:
        if (item["impact_source_seconds"] != impact.seconds or item["pulse_pose_cue"] != key.cue
                or item["pulse_pose_source_seconds"] != key.seconds
                or item["pulse_pose_end_source_seconds"] != key.end_seconds
                or (role == "pose_lock" and not item["pulse_pose_locked"])
                or item["phase"] in ("clear", "rejoin")):
            continue
        rendered = show.style_at(ctx, item, layer.palette, layer.seed)
        if rendered["mode"] in PULSE_IMPACT_MODES:
            return dict(look=rendered["mode"], pulse_phase=item["pulse_phase"],
                        render_pulse_phase=item["render_pulse_phase"],
                        pose_progress=item["pulse_pose_progress"], pose_locked=item["pulse_pose_locked"])
    return None


def _inspect_layer(project, layer, cycle):
    show = layer.show_effect
    timing = show.timing
    rows = []
    cache = {}

    def sample(frame):
        if frame not in cache:
            ctx = SimpleNamespace(frame=frame, source_seconds=project.source_time(frame),
                                  beat=project.continuous_beat(frame), output_seconds=frame / project.fps)
            pose = show.timing_at(ctx)
            style = show.style_at(ctx, pose, layer.palette, layer.seed)
            cache[frame] = (ctx, pose, style)
        return cache[frame]

    for impact in timing.impacts:
        for role, cue, expected, prop, valid, pose_key in _landmarks(show, impact):
            row = dict(kind=role, cue=cue, anchor=impact.anchor, anchor_source=impact.source,
                       anchor_source_seconds=impact.anchor_seconds,
                       impact_source_seconds=impact.seconds, target_source_seconds=expected, frame=None)
            if prop is not None:
                row["property"] = prop
            if pose_key is not None:
                row["pulse_pose"] = dict(start_cue=pose_key.cue, end_cue=pose_key.end_cue,
                                         target_phase=pose_key.target, direction=pose_key.direction,
                                         extra_turns=pose_key.turns, signed_travel=pose_key.delta)
            frame = timing.frame_at(expected, cycle)
            if not valid:
                row["status"] = "outside_activation"
            elif (not timing.start-EPSILON <= expected < timing.end or not 0 <= frame < project.frame_count
                  or timing.cycle_at(frame) != cycle or project.source_time(frame) + EPSILON < expected):
                row["status"] = "outside_cycle"
            else:
                ctx, pose, style = sample(frame)
                actual_phase = pose["phase"] if pose is not None else None
                row.update(frame=frame, output_seconds=ctx.output_seconds, sampled_source_seconds=ctx.source_seconds,
                           sampling_error_ms=round(1000*(ctx.source_seconds - expected), 6),
                           observed_phase=actual_phase, observed_anchor=pose["anchor"] if pose is not None else None,
                           look=style["mode"])
                candidates = [] if pose is None else [pose]
                if pose is not None and pose.get("handoff"):
                    candidates.append(pose["handoff"]["incoming"])
                if pose_key is not None:
                    observed = _pose_observation(show, layer, ctx, impact, pose_key, role, candidates)
                    landed = observed is not None
                    if landed:
                        row.update(observed)
                elif prop is None:
                    landed = any(item["impact_source_seconds"] == impact.seconds and item["phase"] == role
                                 for item in candidates)
                else:
                    observed = style["style_cues"].get(prop, {})
                    start = role == "style_start"
                    field = "source_seconds" if start else "end_source_seconds"
                    label = "name" if start else "end_cue"
                    landed = (pose is not None and pose["impact_source_seconds"] == impact.seconds
                              and observed.get(field) == expected and observed.get(label) == cue
                              and (start or observed.get("progress") == 1.))
                    if landed:
                        row["progress"] = observed["progress"]
                        row["value"] = style["palette"] if prop == "palette" else style["controls"][prop]
                row["status"] = "landed" if landed else "superseded"
            rows.append(row)

    rows.sort(key=lambda r: (r["target_source_seconds"], r["impact_source_seconds"], r["kind"], r.get("property", "")))
    result = dict(id=layer.id, mode=layer.mode, marks=rows)
    if "cue_peak_guards" in timing.evidence:
        result["guarded_peak_impacts"] = [
            dict(peak, would_sample_frame=timing.frame_at(peak["impact_source_seconds"], cycle))
            for peak in timing.guarded_peaks
        ]
    return result


def _attach_video_clock(report, video, video_sha256, ffprobe):
    from .io import sha256
    from .video_adapters import VideoInput

    # Reuse the adapter that indexes decoded presentation order, rather than
    # multiplying one nominal container frame rate by the frame number.
    spec = VideoInput.open(video, sha256=video_sha256 or sha256(video), ffprobe=ffprobe)
    times = spec.timestamps
    fps = report["fps"]
    shared = min(len(times), report["frame_count"])
    first_difference = None
    for i in range(shared):
        delta = times[i] - Fraction(i, fps)
        if delta:
            first_difference = dict(frame=i, delta_seconds=str(delta))
            break
    exact = len(times) == report["frame_count"] and first_difference is None
    report["exported_video"] = dict(
        sha256=spec.sha256, frames=len(times), expected_frames=report["frame_count"],
        time_base=str(spec.time_base), first_pts=spec.pts[0], stream_index=spec.stream_index,
        size=[spec.width, spec.height], nominal_rate=str(spec.nominal_rate), is_vfr=spec.is_vfr,
        exact_frame_grid=exact, first_timestamp_difference=first_difference,
        comparison="relative presentation times from first decoded PTS; no artwork or audio identity check",
    )

    def sample(index):
        return dict(frame=index, pts=spec.pts[index], time_seconds=float(times[index]), exact_time=str(times[index]))

    for layer in report["layers"]:
        for row in layer["marks"]:
            i = row["frame"]
            if i is None:
                continue
            expected = Fraction(i, fps)
            ceil_index = bisect_left(times, expected)
            result = dict(expected_time=str(expected),
                          at_or_after=sample(ceil_index) if ceil_index < len(times) else None,
                          at_planned_index=None, delta_ms=None, exact_delta_seconds=None, status="missing")
            if i < len(times):
                delta = times[i] - expected
                result.update(at_planned_index=sample(i), delta_ms=round(float(1000*delta), 6),
                              exact_delta_seconds=str(delta),
                              status="late" if delta > 0 else "early" if delta < 0 else "exact")
            row["exported_video"] = result
    return spec


@asset_job("cue-stills")
def _write_cue_stills(report, spec, folder, names, ffmpeg):
    from .io import sha256
    from .preview_stream_profile import temporary_preflight

    if not report["exported_video"]["exact_frame_grid"]:
        raise ValueError("Cue stills require an exported video matching the native frame grid")
    by_frame, selected = {}, set()
    for layer in report["layers"]:
        for row in layer["marks"]:
            if row["cue"] not in names or row["status"] != "landed":
                continue
            selected.add(row["cue"])
            marker = dict(cue=row["cue"], layer=layer["id"], kind=row["kind"],
                          target_source_seconds=row["target_source_seconds"])
            if "property" in row:
                marker["property"] = row["property"]
            if "pulse_pose" in row:
                marker.update(pulse_pose=row["pulse_pose"], render_pulse_phase=row["render_pulse_phase"],
                              pose_locked=row["pose_locked"])
            by_frame.setdefault(row["frame"], []).append(marker)
    missing = sorted(set(names) - selected)
    if missing:
        raise ValueError(f"No landed cue frames for: {', '.join(missing)}")

    folder = Path(folder)
    if folder.exists() or folder.is_symlink():
        raise ValueError("Cue stills directory already exists")
    temporary_preflight(folder.parent)
    folder.mkdir()
    owned = []
    frames = []
    try:
        for frame, markers in sorted(by_frame.items()):
            image = spec.read(frame, ffmpeg=ffmpeg)
            file = folder / f"frame-{frame:06d}.png"
            with file.open("xb") as fp:
                owned.append(file)
                image.save(fp, format="PNG")
            exact_time = (spec.pts[frame] - spec.pts[0]) * spec.time_base
            frames.append(dict(frame=frame, pts=spec.pts[frame], exact_time=str(exact_time),
                               file=file.name, sha256=sha256(file), markers=markers))
        index = dict(schema="framerudiments.artwork-cue-stills.v1", video_sha256=spec.sha256,
                     time_base=str(spec.time_base), cycle=report["cycle"], frames=frames)
        path = folder / "stills.json"
        write_artwork_cues(path, index, _publish=False)
        owned.append(path)
    except BaseException:
        for path in reversed(owned):
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    asset_directory(folder)
    return index


def inspect_artwork_cues(path, *, cycle=1, layer_id=None, video=None, video_sha256=None, ffprobe=None,
                         cue_stills=None, cue_names=(), ffmpeg=None):
    if cue_stills is None and (cue_names or ffmpeg is not None):
        raise ValueError("Cue selection and ffmpeg overrides require --cue-stills")
    if cue_stills is not None:
        if video is None:
            raise ValueError("--cue-stills requires --video")
        if not isinstance(cue_names, (tuple, list)) or not cue_names or any(
            not isinstance(name, str) or not name.strip() for name in cue_names
        ):
            raise ValueError("--cue-stills requires at least one exact --cue name")
    if video is None and (video_sha256 is not None or ffprobe is not None):
        raise ValueError("Video SHA-256 and ffprobe overrides require --video")
    project = Project.load(path)
    if type(cycle) is not int or not 1 <= cycle <= project.repeats:
        raise ValueError(f"Artwork cue cycle must be in 1..{project.repeats}")
    results = []
    for cfg in project.data.get("layers", []):
        if cfg.get("type") != "sonic-visualiser" or (layer_id is not None and cfg.get("id") != layer_id):
            continue
        if "impact_timing" not in cfg.get("show_effect", {}):
            continue
        layer = SonicVisualiserLayer(project, cfg)
        try:
            results.append(_inspect_layer(project, layer, cycle - 1))
        finally:
            layer.close()
    if not results:
        raise ValueError("No artwork layer with impact_timing matches this inspection")
    project.verify_inputs()
    report = dict(schema="framerudiments.artwork-cue-inspection.v1", cycle=cycle, repeats=project.repeats,
                  fps=project.fps, frame_count=project.frame_count, layers=results,
                  scope="native output-frame sampling; no pixel rendering or shutter averaging")
    if video is not None:
        spec = _attach_video_clock(report, video, video_sha256, ffprobe)
        if cue_stills is not None:
            report["cue_stills"] = _write_cue_stills(report, spec, cue_stills, cue_names, ffmpeg)
    return report


def write_artwork_cues(path, document, *, _publish=True):
    import json

    path = Path(path)
    payload = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    handle = path.open("x", encoding="utf-8")
    try:
        with handle:
            handle.write(payload)
    except BaseException:
        path.unlink(missing_ok=True)
        raise

    if _publish:
        asset_file(path, kind="data")

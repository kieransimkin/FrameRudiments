"""Inspect source-clock artwork cue landing without rendering video or pixels."""

from types import SimpleNamespace

from .particle_timing import EPSILON
from .project import Project
from .sonic_visualisers import SonicVisualiserLayer


def _landmarks(show, impact):
    if impact.trigger < impact.seconds:
        yield ("lead", "Lead", impact.trigger, None, True)
    yield ("impact", impact.anchor, impact.seconds, None, True)
    if impact.release_name is not None or (impact.clear_name is not None and impact.release < impact.rejoin):
        yield ("release", impact.release_name or "Recovery", impact.release, None, True)
    if impact.clear_name is not None:
        yield ("clear", impact.clear_name, impact.rejoin, None, True)
    if show.timing.locked_rejoin and impact.rejoin < show.timing.end:
        yield ("rejoin", "Grid rejoin", impact.rejoin, None, True)
    program = show.variants.get(impact.anchor, {}).get("program")
    if program is not None:
        end = show.timing.activation_end(impact)
        for role, prop, key, seconds, valid in program.landmarks(impact.seconds, end):
            yield (role, key.name if role == "style_start" else key.end_name, seconds, prop, valid)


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
        for role, cue, expected, prop, valid in _landmarks(show, impact):
            row = dict(kind=role, cue=cue, anchor=impact.anchor, anchor_source_seconds=impact.anchor_seconds,
                       impact_source_seconds=impact.seconds, target_source_seconds=expected, frame=None)
            if prop is not None:
                row["property"] = prop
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
                if prop is None:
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
    return dict(id=layer.id, mode=layer.mode, marks=rows)


def inspect_artwork_cues(path, *, cycle=1, layer_id=None):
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
    return dict(schema="framerudiments.artwork-cue-inspection.v1", cycle=cycle, repeats=project.repeats,
                fps=project.fps, frame_count=project.frame_count, layers=results,
                scope="native output-frame sampling; no pixel rendering or shutter averaging")


def write_artwork_cues(path, document):
    import json
    from pathlib import Path

    path = Path(path)
    payload = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    handle = path.open("x", encoding="utf-8")
    try:
        with handle:
            handle.write(payload)
    except BaseException:
        path.unlink(missing_ok=True)
        raise

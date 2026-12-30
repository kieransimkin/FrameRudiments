"""Make a non-destructive score/tab project from a timed MIDI export."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path

from .compositor import Compositor
from .io import read_json, sha256
from .midi_notes import import_midi_notes
from .project import Project


def _check_stemlab_report(project, midi, midi_sha, path):
    path = Path(path).resolve()
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("StemLab MIDI report exceeds its byte budget")
    expected = sha256(path)
    report = read_json(path)
    if not isinstance(report, dict) or (
        report.get("schema") != "stemlab.midi-analysis.v1"
        or report.get("source_sha256") != project.audio_ref["sha256"]
    ):
        raise ValueError("StemLab MIDI analysis must name the project's exact master audio")
    matches = []
    for entry in report.get("analyses", ()):
        if isinstance(entry, dict) and entry.get("status") == "completed":
            file = entry.get("files", {}).get("midi")
            if isinstance(file, str):
                artifact = (path.parent / file).resolve()
                if artifact == midi and artifact.is_relative_to(path.parent):
                    matches.append(entry)
    if len(matches) != 1 or sha256(path) != expected:
        raise ValueError("Expected one completed matching MIDI export in the unchanged StemLab report")
    manifest = path.parent / "manifest.json"
    if manifest.is_file():
        if manifest.stat().st_size > 8 * 1024 * 1024:
            raise ValueError("StemLab MIDI manifest exceeds its byte budget")
        files = read_json(manifest).get("files")
        if not isinstance(files, list):
            raise ValueError("Invalid StemLab MIDI manifest file list")
        for artifact, digest in ((path, expected), (midi, midi_sha)):
            relative = artifact.relative_to(path.parent).as_posix()
            rows = [row for row in files if isinstance(row, dict) and row.get("path") == relative]
            if (
                len(rows) != 1
                or rows[0].get("sha256") != digest
                or rows[0].get("bytes") != artifact.stat().st_size
            ):
                raise ValueError(f"StemLab manifest does not match {relative}")
    return expected


def generate_midi_views(
    project_path,
    midi,
    output,
    *,
    view="both",
    offset_seconds=None,
    tracks=None,
    tab_tracks=None,
    tuning=None,
    capo=0,
    fret_count=24,
    max_fret_span=5,
    clef="grand",
    spelling="sharps",
    stemlab_report=None,
):
    if view not in ("both", "stave", "tab"):
        raise ValueError("Generated MIDI view must be both, stave or tab")
    project = Project.load(project_path)
    midi, output = Path(midi).resolve(), Path(output).resolve()
    if output.parent != project.base:
        raise ValueError(
            "Save the generated view project beside the source project to keep relative assets valid"
        )
    note_path = output.with_suffix(".midi-notes.json")
    if output.exists() or note_path.exists():
        raise FileExistsError("Choose an unused output project and MIDI note filename")
    if not project.font_ref:
        raise ValueError("Generated staff and fret labels need the project's pinned font")
    if offset_seconds is None:
        if project.repeats != 1:
            raise ValueError("A repeated programme needs an explicit offset and a MIDI take of all repeats")
        offset_seconds = -project.start_sample / project.sample_rate
    midi_sha = sha256(midi)
    report_sha = _check_stemlab_report(project, midi, midi_sha, stemlab_report) if stemlab_report else None
    take = import_midi_notes(project, {"path": str(midi), "sha256": midi_sha}, offset_seconds=offset_seconds)
    if report_sha:
        from .note_timeline import NoteTimeline

        data = take.data
        data["provenance"]["stemlab_report_sha256"] = report_sha
        take = NoteTimeline(project, data)
    file = take.write(note_path)
    created_output = False
    try:
        data = deepcopy(project.authored_data)
        original = data.setdefault("layers", [])
        # Keep existing project instructions, soundtrack, and compositing; overlay a pin-verified view.
        common = dict(
            type="notes",
            file={**file, "path": note_path.name},
            channels=[channel for channel in range(1, 17) if channel != 10],
            labels=True,
        )
        w, h = project.width, project.height
        existing = {layer.get("id") for layer in original}
        new_ids = set()
        for kind, top, bottom in (
            [("midi-stave", 0, h // 2), ("midi-tab", h // 2, h)]
            if view == "both"
            else [("midi-" + view, 0, h)]
        ):
            selected = tab_tracks if kind == "midi-tab" and tab_tracks else tracks
            unique = kind
            i = 1
            while unique in existing:
                i += 1
                unique = f"{kind}-{i}"
            settings = (
                {"stave": {"clef": clef, "spelling": spelling}}
                if kind == "midi-stave"
                else {
                    "fretboard": {
                        "capo": capo,
                        "fret_count": fret_count,
                        "max_fret_span": max_fret_span,
                        **({"tuning": tuning} if tuning is not None else {}),
                    }
                }
            )
            original.append(
                dict(
                    id=unique,
                    view=kind,
                    bounds=[0, top, w, bottom],
                    **common,
                    **settings,
                    **({"tracks": selected} if selected else {}),
                )
            )
            existing.add(unique)
            new_ids.add(unique)
        prepared = Project(data, project.base)
        with closing(Compositor(prepared, layer_cache=False)) as owner:
            evidence = [layer.evidence for layer in owner.layers if layer.id in new_ids]
            prepared.verify_inputs()
        # Exclusive publication: existing project or take files are never replaced.
        with output.open("x", encoding="utf-8") as handle:
            created_output = True
            handle.write(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        return dict(
            status="generated",
            project=str(output),
            file=file,
            offset_seconds=offset_seconds,
            stemlab_report_sha256=report_sha,
            note_layers=evidence,
            replay_device_activity=False,
        )
    except BaseException:
        if created_output:
            output.unlink(missing_ok=True)
        note_path.unlink(missing_ok=True)
        raise

"""Inventory local ISF files and preflight supported generators, filters and transitions without GL."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .isf_metadata import AUDIO_TYPES, _metadata, check_input_count, event_names, extra_image_names, shader_inputs
from .isf_legacy_profiles import CITY_FRAGMENT_SHA256, CITY_VERTEX_PROFILE, CITY_VERTEX_SHA256, city_vertex
from .isf_vertex import vertex_profile

LIMIT = 512


def inspect_bank(root, *, size=(512, 512)):
    from .sonic_isf import MAX_BYTES, _working_texture_bytes, compile_fragment, micro_pass_sizes, plans

    # Reject an invalid probe even for an empty bank.
    plans({"pass_plan": [{}]}, size)

    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("ISF catalogue needs a local directory")
    files = []
    for path in root.rglob("*"):
        if path.suffix.lower() in {".fs", ".isf", ".frag"}:
            files.append(path)
            if len(files) > LIMIT:
                raise ValueError("Scan one shader collection at a time (maximum 512 files)")
    files.sort()
    rows = []
    for path in files:
        row = {"file": path.relative_to(root).as_posix()}
        try:
            if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                raise ValueError("Not a regular file within the collection")
            with path.open("rb") as source:
                raw = source.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("File exceeds the execution subset's 64 KiB cap")
            row["sha256"] = sha256(raw).hexdigest()
            metadata = _metadata(raw, report_invalid_defaults=True)
            inputs = metadata["inputs"]
            audio = [c for c in inputs if c["type"] in AUDIO_TYPES]
            counts = check_input_count(inputs, metadata["imports"])
            if any(c["type"] == "audioFFT" and c.get("maximum_samples", 512) > 1024 for c in audio):
                raise ValueError("audioFFT textures cannot exceed 1024 bins")
            targets = [p["target"] for p in metadata["pass_plan"] if "target" in p]
            companion = None
            sibling = path.with_suffix(".vs")
            # A companion is required when present, never silently ignored for a count.
            if row["sha256"] == CITY_FRAGMENT_SHA256:
                if sibling.is_symlink() or not sibling.is_file() or not sibling.resolve().is_relative_to(root):
                    raise ValueError("City Lights requires its pinned sibling vertex file")
                with sibling.open("rb") as stream:
                    city_vertex(stream.read(MAX_BYTES + 1))
                companion = dict(file=sibling.relative_to(root).as_posix(),
                                 profile=CITY_VERTEX_PROFILE, sha256=CITY_VERTEX_SHA256)
            elif sibling.exists() or sibling.is_symlink():
                if (
                    sibling.is_symlink()
                    or not sibling.is_file()
                    or not sibling.resolve().is_relative_to(root)
                ):
                    raise ValueError("ISF vertex companion is not a regular file in the collection")
                companion = dict(file=sibling.relative_to(root).as_posix(), **vertex_profile(sibling))
            _, control_flow = compile_fragment(
                raw, shader_inputs(metadata), targets, vertex=companion["profile"] if companion else None,
                pass_count=len(metadata["pass_plan"]), micro_passes=micro_pass_sizes(metadata["pass_plan"]),
            )
            layout = plans(metadata, size, pass_reads=control_flow["pass_reads"])
            row.update(
                status="reviewed-profile-match" if "legacy_profile" in control_flow else "static-subset-match",
                description=metadata.get("description", ""),
                credit=metadata.get("credit", ""),
                isf_version=metadata["isf_version"],
                isf_version_declared=metadata["isf_version_declared"],
                keywords=metadata.get("keywords", []),
                passes=metadata["passes"],
                input_counts=dict(counts, sampler_slots=counts["input_samplers"] + len(targets)),
                pass_layout=layout,
                working_texture_bytes=_working_texture_bytes(layout, size, 0),
                proved_pass_reads=control_flow["pass_reads"],
                kind=metadata["kind"],
                vertex_companion=companion,
                needs_input_image=metadata["kind"] == "filter",
                named_image_inputs=extra_image_names(inputs),
                legacy_image_rects=control_flow["image_rects"],
                event_inputs=event_names(inputs),
                imported_texture_hints=metadata["imports"],
                needs_transition=metadata["kind"] == "transition",
                requires_date_start_utc=control_flow["requires_date_start_utc"],
                persistent=any(p.get("persistent") for p in metadata["pass_plan"]),
                control_flow={
                    key: control_flow[key]
                    for key in (
                        "branches",
                        "loops",
                        "control_loops",
                        "bounded_float_loops",
                        "zero_witnesses", "counted_witnesses",
                        "exhaustive_choice_chains",
                        "choice_dispatch_helpers",
                        "inlined_image_reads", "discarded_image_reads",
                        "unevaluated_initializers",
                        "palette_cells",
                        "pass_budget_chains",
                        "whole_source_steps",
                        "whole_source_calls",
                        "whole_source_expression_tokens",
                        "helpers",
                        "overloaded_helpers", "overload_forwards",
                        "global_aliases",
                        "helper_depth",
                        "deferred_locals",
                        "component_initializers",
                        "literal_indices",
                        "counted_indices",
                        "array_elements",
                        "constant_array_elements",
                        "clamped_indices",
                        "numeric_aliases",
                        "desktop_guards",
                        "short_arms",
                        "return_sites",
                        "break_sites",
                        "continue_sites",
                        "empty_statements",
                        "local_precision_qualifiers",
                        "feedback_snapshots",
                        "legacy_helpers",
                        "legacy_coord_reads",
                        "scoped_value_bindings",
                        "expanded_steps",
                        "source_tokens",
                        "expanded_expression_tokens",
                        "policy", "record_types", "legacy_profile",
                    ) if key in control_flow
                },
                requires_controls=[
                    c["name"]
                    for c in inputs
                    if c["type"] not in {"image", "event", *AUDIO_TYPES}
                    and "default" not in c
                    and not (metadata["kind"] == "transition" and c["name"] == "progress")
                ],
            )
            if metadata.get("legacy_blank_description"):
                row["legacy_blank_description"] = True
            if "legacy_radial_size" in metadata:
                row["legacy_radial_size"] = metadata["legacy_radial_size"]
            for form in ("product_macros", "sorting_macros", "grid_gathers", "packed_glyphs", "packed_glyph_clock", "truchet_tiles", "early_pass_return", "micro_pass_work", "bounded_histogram_window",
                         "vector_lattice_helpers", "folded_lattice_opacity", "cmyk_vectorized_inks", "circle_trail_first_hit"):
                if form in control_flow:
                    row["control_flow"][form] = control_flow[form]
            invalid_defaults = {
                c["name"]: dict(authored=c["invalid_default"], minimum=c["minimum"], maximum=c["maximum"])
                for c in inputs if "invalid_default" in c
            }
            if invalid_defaults:
                row["invalid_defaults"] = invalid_defaults
        except (ValueError, OSError) as exc:
            row.update(status="not-supported", reason=str(exc))
        rows.append(row)
    return {
        "schema": "framerudiments.isf-catalogue.v1",
        "scope": "static-review-only; never executes; uses maximum pass-size controls; bound frame textures excluded",
        "probe_size": size,
        "total": len(rows),
        "matches": sum(row["status"] in {"static-subset-match", "reviewed-profile-match"} for row in rows),
        "guarded_matches": sum(row["status"] == "static-subset-match" for row in rows),
        "reviewed_profile_matches": sum(row["status"] == "reviewed-profile-match" for row in rows),
        "files": rows,
    }


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--size", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"), default=(512, 512))
    args = parser.parse_args()
    try:
        report = inspect_bank(args.directory, size=tuple(args.size))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cli()

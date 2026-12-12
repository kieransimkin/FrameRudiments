"""Verify source/module version agreement and required release archive contents.

Uses only the standard library; never imports the renderer or downloads models.
Run from a checkout with --dist dist before publishing wheel and source archives.
"""
from __future__ import annotations

import argparse
import ast
import email
from pathlib import Path, PurePosixPath
import tarfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_SOURCE = (
    "src/framerudiments/alcohol_fire.py", "tests/test_alcohol_fire.py",
    "scripts/render_alcohol_fire_demo.py", "docs/alcohol-fire.md",
    "docs/media/alcohol-fire.png", "docs/media/alcohol-fire.mp4",
    "docs/media/alcohol-fire-evidence.json",
    "docs/subpixel-motion.md", "docs/media/subpixel-meteor.png", "docs/media/subpixel-meteor.mp4",
    "tests/test_subpixel_transforms.py", "tests/test_meteor_reveal.py",
    "tests/test_recording_fractional_motion.py", "integration/qualify_subpixel_rain.py",
    "src/framerudiments/resume.py", "tests/test_resume_seek.py",
    "src/framerudiments/material_controls.py", "src/framerudiments/material_modulation.py",
    "tests/test_material_modulation.py", "integration/test_material_modulation_gpu.py",
    "scripts/render_material_modulation_demo.py", "docs/material-modulation.md",
    "docs/media/material-modulation.png", "docs/media/material-modulation.mp4",
    "docs/media/material-modulation-transcript.md",
    "src/framerudiments/water_modulation.py", "tests/test_water_modulation.py",
    "integration/test_hydro_weather_gpu.py", "scripts/render_water_modulation_demo.py",
    "docs/water-and-rain.md", "docs/media/water-modulation.png", "docs/media/water-modulation.mp4",
    "docs/media/water-modulation-transcript.md",
    "tests/fixtures/weather-reference.json", "tests/test_weather_simulation.py",
    "integration/test_weather_gpu.py", "scripts/render_weather_demo.py", "docs/weather.md",
    "docs/media/weather.png", "docs/media/weather.mp4", "docs/media/weather-evidence.json",
    "docs/media/weather-browser-native.png",
    "pyproject.toml", "MANIFEST.in", "analysis-releases.json", "RELEASE_NOTES.md",
    "examples/gl_transitions_demo.py", "docs/bundled-gl-transitions.md",
    "docs/media/gl-transitions-midpoint.png", "docs/media/gl-transitions-60fps.mp4",
    "src/framerudiments/gl_transition_shaders/circular-reveal.glsl",
    "src/framerudiments/gl_transition_shaders/ripple-wipe.glsl",
    "examples/isf-tint.fs", "examples/isf-audio-prism.fs",
    "examples/word_indicator_gap_comparison.py", "docs/word-indicator-gaps.md",
    "docs/media/word-indicator-gaps.png", "docs/media/word-indicator-gaps.mp4",
    "docs/media/word-indicator-gaps.json",
    "scripts/Run-PresetBehaviourAnalysis.ps1", "scripts/Run-FullPresetAnalysis.ps1",
    "scripts/install_analysis_releases.py", "scripts/ensure_projectm_runtime.py",
    "scripts/preset_behaviour_pipeline.py", "scripts/check_release_packages.py",
    "integration/qualify_effect_graph_m8_9.py", "integration/benchmark_effect_graph_m8_9_gpu.py",
    "integration/benchmark_effect_graph_m8_9_precision.py", "integration/benchmark_effect_graph_m8_9_resources.py",
    "integration/qualify_graph_authoring_m10_2.py", "integration/butterchurn_cleanup.test.mjs",
    "integration/qualify_graph_controls_m10_3.py", "authoring/integration/graphControlsRoundtrip.ts",
    "authoring/src/graphControls.ts", "authoring/src/GraphParameterEditor.tsx",
    "integration/qualify_graph_preview_m10_4.py", "authoring/integration/graphPreviewRoundtrip.ts",
    "authoring/src/graphPreview.ts", "authoring/src/NativeFramePreview.tsx",
    "authoring/src/native-frame-preview.css",
    "integration/qualify_authoring_roundtrip_m10_5.py", "integration/fixtures/authoring_roundtrip_m10_5.json",
    "authoring/integration/authoringRoundtrip.ts", "authoring/src/authoringHistory.ts",
    "authoring/src/authoringExport.ts",
    "integration/qualify_midi_controls_m15.py", "integration/qualify_osc_controls_m15.py",
    "tests/test_midi_controls_m15.py", "docs/midi-controls-m15.md",
    "integration/qualify_note_suite.py", "integration/export_note_score.mjs",
    "integration/fixtures/note-suite-score/layout.json", "integration/fixtures/note-suite-score/page-1.png",
    "integration/fixtures/note-suite-score/page-2.png", "integration/fixtures/note-suite-score/NOTICE.md",
    "tests/test_note_arrangement.py", "tests/test_note_suite.py", "docs/note-suite.md",
    "tests/test_note_practice.py", "docs/note-practice.md",
    "tests/test_note_generated.py", "docs/midi-generated-score.md",
    "integration/qualify_spatial_score.py", "tests/test_note_spatial.py", "docs/note-spatial-score.md",
    "integration/qualify_instrument_views.py", "tests/test_note_instrument.py", "docs/note-instruments-3d.md",
    "integration/qualify_kinetic_instrument.py", "tests/test_note_kinetic.py", "docs/note-kinetic-instrument.md",
    "integration/qualify_harmonic_lattice.py", "tests/test_note_harmony.py", "docs/note-harmonic-lattice.md",
    "integration/qualify_photo_fretboard.py", "tests/test_note_photo_fretboard.py", "docs/note-photo-fretboard.md",
    "integration/qualify_voice_ribbons.py", "tests/test_note_voice_ribbons.py", "docs/note-voice-ribbons.md",
    "integration/qualify_groove_microscope.py", "tests/test_note_groove.py", "docs/note-groove-microscope.md",
    "integration/qualify_stage_surfaces.py", "tests/test_stage_surfaces.py", "docs/stage-surfaces.md",
    "tests/test_isf_helpers.py", "tests/test_isf_definite_assignment.py", "tests/test_isf_compatibility.py",
    "integration/qualify_isf_transitions.py", "tests/test_isf_transitions.py", "docs/isf-transitions.md",
    "examples/isf-transitions/amber-zoom.fs", "examples/isf-transitions/crossfade.fs", "examples/isf-transitions/diagonal-shutter.fs",
    "examples/isf-transitions/prism-iris.fs", "examples/isf-transitions/echo-ribbons.fs",
    "tests/test_isf_work_budgets.py", "tests/test_isf_imports.py", "examples/isf-filters/texture-ink.fs",
    "tests/test_isf_named_images.py", "examples/isf-filters/mask-afterglow.fs",
    "tests/test_isf_vector_flow.py", "tests/test_isf_branch_flow.py", "tests/test_isf_pass_sizes.py", "examples/isf-filters/feedback-prism.fs",
    "integration/qualify_isf_filters.py", "tests/test_isf_image_filters.py", "docs/isf-filters.md",
    "examples/isf-filters/footage-afterimage.fs", "examples/isf-filters/image-pass.fs",
    "examples/isf-filters/utc-beacon.fs", "examples/isf-filters/histogram-lantern.fs",
    "examples/isf-filters/duotone-ember.fs", "examples/isf-filters/amber-repeater.fs",
    "examples/isf-filters/ink-register-lookaround.fs", "integration/qualify_isf_bank.py", "tests/test_isf_feedback_bank.py", "tests/test_isf_bounded_controls.py",
    "examples/isf-feedback/spectral-beacon.fs", "examples/isf-feedback/neon-breadcrumbs.fs", "examples/isf-bank/tile-current.fs", "examples/isf-bank/glyph-telemetry.fs", "examples/isf-bank/harmonic-beads.fs", "examples/isf-feedback/constellation-memory.fs",
    "examples/isf-bank/ceramic-chladni.fs", "examples/isf-feedback/afterglow-orbit.fs",
    "integration/qualify_isf_legacy.py", "tests/test_isf_legacy_profiles.py",
    "integration/qualify_isf_audio.py", "tests/test_sonic_isf.py", "docs/isf-audio.md",
    "integration/qualify_song_echo.py", "tests/test_sonic_echo_map.py", "docs/song-echo-map.md",
    "integration/qualify_motion_paint.py", "tests/test_sonic_motion_paint.py", "docs/motion-paint.md",
    "integration/qualify_living_ink.py", "tests/test_sonic_living_ink.py", "docs/living-ink.md",
    "integration/qualify_phosphor_scope.py", "tests/test_sonic_scope.py", "docs/phosphor-scope.md",
    "integration/qualify_release_visuals.py", "tests/test_release_visuals_gallery.py", "docs/release-visuals.md",
    "integration/qualify_club_lens.py", "tests/test_sonic_club_lens.py", "docs/club-lens.md",
    "integration/qualify_circuit_atlas.py", "tests/test_sonic_circuit.py", "docs/circuit-atlas.md",
    "integration/qualify_infinity_shutters.py", "tests/test_sonic_shutters.py", "docs/infinity-shutters.md",
    "integration/qualify_pressure_emblem.py", "tests/test_sonic_pressure.py", "docs/pressure-emblem.md",
    "integration/qualify_spectral_fingerprints.py", "tests/test_sonic_fingerprint.py", "docs/spectral-fingerprints.md",
    "integration/qualify_peak_phase_compass.py", "tests/test_sonic_peak_phase.py", "docs/peak-phase-compass.md",
    "integration/qualify_energy_map.py", "tests/test_sonic_energy_map.py", "docs/section-energy-map.md",
    "integration/qualify_stem_conversation.py", "tests/test_sonic_conversation.py", "docs/stem-conversation.md",
    "integration/qualify_mix_visualisers.py", "tests/test_sonic_mix.py", "docs/sonic-mix-visualisers.md",
    "integration/qualify_beat_droplets.py", "tests/test_sonic_drop_timing.py", "docs/beat-synced-droplets.md",
    "integration/qualify_fluid_visualisers.py", "tests/test_sonic_fluids.py", "docs/sonic-fluid-visualisers.md",
    "integration/qualify_sonic_visualisers.py", "tests/test_sonic_visualisers.py", "docs/sonic-visualisers.md",
    "integration/qualify_motif_map.py", "tests/test_note_motif.py", "docs/note-motif-map.md",
    "docs/media/arrangement-overview-native.png", "docs/media/score-native.png",
    "integration/qualify_note_visualisers.py", "tests/test_note_visualisers.py", "tests/test_note_preview.py",
    "tests/test_preview_adaptive_stream.py",
    "docs/note-visualisers.md", "docs/note-visualiser-research.md", "docs/media/note-visualisers-native.png",
    "integration/qualify_layer_cache.py", "docs/layer-frame-cache.md", "docs/media/layer-cache-native.png",
    "tests/test_layer_frame_cache.py", "tests/test_preview_native_project.py", "tests/test_preview_refinement_native.py",
    "integration/qualify_temporal_schedule_m11_1.py", "integration/fixtures/temporal_schedule_m11_1.json",
    "integration/qualify_feedback_history_m11_2.py", "integration/fixtures/feedback_history_m11_2.json",
    "authoring/integration/graphRoundtrip.ts", "authoring/src/graphEditor.ts", "authoring/src/archive.ts",
    "src/framerudiments/visualiser_assets/butterchurn-cleanup.mjs",
    "src/framerudiments/vulkan_assets/transition.c", "src/framerudiments/vulkan_assets/transition.comp",
    "integration/fixtures/vulkan-memory-budget.c",
)


def module_version(data: bytes) -> str:
    assignments = []
    for node in ast.parse(data).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets
        ):
            assignments.append(ast.literal_eval(node.value))
    if len(assignments) != 1 or not isinstance(assignments[0], str):
        raise ValueError("Expected one literal __version__ assignment")
    return assignments[0]


def source_version(root: Path = ROOT) -> str:
    info = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    if info["name"] != "framerudiments":
        raise ValueError("Not a FrameRudiments source tree")
    current = module_version((root / "src/framerudiments/__init__.py").read_bytes())
    if current != info["version"]:
        raise ValueError(f"Source/module versions disagree: {info['version']} versus {current}")
    return current


def required_source_files(root: Path) -> set[str]:
    names = set(REQUIRED_SOURCE)
    for folder, patterns in ((root / "scripts", ("*.py", "*.ps1")),
                             (root / "src/framerudiments", ("*.py",))):
        for pattern in patterns:
            names.update(path.relative_to(root).as_posix() for path in folder.rglob(pattern))
    missing = sorted(name for name in names if not (root / name).is_file())
    if missing:
        raise ValueError("Missing release source files: " + ", ".join(missing))
    return names


def _check_members(names: list[str]) -> None:
    if len(names) != len(set(names)):
        raise ValueError("Duplicate archive members")
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError("Unsafe archive member: " + name)
        if "models" in path.parts or "visualiser-analysis" in path.parts:
            raise ValueError("Local models or analysis results must not be packaged")


def _check_metadata(data: bytes, version: str) -> None:
    metadata = email.message_from_bytes(data)
    if metadata["Name"] != "framerudiments" or metadata["Version"] != version:
        raise ValueError("Distribution metadata does not match the release source")


def check_packages(root: Path, dist: Path) -> dict[str, str]:
    root, dist = Path(root).resolve(), Path(dist).resolve()
    version = source_version(root)
    wheel = dist / f"framerudiments-{version}-py3-none-any.whl"
    sdist = dist / f"framerudiments-{version}.tar.gz"
    if set(dist.glob("*.whl")) != {wheel} or set(dist.glob("*.tar.gz")) != {sdist}:
        raise ValueError("Expected exactly one matching wheel and source distribution")
    required = required_source_files(root)
    with zipfile.ZipFile(wheel) as archive:
        _check_members(archive.namelist())
        metas = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
        if len(metas) != 1:
            raise ValueError("Missing or ambiguous wheel metadata")
        _check_metadata(archive.read(metas[0]), version)
        for source in sorted(name for name in required if name.startswith("src/")):
            member = source.removeprefix("src/")
            if member not in archive.namelist() or archive.read(member) != (root / source).read_bytes():
                raise ValueError("Wheel source differs or is missing: " + member)
    prefix = f"framerudiments-{version}"
    with tarfile.open(sdist, "r:gz") as archive:
        members = archive.getmembers()
        _check_members([m.name for m in members])
        if any(not (m.isfile() or m.isdir()) for m in members):
            raise ValueError("Links and special files are forbidden in the source archive")
        by_name = {m.name: m for m in members}
        for source in sorted(required | {"PKG-INFO"}):
            member = by_name.get(prefix + "/" + source)
            if member is None or not member.isfile():
                raise ValueError("Source archive is missing: " + source)
            if member.size > 16 * 1024**2:
                raise ValueError("Required source member exceeds the inspection limit")
            with archive.extractfile(member) as stream:
                data = stream.read()
            if source == "PKG-INFO":
                _check_metadata(data, version)
            elif data != (root / source).read_bytes():
                raise ValueError("Packaged source differs: " + source)
    return {"version": version, "wheel": wheel.name, "sdist": sdist.name}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args(argv)
    version = source_version(args.root)
    if args.dist is not None:
        check_packages(args.root, args.dist)
    print(f"FrameRudiments {version}: source/module identity and requested package checks passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, tarfile.TarError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Release package verification failed: {exc}") from exc

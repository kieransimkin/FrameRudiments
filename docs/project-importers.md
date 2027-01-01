# Third-party project conversion

## Goal and architecture

Import editable projects from other video editors into ordinary
`framerudiments.project.v1` documents, aiming for exact audiovisual output
parity. This is distinct from M13 OpenTimelineIO interchange, which preserves
edit decisions but does not author a native render graph.

The adapter registry dispatches by explicit editor or unambiguous file suffix.
Each adapter implements inspection and native compilation, returns an
`ImportPlan` (source identity, inventory, candidate, blocking diagnostics),
and uses the shared publisher. The publisher validates with the native
Project and Compositor, pins source bytes and writes a new directory; it
never marks a candidate as parity-qualified. Adapters must not create
editor-specific parallel renderers. Extend native graph operations where
a faithful mapping is missing.

## Filmora (initial experimental module)

Filmora WFP projects are ZIP containers. For the observed 15.6.4/15.7.11
layout, read ProjectFolder/project_info.json, follow timeline_mediaId to
ProjectFolder/Medias/<id>/timeline.wesproj, and inventory timelineInfos,
trackInfos, clipList and their edit fields. Observed timeline values are
100 ns ticks. Do not concatenate duplicate standalone timeline definitions.
The importer does not extract ZIP entries, execute contents, download assets,
follow project-authored paths or mutate source files.

The initial native candidate is intentionally narrow: one flat timeline,
integer FPS, exact frame-aligned cuts between nonoverlapping full-canvas RGB
PNG clips, and one untrimmed full-duration PCM WAV at timeline zero. Source
UUIDs must be explicitly mapped to local files. Unknown timeline, track or
clip fields and nonempty effect chains block compilation; even default
Filmora effect chains need an evidence-backed neutral mapping. Consequently
ordinary real Filmora projects may be inspectable but not yet convertible.
No real Filmora project or reference render has been qualified by this patch.
WFP bundles, legacy WVE, fractional native FPS, embedded media extraction,
video clip trims, audio mixing, transforms, keyframes, transitions, titles,
nested timelines, masks and proprietary effects are not yet supported.

The native renderer currently requires a beat clock. The candidate sets a
clearly labelled synthetic computational clock at 60 (not an inferred music
BPM); no beat-driven effects are authored. Endpoint fades and extra quality
passes are disabled rather than changing the source edit. Source media paths
in the native candidate are absolute and SHA-256 pinned; relink explicitly
when relocating. All generated projects are candidates, not parity receipts.

## Commands

```sh
framerudiments-import list
framerudiments-import inspect my-edit.wfp
framerudiments-import convert my-edit.wfp --media-map media.json --output imported
framerudiments render imported/project.json --output rendered
```

The media map is an operator-authored JSON object mapping Filmora source
UUIDs (from inspection) to actual local paths. Relative paths resolve against
the map's directory. Conversion exits 2 with blocking diagnostics if the
initial profile is exceeded; no native project is published in that case.

## Output parity

Supply losslessly prepared RGB8 PNG frames (00000000.png onward) and PCM WAV
from both the original editor and the native renderer. Do not retime,
rescale, normalize, interpolate, shift audio or silently discard frames.
Use the same explicit color interpretation and record exact export settings.

```sh
framerudiments-import compare --reference-frames filmora-frames --candidate-frames native-frames \
  --reference-audio filmora.wav --candidate-audio native.wav \
  --reference-fps 25 --candidate-fps 25
```

The comparison requires equal declared CFR rates, identical decoded pixel
bytes for every frame, matching audio format, sample count and PCM sample
bytes. It emits sequence digests, mismatched-frame count and first difference,
and exits 2 on differences. This is decoded evidence only; it does not verify
container timestamps or color metadata, prove the supplied reference came
from Filmora, or establish support for every project. Compressed export bytes
need not match even when decoded output does. A lossy encode difference is
not exact decoded parity.

## Qualification roadmap

1. Capture operator-authorized Filmora fixtures and lossless reference exports
   per exact editor build, with source hashes, dimensions, rational FPS,
   timestamps, audio format and settings. Map actual default clip/track
   payloads through controlled one-change-at-a-time experiments.
2. Conform video cuts and source PTS via the existing VideoInput/footage
   mechanisms; preserve rational clocks, playback speeds, layer ordering,
   source trims and audio sample identity. Extend native clock/mix support
   rather than silently approximate.
3. Map opacity, transforms, crop, easing, transitions, text/fonts, color,
   compositing, compound clips and audio envelopes to native effects. For
   unknown opaque effects report the source identifier and block exact claims.
4. Automate original/native export comparison with independently verified
   per-frame presentation timestamps and channel/sample layouts. Add
   localized pixel/audio diffs, feature-level coverage and immutable receipts
   bound to project/media/render/settings hashes. Keep perceptual tolerance
   separate from exact parity; never use similarity to claim exact matching.
5. Add real editor-generated fixture qualification to Windows CI or an
   authorized Filmora host, and extend the registry to additional editors.

## Sources and limits

- Wondershare, [Create New Filmora Project](https://filmora.wondershare.com/guide/create-a-project.html):
  official description of project decisions and referenced media.
- mikecann/automate-filmora, [format observations at pinned commit
  4469d9695810331e333615deaf4a3da76e436e5b](https://github.com/mikecann/automate-filmora/tree/4469d9695810331e333615deaf4a3da76e436e5b/docs/format):
  third-party reverse-engineering observations for routing, clocks, track
  kinds and opaque effects, not an official stable schema. No code copied.
- [Native project format](project-format.md), [timeline interchange](timeline-interchange-m13.md),
  [video I/O](video-io-m11-4.md): existing native constraints and reuse points.

Tests use synthetic WFP-shaped metadata and native composition; they are not
Filmora-generated goldens. Run the focused tests through the repository
Invoke-Tests.ps1 wrapper and qualify against real fixtures before describing
the importer as production-compatible.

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

## Filmora (experimental module)

Filmora WFP projects are ZIP containers. For the observed 15.4.2/15.6.4/15.7.11
layout, read ProjectFolder/project_info.json, follow timeline_mediaId to
ProjectFolder/Medias/<id>/timeline.wesproj, and inventory timelineInfos,
trackInfos, clipList and their edit fields. Real 15.4.2 projects use brace-wrapped
UUIDs as archive routing identifiers; accept only safe tokens or an exact UUID,
never traversal or arbitrary member paths. Observed timeline values are 100 ns
ticks. The inventory retains ordered track and clip references, the current
and nested timeline IDs, exact rational clock values, stream selectors, resource
UUIDs, effect ID inventories and transition placements without concatenating
nested definitions or treating unknown/default effects as neutral. It distinguishes
exact frame boundaries, one-tick serialization rounding and genuine off-grid
boundaries; the latter are not silently snapped. Source trims are reported
against the timeline grid for diagnosis only, not a claim about source PTS.
Audio timeline endpoints also retain their rational project sample positions.
The importer does not extract ZIP entries, execute contents, download assets,
follow project-authored paths outside explicit media roots or mutate source files.

The initial native candidate is intentionally narrow: one flat timeline,
integer FPS, nonoverlapping full-canvas RGB PNG or local full-canvas decoded
video clips, and checksum-pinned forward 1x PCM WAV audio clips with exact
sample-grid trims, overlapping placement and explicit track mute. The old single
full-duration WAV remains directly referenced; multi-clip audio is prepared once
through the native sample-clock mixer, bound to a source manifest and verified
without staging duplicate original audio files. PNG cuts
must be exact on the output frame grid. Neutral forward 1x video cuts admit raw
integer-tick intervals (including subframe edges) and nonzero source trims via
the native `video-clip` layer; output frame instants in the half-open interval
select the floor decoded source PTS, with the original tick boundaries retained.
This explicit candidate policy is not yet qualified against Filmora's output. Source
UUIDs must be explicitly mapped to local files. Unknown timeline, track or
clip fields and nonempty effect chains block compilation; even default
Filmora effect chains need an evidence-backed neutral mapping. Consequently
ordinary real Filmora projects may be inspectable but not yet convertible.
Two private, operator-selected Filmora 15.4.2 projects were inspected locally:
25 timelines / 173 tracks / 497 clips (including nested clips), and one timeline /
28 tracks / 42 clips. All referenced resource UUIDs were present in the timeline
resource catalog. Both are blocked for exact native conversion by unsupported
features; neither project nor its source media is included in the repository.
No real Filmora reference render has been qualified.
WFP bundles, legacy WVE, fractional native FPS, embedded media extraction,
general video retiming/interpolation, float/encoded audio mixing, sample-rate conversion, audio automation/effects, transforms, keyframes, transitions, titles,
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
framerudiments-import audit-media my-edit.wfp --media-root /approved/assets
framerudiments-import audit-media my-edit.wfp --media-root /approved/assets \
  --relocate /old/project /approved/assets --write-map media.json
framerudiments-import audit-reference my-edit.wfp --reference original-export.mp4
framerudiments-import audit-clip my-edit.wfp --timeline-id 1 --track-index 0 --clip-index 2 \
  --media /approved/assets/source.mp4 --decode-samples
framerudiments-import audit-audio my-edit.wfp --timeline-id 1 --track-index 1 --clip-index 0 \
  --media /approved/assets/master.wav
framerudiments-import mix-audio mix.json --output prepared.wav
framerudiments-import convert my-edit.wfp --media-map media.json --output imported
framerudiments render imported/project.json --output rendered
```

Media audit produces candidate paths and byte sizes, not media-identity or
conversion approval. Explicit old-to-new directory mappings support moved
projects; both direct and relocated paths must stay inside the operator's
approved roots after resolving symlinks. Windows file URIs (including exactly
scoped UNC roots) are supported; unauthorized hosts, traversal, ambiguous
matches and missing files remain unresolved. It never recursively scans a drive,
hashes large media, opens unapproved paths, or downloads substitutes.
With explicit `--write-map`, the audit writes the unique candidate UUID-to-path
bindings to a new converter-compatible JSON file (never overwriting an existing
file). Unresolved or ambiguous references are omitted; the report indicates
whether the export is partial. This is a candidate path map only, not proof
of the original media contents. The converter separately validates and pins
every used source. A partial map may suffice when all omitted sources are
explicitly muted and the muted-audio omission profile is selected; active
missing sources remain blockers.

Reference audit uses an installed FFprobe executable (`--ffprobe` if needed),
reads local stream metadata including the declared frame count, duration/time
base, average rate, canvas, sample rate and color signalling, and compares them
with the project's exact rational duration. It emits metadata-only evidence and
always retains `output_parity: unverified`. A declared frame count is not a
decoded frame count; export sample rate may differ from project settings. No
lossy correction, decode, media duplication or output rendering is performed.

The selected-clip audit classifies observed Filmora 15.4 speed metadata, including
reverse, retimed and unknown curves, without treating equal trim lengths as
proof of neutral speed. It accepts only an exact forward 1x timing candidate
with matching raw integer trim and stored speed offsets, explicitly nominated
video source and matching declared/decoded stream geometry, rate and frame count
when provided. It reports the exact sampled output interval and first/middle/last
source PTS and ordinal; `--decode-samples` additionally hashes the three actual
RGB samples. The current file SHA is not proof of historical media identity.
The audit does not apply any source effects or transitions and marks parity
unverified. The native video-clip uses the bounded sequential reader rather
than decoding each source ordinal from the beginning. Independently verified
all 194 decoded source RGB frame hashes and all 333 candidate edited sample
instants across the two private short video sources, using one reader launch
per clip and no frame-folder output. Two private real-project clips with off-grid edges were checked
locally: each indexed a genuine 97-frame 24fps source; all six sampled frames
were independently decoded. Their 720p source sizes differ from the authored
4K canvas, so this is timing/source evidence, not finished layer pixel parity.

The native explicit fitting profile now supports contain, cover, stretch,
fractional offsets, scale, center rotation and opacity through the existing
bounded affine renderer. A neutral same-aspect ratio candidate can use its
declared coded size, verified against the actual source on load; different
aspect-ratio editor fitting is not guessed. Both private 720p sources were
rendered once at 3840x2160 using a declared 3x native contain fit and matched
an independent RGB affine reference pixel for pixel. They were not compared
as finished Filmora layers. Actual geometry audits retain the editor's
Bilinear algorithm token, blend/opacity fields, initial transform parameters
and raw keyframe values, derivatives, timestamps and interpolation identifiers
without equating them to native coordinates or easing. One source has a
Darken blend and color adjustment; the other has animated 72.51–125 percent
scale, a fractional vertical-position token, chroma key and other effects.
Those editor effects and animation semantics remain unqualified.

Filmora geometry reports preserve the original decimal keyframe time, value
and derivative tokens as exact decimal strings alongside numeric observations
and a hash of the serialized parameter. Native video geometry animation
supports explicit clip/source/timeline/beat clocks, exact rational keyframes,
linear, hold, smoothstep and Hermite segments. A controlled *candidate* mapping
of one private source's raw scale curve to clip-relative Hermite with
percent-to-factor conversion matched an independent cubic basis exactly at
all 91 output instants; four small actual source-only samples showed
continuous scale change even when two consecutive output instants selected
the same decoded picture. This does not prove Filmora's interpolation code,
time basis or transform origin semantics; no automatic effect mapping is
claimed. Newly authored music-synced animation can use the native beat clock.

A narrow **named static video PIP candidate** accepts the observed Bilinear
simple-PIP payload, explicit enabled status, a recognized named blend and
static percent opacity, with no unknown fields or opacity keyframes. Lost Girls also
contains eight v3 scalar opacity containers with an empty keyframe set and
the exact empty MD5. These retain the authored 97% static opacity, not an
animation; any nonempty, malformed or unrecognized container remains blocked. The
native blend catalogue is reused (including Darken, Linear Dodge, Color
Dodge, Lighten, Multiply, Soft Light and others); numeric blend enums are
not mapped without evidence. All 339 plain visual clips in the two private
projects had a stored PIP buffer length exactly one byte beyond the UTF-8
JSON length, consistent with a terminator convention. The reader accepts
that observed plus-one convention or exact byte length, never other deltas.
80 of those clips (22 of 37 and 58 of 302) have supported static named PIP
payloads; this is component coverage, not complete clip qualification.
Raw half-open overlap diagnostics show 36 and 253 clips overlapping another
visual track, respectively, with zero same-track overlaps among plain
visual clips. This motivates qualified track stacking next.

The neutral converter now supports cross-track visual overlap if the
caller supplies an explicit bottom-to-top paint order for every nonempty
included visual track. Use `--visual-track-order file-reverse`,
`--visual-track-order file-forward`, or explicit space-separated integer
track indices. Track order is applied before chronological order within
each track; same-track overlap still blocks, and no opaque effect or clip
kind is waived. The import receipt records each native layer's original
track index, clip index and exact timeline ticks, plus resolved paint order.
Repeated source UUIDs are pinned once per compile, not rehashed per clip.

The read-only stack audit reports active original layers using exact
half-open frame sample instants and both file-order hypotheses:
```sh
framerudiments-import audit-stack project.wfp --timeline-id 105 --frame 60
framerudiments-import convert project.wfp --media-map media.json --output native --visual-track-order file-reverse
```
The first private project's two actual exported frames at 1s and 3s both
showed its lower-index cover while ten other visual tracks were active
in the recorded project metadata.
At 320x180, the contained cover with black letterbox had mean absolute
RGB error 2.191 against both reference frames; an underlying active video
gave 65.915 and 70.677. This is strong reference evidence for reverse
file-index paint order in those two instants and for the cover's contain
presentation, not an exact lossless Filmora golden or proof of global
ordering. The second project's audited late frames include overlapping
plain video, composite/effect and specialized clip kinds; their ordering
and effects remain in need of reference evidence. The compiler still requires
an explicit paint order when cross-track overlap exists.

The converter now emits native exact-clock PNG still clips, retaining the
original integer source and timeline boundaries. A nonzero virtual still
trim is allowed only when the selected PNG agrees with the observed
constant-still resource profile (stream type 5, zero duration/video frame
count, one visual stream, no audio and declared coded dimensions). A
nonunit speed or image sequence is blocked. Native source alpha is retained.
For a differently shaped source the explicit `--still-fit` profiles are
`contain-black`, `contain-transparent`, `cover`, `stretch` or `exact`;
the exact or same-aspect default needs no arbitrary fit assumption.
Named static PIP candidates now work for stills as well as videos.

```sh
framerudiments-import audit-still project.wfp --timeline-id 105 --track-index 3 --clip-index 0 --media cover.png
framerudiments-import convert project.wfp --media-map media.json --output native --still-fit contain-black --visual-track-order file-reverse
```
The actual private square 2048x2048 RGBA cover has source alpha samples
from 131 through 255 and is a verified constant-still resource. Its
3600–3605s virtual source trim covers exactly 300 output frames at 60fps.
An explicit native contain-black candidate preserving source alpha was
rendered in memory at 320x180 and compared with the actual 1s reference
frame (mean absolute RGB error 2.953; entire canvas opaque). Source and
transformed tile were released on leaving the interval. The residual
difference, numeric PIP enum and exact Basic-default pixel semantics still require
reference qualification; it is not a lossless parity result. Native stills
permit explicit opaque-RGB interpretation for controlled comparisons,
but default to preserving source alpha, not assuming an editor override.

The visual importer recognizes only an exact observed Basic-default
candidate: ordered unparameterized `crop-pan-zoom`, followed by `transform`
with the stored integer default `dwValue=1186339` and
`EnableTransform=1`. Both effect identifiers, type, nonplaceholder state,
known version/enable userdata bytes, GUID padding and absence of keyframes
must match. Other chains must be recognized and empty. A known disabled
visual-metadata profile additionally checks the stored zero-status
denoise/stabilization settings, inactive AI-effect payloads, declared sizes,
known userdata flags and exact timeline identity. It never follows embedded
OriginPath strings or silently discards arbitrary binary data. Unknown
keys, active parameters, other effects and animated transforms remain
blockers for this narrow compiler profile.

Real-project coverage: 4 of 37 and 129 of 302 plain visual clips match
the default-only Basic-chain shape; 4 and 111 respectively also pass the
strict visual metadata profile. These counts do not qualify every other
component of those clips. The inventory reports independent component
candidate counts and records payload hashes in the import receipt. For
numeric PIP token 0, `--numeric-zero-normal` is an explicit candidate
override only, supported by the first private cover-reference observation;
the default remains to reject unknown numeric blend enums.

A controlled local isolated preview used the actual first cover clip's
complete selected effect and metadata payload, exact original virtual
source clock, actual pinned PNG and the original resource declaration
inside a minimal project with a silent placeholder audio track. With
explicit contain-black, numeric-zero-to-normal and a 320x180 canvas, it
compiled and rendered the expected output frame 60 at source time 3601s.
The original full project, source media, other tracks and actual audio
were not modified or replaced. The native candidate and the full Filmora
export remain distinct until a lossless editor reference confirms parity.

### Observed project and audio profile

The observed Filmora project/serialization version, single current SDR
timeline, declared resolution/FPS/aspect ratio, PCM project sample rate
and channel count, and one centered audio-bus candidate (stored gain 0, balance 0.5) are
validated explicitly. The timeline tab userdata is checked for its actual
GUID relationships, active tab and bounded label/identity fields. Track
metadata validates known identifiers, locked/visible/mute flags, the
single declared audio route, and specific observed UI userdata values
(including paired visual-track adjacency); unknown track settings remain
blocked. Explicitly hidden visual tracks are excluded in the narrow
candidate with a receipt, not guessed from the clip content. The originally
muted audio input provenance policy is unchanged.

The native audio default candidate accepts exactly the six observed
unparameterized BasicFollow effects: clip volume, channel selection,
volume, disabled ducking, fade and equalizer, with known userdata,
empty other chains and empty serialized volume/ducking envelopes. Default
inactive metadata and exact source/timeline speed must also match.
Non-default bus gain/balance, keyframes, unknown binary payloads and
nonunit or contradictory source clocks are rejected. The master sources'
previous near-unity AAC comparison supports a neutral bus/audio-effect
candidate; lossless mix and editor-default semantics remain separate.

Both private projects match the observed root and current SDR timeline
metadata. Their current-timeline track profiles cover 27/28 and 95/98
tracks; default-only audio metadata covers 2/5 and 89/101 plain audio
clips respectively. The remaining active defaults and unknown metadata
are not silently ignored. A controlled five-second native excerpt used
one actual still clip, the actual local PCM master, and the original
root, single-bus, track and six default audio-effect metadata (with the
excerpt's canvas and audio clock explicitly authored). It compiled and published a 300-frame project at 60fps, rendered a sampled
frame, and all 2,048 checked
channel PCM32 samples matched the original PCM16 source exactly.
The original full master trim with a source-tail discrepancy still
requires an explicit conformance mapping. The private source and
temporary excerpt were not published to the repository.



Native video clips now support source chroma key before animation and
alpha-aware backdrop blending by reusing the existing effect-graph
implementations. Tiny synthetic stacked layers verify actual pixels,
chroma-transparency, opacity, animated placement on a repeated decoded
picture and one retained keyed source picture. Actual ChromeKeyV2 parameter
tokens are reported without assuming the packed color byte order, threshold,
softness or despill defaults. Both full private projects still need editor
effect, track-order and transition mapping and reference comparisons.

The audio audit preserves exact rational source and project sample positions,
explicit track mute state, declared-versus-actual source format/extent and
speed offset agreement, and hashes up to three small raw PCM blocks from the
nominated source. It reads integer PCM and raw IEEE float WAV source metadata
without quantization; encoded audio, channel layout changes, default
Filmora effect chains and rate conversion are not silently mixed. The report
classifies exact, nearest-rounded-tick and genuinely off-grid sample positions,
without modifying source ticks or automatically selecting native policies. Two private
real 15.4 projects illustrate why: one project has a single audio clip not
explicitly muted and a master trim 566 samples beyond its actual 44.1kHz PCM
source; the other has 99 explicitly muted audio clips and six not explicitly
muted, including a mono float WAV and encoded sources. The first real master
has an export audio rate that differs from its project rate. These are
observations, not assumptions about Filmora padding, upmixing or processing.
Tiny isolated native mix tests on both real integer PCM masters independently
verified all 3,072 channel samples; temporary test artifacts were removed.

Native audio mix v1 accepts optional per-clip explicit policies:
- `channel_mapping: "mono_duplicate"` duplicates a mono signal into stereo
  without a pan law or level change (default `identity`).
- `float_quantization: "pcm32_nearest_away"` interprets IEEE float32 as
  normalized PCM32 units with symmetric nearest rounding, supporting finite
  input headroom up to 16 times unity before gain and overlap summation.
  Nonfinite/excessive input and final clipping are rejected, not normalized.
- `source_tail_silence: true` explicitly fills the portion of a clip beyond
  its actual source samples with silence, preserving its authored length.
  The source start must still address a real sample. Default is false.

These are explicit native editing capabilities, not claimed Filmora defaults.
Bounded comparisons of the two private reference AAC exports against their
source masters, decoded to the same 44.1kHz sample rate, found zero lag and
correlations above 0.9998 in four non-silent windows. Near-silent tails were
not an informative alignment test. An actual float noise source had finite
samples beyond unity (greater than 1.5 absolute in sampled windows), requiring
gain before output clipping. Its serialized start and source-out are within
half a tick of exact sample positions, but its timeline end is two thirds of
a tick away and remains off-grid rather than being silently rounded. Isolated
checks verified 8,192 converted mono-to-stereo samples and 1,388 output
samples from an explicit source-tail test (including 566 silent stereo
frames). The source gain, channel law, sample rounding,
source tail policy and resampling algorithm still need controlled reference
evidence. No private inputs or extracted PCM are included in the repository.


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
2. Extend the native full-canvas `video-clip` candidate and explicit PTS audit
   beyond neutral forward 1x clips. The bounded sequential reader is implemented;
   explicit static native fitting is implemented; further work covers color/alpha interpretation, exact
   speed curves, layer ordering, source trims and audio sample identity. Extend native clock/mix support
   rather than silently approximate.
3. Map opacity, transforms, crop, easing, transitions, text/fonts, color,
   compositing, compound clips and audio envelopes to native effects. Extend
   the native neutral PCM mix to encoded formats, explicit rate conversion,
   source-verified channel mapping/tail policy and real Filmora audio effects. For
   unknown opaque effects report the source identifier and block exact claims.
4. Automate original/native export comparison with independently verified
   per-frame presentation timestamps and channel/sample layouts. Add
   localized pixel/audio diffs, feature-level coverage and immutable receipts
   bound to project/media/render/settings hashes. Keep perceptual tolerance
   separate from exact parity; never use similarity to claim exact matching.
5. Add real editor-generated fixture qualification to Windows CI or an
   authorized Filmora host, and extend the registry to additional editors.

### Explicit short audio-tail and muted-track candidates

`convert --audio-tail-silence` permits a verified uncompressed PCM16/24/32
source to end at most 100 ms before its authored, sample-exact 1x trim.
The original timeline boundary is retained, and just the missing tail is
filled with silence. A conflicting floating-point speed end is accepted
only when it agrees with the verified source extent within 1 ms;
the start offset and unit-speed curve must still agree exactly under the
existing clock rules. Actual source extent, checksum, and appended
sample count are recorded; padding is never implicit. Real-project
inspection found one mastered source ending 566 samples (about 12.8 ms)
before its authored trim. This is a candidate mapping, not proof of
the editor's export semantics.

`convert --omit-muted-audio` avoids opening or pinning explicitly muted
audio tracks' clips when their track, route, clocks and effect defaults
are established neutral candidates. The original source inventory is
retained and excluded clip coordinates and UUIDs are recorded. Active or
unknown settings still block conversion. Neither option certifies full
editor parity, enables sample rounding, or changes the strict default.

### Explicit affine transform and keyframe candidate

`convert --transform-profile canvas-clip-hermite` maps the observed
transform flag pair and named scale, position and rotation parameters
to native affine geometry on both video and still layers. This named
candidate assumes percent scale relative to native fit, normalized
canvas-centred positions (positive X right and Y down), clockwise editor
rotation converted to native counterclockwise degrees, and clip-local
seconds. These coordinate conventions still need independent editor
export qualification. Raw decimal key times/values and derivatives are
preserved as exact rationals; the observed interpolation-1 curve shape
with explicit derivatives is mapped to Hermite, and single-key curves
are constant. Native endpoint and control-hull checks apply. Curve
payload SHA-256 is recorded. Static normalized source anchors (_Anchor_x/_Anchor_y) are supported
under this explicit profile; missing axes default to the source center.
Unknown flags, animated anchors, shadows, authored crop parameters,
other effects and unrecognized interpolation remain
blockers. The strict import default is unchanged.

Real-project inspection found 2 of 9 and 60 of 72 authored transform
payloads eligible for this affine candidate in two private projects.
Five of seven animated payloads pass the affine candidate; only a
subset pass complete Basic-chain validation. These are capability
counts, not completed layer or project parity. The observed
two-key scale curve has exact decimal times and equal derivatives;
native interpolation can be sampled at the original output grid.

### Native crop and source anchor

Native still and video geometry supports a bounded integer source crop
and a normalized source anchor. Cropping occurs after any source chroma
key and before fitting; the anchor is relative to the cropped raster.
The explicit Filmora transform profile maps observed static anchor
parameters, using the hypothesis that the source anchor maps to the
authored canvas position. The original editor's pivot convention is not
yet qualified by independent export. All eleven observed authored
anchor payloads (three in one project, eight in the other) pass the
affine candidate, although their other effects still prevent complete
Basic-chain mapping. Animated anchors remain unmapped.

Real-project crop/pan/zoom inspection found no authored parameter or
curve payloads across 429 observed crop effects; 368 had the recognized
default userdata shape, and 61 had absent userdata that still requires
interpretation. The geometry audit reports each crop effect's status
and payload hash. No native source crop is inferred from an unrecognized
Filmora payload; the native feature is available for future mappings.

### Explicit chroma-key candidate

`convert --chroma-profile rgb24-rms-edge` maps only the observed
ChromeKeyV2 effect in a single BasicFollow chain. Source color is packed
0xRRGGBB: ten actual source-frame samples compared the RGB/BGR hypotheses;
the seven asymmetric video samples strongly favoured RGB, as did an
asymmetric still. The native RGB RMS key uses normalized tolerance
(tolerance / 100), no distance softness, positive foreground expansion
in source pixels (thickness), Gaussian edge feather in source pixels
(feather), and spill_suppression / 100. These slider semantics are
explicit hypotheses, not Filmora export qualification. Omitted sliders
are recorded with the candidate defaults (32 tolerance, zero pedestal,
feather and thickness, 9 spill), based on an observed fully specified
disabled payload; active default semantics remain unverified. Nonzero
pedestal still blocks this original profile; unknown/animated settings and
unsupported chains block both profiles.
Explicitly disabled validated key effects emit no native key.

Real-project inspection found six active and one disabled key candidates
in one project; 28 active and three disabled candidates in the other,
with 37 nonzero-pedestal effects blocked. Seven of the latter project's
keyed clips pass the full Basic-chain candidate; other effects and source
constraints still apply. Geometry audit also inventories Color-chain
effect IDs, parameter names/types, enabled flags and payload hashes.
Colour adjustments, curves, wheels, and other effects are **not** silently
discarded or claimed mapped. Original editor pixel parity remains pending.

### Native key pedestal candidate

FrameRudiments now supports the reusable native `matte_pedestal` control
for CPU and GPU keying, including native still/video source keys. The
separate `--chroma-profile rgb24-rms-edge-pedestal` maps the observed
Filmora pedestal to pedestal/100, and uses a native distance softness of
0.1 for nonzero pedestal so partial coverage is actually present. This
is an explicitly named hypothesis; the old strict profile still blocks
nonzero pedestal. Wondershare describes the [Offset control](https://filmora.wondershare.com/guide/filmora-12-user-guide-for-windows.pdf#page=175)
as adjusting background visibility, but does not document its precise
algorithm or the serialized field name. Native pedestal is a soft-matte
black-point remap, not a claim to reproduce the unpublished editor shader.
Real-project parity requires comparison against an isolated original
editor export. All source parameter values remain recorded.

### Global SDR colour correction candidate

`convert --color-profile global-sdr-controls` maps observed static
AdjustColor global sliders to reusable native SDR colour correction.
All eleven signed controls are scaled by 1/100 (exposure becomes stops).
The native operator performs exposure gain, signed brightness lift,
centred contrast, temperature/tint channel balance, luma-weighted
shadow/highlight and black/white corrections, then saturation and
chroma-adaptive vibrance in straight encoded sRGB. Native alpha is
unchanged, and decoded-frame correction is cached before geometry.
The optical graph exposes the same operator for independent authoring
and motion controls. Legacy grade is unchanged. Native semantics and
the source-to-native scale are explicit candidates, not Filmora
shader qualification. Known observed flags and raw sliders are
recorded; missing sliders are neutral in the native candidate.
Selective hue bands, animated color parameters and multi-effect Color
chains remain blocked rather than silently approximated.

Actual inspection found 24 of 30 and 39 of 56 AdjustColor effects passing
the global candidate, with eight and four complete Basic-chain
candidates, respectively. Other effects, source and timing constraints
may still block full conversion. No original-editor parity is asserted.

### Selective HSL colour bands

The distinct `--color-profile selective-hsl-sdr-controls` extends the
global profile with all eight observed static colour bands. Each hue,
saturation and brightness slider is normalized by 100 into the native
hue, saturation and lightness control. Native hue selection is smooth
circular interpolation and hue shifts at most 60 degrees; these are
explicit hypotheses rather than Filmora shader equivalence. Original raw
values and payload identity are recorded. All 30 and 55/56 actual
AdjustColor payloads now pass a static colour candidate, including
22 selective payloads; one animated colour payload is still blocked.
Other effects and nested timelines remain unmapped. Neutral grays and
source alpha are protected, and the existing graph clock can animate
the native controls independently.

### Animated source colour

The separate `--color-profile animated-hsl-sdr-controls` validates
observed named interpolation-1 colour curves bound to authored sliders.
The exact decoder is shared with affine transforms: decimal key times
become rational clip-local seconds, values and tangents are scaled by
1/100, single keys are constant, and Hermite segments need full
derivatives and bounded control hulls. Raw curve SHA-256s are recorded.
Unknown interpolation, unbound curves and out-of-range controls still
block. The prior global and static-selective profiles remain strict.

Native clip colour animation supports exact clip/source/timeline/beat
clocks. It resamples even when a source video frame repeats and when
seeking backwards. The one actual animated AdjustColor payload contains
three constant zero Yellow-band curves at 0.38148360 seconds; all 273
sampled channel values (three channels, 91 times at 60 fps) match the
observed constants. All 86 actual AdjustColor payloads now pass an
explicit candidate, but other Color effects and full editor parity
remain unresolved.

### RGBY tonal Bezier curves

`--tone-curve-profile rgby-bezier-luma` maps the separate observed
rgbcurve effect's twelve named string arrays (four knot lists and
paired cubic controls) to reusable native SDR tone curves.
Rational tokens preserve the original decimal precision, including
19-place controls, and the original effect payload SHA-256 is recorded.
Wondershare [identifies Y as luminance](https://filmora.wondershare.com/video-editing-tips/color-grading-and-correction-in-video.html);
the native candidate uses encoded Rec.709 luma delta followed by
individual RGB curves. The exact editor spline/colour-space/order still
requires output comparison. Native point counts, bounds and monotone
input coordinates are verified, endpoint values are clamped, and
unrecognized effects remain blocked. A Color chain containing only
AdjustColor then rgbcurve (or either alone) can map to the native
pipeline; reverse or extra active effects are not silently reordered.
The separate CurveColor effect is not this schema and remains unmapped.

All 39 actual rgbcurve payloads in the two test projects have candidate
mappings: 201 segments and 357 independently checked exact knot values.
Other active effects in their chains still prevent full clip conversion.

### Hue-versus-property curves

`--hue-curve-profile six-cross-hsl-bezier` maps the distinct CurveColor
effect with all six null-terminated JSON records: Hue2Hue, Hue2Sat,
Hue2Lum, Lum2Sat, Sat2Sat and Sat2Lum. The candidate preserves exact
curve coordinates/handles and hashes. Hue is periodic, closing the
authored wrap segment using its original first/last handles. Saturation
axis 0..0.5 maps to normalized HSL saturation and luma uses encoded Rec.709;
these and gain composition are explicit native hypotheses, not an
editor shader qualification. Neutral empty curves and constant unity
gains are no-ops. Two observed slightly crossed x handles are accepted
only when the exact cubic derivative remains nonnegative; genuine
nonmonotone x is refused. The original strict RGBY curve validator is
unchanged. The supported observed Color-chain order is AdjustColor,
CurveColor and rgbcurve, with absent effects omitted; any extra active
effect remains a blocker.

All 44 observed CurveColor payloads have candidates (34 neutral, 10
nonneutral) across both projects. One complete Basic-chain candidate
was observed in the first project. Full editor parity remains
unverified.

## Sources and limits

- Wondershare, [Create New Filmora Project](https://filmora.wondershare.com/guide/create-a-project.html):
  official description of project decisions and referenced media.
- mikecann/automate-filmora, [format observations at pinned commit
  4469d9695810331e333615deaf4a3da76e436e5b](https://github.com/mikecann/automate-filmora/tree/4469d9695810331e333615deaf4a3da76e436e5b/docs/format):
  third-party reverse-engineering observations for routing, clocks, track
  kinds and opaque effects, not an official stable schema. No code copied.
- [Native project format](project-format.md), [timeline interchange](timeline-interchange-m13.md),
  [video I/O](video-io-m11-4.md): existing native constraints and reuse points.

Regression tests use synthetic WFP metadata, including real-format UUID routing,
clock and track graphs, local-root/relocation boundary checks, reference clock
mismatches and native composition. They are not Filmora-generated goldens.
The two private real-project inspections and reference metadata audits are
separate local evidence, not exact render parity. Run the focused tests through the repository
Invoke-Tests.ps1 wrapper and qualify against real fixtures before describing
the importer as production-compatible.


### Filmora signed sharpening candidate

`--sharpen-profile signed-binomial-sharpen` maps the observed Sharpen
amount -100..100 to native signed strength -1..1; absent amount and
explicitly disabled Sharpen are neutral candidates. The fixed spatial kernel
is a native hypothesis, not measured Filmora pixel parity. In the same
explicit profile, version-only ColorWheel records and disabled nine-float
matchcolorV2 records are retained as hashed neutral/inactive candidates.
Active authored wheel or match settings, unknown metadata, and other
unmapped effects remain blockers. Original AdjustColor, Sharpen, CurveColor,
rgbcurve, ColorWheel, matchcolorV2 ordering is enforced; HDRColor remains
unmapped. Actual anonymized project inventory: 11 Sharpen payloads (8
explicitly disabled), 10 version-only ColorWheel payloads, 2 disabled
matchcolorV2 payloads; 2 active authored ColorWheel records remain unmapped.


### Filmora authored colour wheel candidate

`--wheel-profile three-zone-rgb-stops-hsl` independently enables the
version-1 ColorWheel mapping: exact observed gain_lightness is interpreted as
exposure stops, gain_red/green/blue as channel stops, gain_hue in degrees,
and gain_saturation as signed saturation adjustment. The 10 version-only
and 2 authored ColorWheel records in the two real project inventories now
have explicit mapping candidates. Original metadata and effect order are
retained. Unknown versions, channels, animations and nonfinite/out-of-range
values remain blocked. Filmora's proprietary wheel equations and resulting
pixel parity are not established. HDRColor is a separate unmapped effect.


### Filmora HDRColor zone candidate

`--hdr-profile sdr-log-luminance-zones` maps the observed NUL-terminated
HDRColor JSON: six ordered zones with recorded bounds, direction,
falloff, exposure, saturation and colour-angle/strength controls, plus
the global wheel. The two projects contain 10 records (2 neutral and
8 authored). Exact metadata and payload digest are retained, and the
grade follows the preceding colour effects in their observed order.
Non-neutral primary adjustments, unfamiliar schema, unsupported metadata
and malformed controls remain blocked. The explicitly named native SDR
zone model does not establish proprietary Filmora math or HDR transfer
function parity.

With all current explicit colour, affine and matte profiles enabled,
the two audited project inventories have 15/37 and 153/392 visual clips
whose Basic/effect-chain payloads are candidate-mappable. Among clips
with a nonempty colour chain, 9/31 and 8/56 respectively qualify at the
Basic-chain level; other chain/transform/matte metadata still blocks the
remainder. These are parser candidate counts, not whole-clip or output
parity results.


### Filmora static post-placement optical chain

`--effects-profile post-placement-static-optics` preserves effect-chain
order and explicit disabled entries (payload hashes retained, no execution).
Static candidates: HueShift (signed percentage of a full hue turn), RGB
Split (independent signed horizontal percentage offsets), Chromatic
Aberration (native RGB split with observed Fade or explicit hypothetical
default .2; fixed candidate spread .3), Glow (native highlight with
explicit hypothetical amount .5). The default-only records are not
evidence of vendor parameter defaults or exact output parity. Unknown
active effects, resource metadata, active animations and unsupported order
remain blockers. No vendor plugin or external resource is loaded.
Actual two-project audit: 22 static native candidates and 46 explicitly
disabled effect records. Full Basic-chain candidate counts now 15/37 and
172/392 visual clips, compared with 15/37 and 153/392 before this profile.


### Source-clock optical animation candidate

`--effects-profile post-placement-source-hermite-optics` extends the
static effect profile with explicit source-time (not clip-relative)
Hermite envelopes for HueShift, Drawing Blur, Direction_blur, and
RadialBlur's observed basic BlurIntension schema. In trimmed project
examples, key times begin at or span the recorded source trim (including
3600 s and 1760 s); the selected hypothesis uses authored seconds without
rebasing or guessing scale. Integer V3 key-5/ParameterType-1
bounds -100..100 and float key-3/ParameterType-0 are recognized; both
tangents are required except genuinely equal-value segments with both
tangents absent. Unsupported interpolation 15, unknown parameters,
out-of-range Hermite hulls and unfamiliar metadata are still blockers.
Hue is signed turns /100, blur amount /100, Drawing Rotary maps to
degrees x3.6, Direction direction to degrees. RadialBlur maps to the
native zoom blur candidate. Proprietary exact equations and editor output
parity remain unverified. Actual audit: 22 HueShift, 18 RadialBlur,
7 Drawing Blur and 7 Direction_blur animated records map (54 total);
one additional static Drawing Blur record maps, while the remaining
18 RadialBlur type-15 and 2 additional parameter variants remain unqualified.
Across all explicit profiles, complete Basic-chain candidates increase from
172 to 185 of 392 visual clips in the larger project; the other project
remains at 15/37 due to additional unrecognized chain effects. These
counts are parser-level, not measured output parity.


### Explicit reference-backed programme grid

Use `convert --frame-grid-reference existing-editor-export.mp4` to inspect
a nominated local reference for its output video grid. This requires one
zero-based video stream with matching canvas and both integer rate fields,
a declared integer frame count, and exact container duration equal to
that count divided by FPS. The count must equal the floor or ceiling of
the authored rational frame position; other references fail closed.
The report retains original timeline ticks, exact frame position,
delta, metadata and a digest of that metadata (not a content hash).
The reference is not copied, decoded or used as imported media.
The native project preserves authored audio and clip clocks while
setting the explicit output frame count; clips with no sample on the
selected grid are recorded and omitted. Other conversion blockers
remain unchanged. This is metadata evidence, not decoded frame parity.

Actual reference audit: Lost Girls authored 283.64 s at 60 fps, frame
position 17018.4, exported 17018; Dmitri authored 259.9833334 s at 60 fps,
frame position 15599.000004, exported 15600. The exports have different
audio sample-rate/length evidence; matching reference video frames does
not establish reference audio parity or authorize resampling. Exact
programme audio sample and source conform requirements remain in place.


### Explicit Filmora compound dependency inventory

Inspection now includes `nested_timeline_graph`: directed type-6 visual
and type-16 audio occurrences are recorded independently with their exact
parent intervals, child source intervals and offsets, checked against
observed child extents. Matching pairs, missing/dangling references,
duplicate timeline IDs and cycles are explicit. Reachability is restricted
to those direct compound links; title/template timelines are not inferred
from graph absence or discarded.

Dmitri has 25 timelines, four matched visual/audio compound occurrences
(eight edges), root 38 with directly reached 40, 42, 43 and 62, and
20 other timelines not directly reached. No explicit compound graph
error was found. Lost Girls has one timeline and no compound edges.
The native isolated timeline-group renderer now supports fractional
child source times and parent geometry, but automatic compilation of
Filmora compound graphs (including parent effect chains, audio, and
title/template references) still requires evidence-backed mapping.


### Explicit forward-unit compound compilation

`--nested-profile isolated-unit-compounds` selects the verified current
root and compiles supported type-6 occurrences as isolated native
timeline-group layers, preserving source trims, local child clocks and
parent geometry/opacity/optics. Nested source tracks reuse ordinary
still/video and colour candidate mapping. Separate type-16 audio
occurrences intersect child PCM clips with the source trim, then
translate the resulting exact timeline and source ticks into the parent
mix. Neutral observed compound audio control subsets are validated;
parent mute propagates. Nested overlapping visual tracks require a
separate explicit `--nested-track-order file-forward|file-reverse`.
Unknown parent grade/matte, background fill, aspect fit, title/template,
audio/retime metadata or unrecognized effects still block conversion.
No inferred time stretch or flattening of group opacity is permitted.

Actual Dmitri direct links have six explicit unit-speed candidates and
two nonunit retimed records (the pair for child 43); raw matching span
alone is not proof of a unit curve. Three audio parent records pass the
explicit neutral compound mapping; their visual mates remain blocked by
unmapped effect resource metadata, background fill or compound userdata.
The synthetic two-level compound conversion was rendered with native
group clocks and exact clipped child audio placement, but real complete
programme parity remains unverified.


Compound visual parents now reuse the same profile-bound source grade
and matte mappings as ordinary source clips. These run on the isolated
composed sequence before parent placement and clip optics, including
exact-clock colour animation. No unsupported background fill, resource
effect, speed curve or unknown userdata is silently discarded; vendor
export parity still requires reference comparisons.


The compound background inventory observes one enabled type-2 record
(strength 20) in Dmitri and none in Lost Girls. The native renderer now
supports opaque solid or centered-cover blurred clip background fills
for stills, video and isolated sequences. The optional
`--compound-background-profile type2-gaussian-cover-20px` maps only that
exact enabled/type/strength tuple to a black-matted source cover and a
20-output-pixel Gaussian blur, as an explicitly selected comparison
candidate. This is not proof that the Filmora numeric token or strength
means that kernel/radius. Without the explicit candidate, the authored
background still blocks conversion; other values are not inferred.
The same compound has other active effects that still need mapping.


The explicit animated optical profile now maps 18 observed Halation
records in Dmitri using a native tinted highlight halo. Candidate
interpretation: opaque signed ARGB colour, radius in output pixels,
glow as highlight-mask gain, intensity as halo mix; the original
payload and exact interpolation-1 intensity curve are retained.
Vendor kernel, colour handling and radius units are unverified.
RGB Split channel offsets and Chromatic Aberration Fade additionally
accept typed exact source-clock curves. Interpolation-15 and unknown
additional radial parameters remain blocked, not treated as linear.


### Exact subtitle cue extraction

Filmora type-22 subtitleSource encodes version-1 cue items, style
templates and animation templates. Inspection now reports exact
10-million-tick source and projected parent intervals after intersecting
the clip trim, cue layer and template references, content/source hashes
and overlap counts, without exposing cue text. Explicit local
`extract-subtitles PROJECT.wfp --output NEW.json` preserves original
cue text (including whitespace), styles and animation templates in a
versioned JSON document, and refuses to overwrite existing files.
Malformed or dangling cue template relationships block extraction.
No template typography, font size, layout or animation parity is inferred.

Actual metadata: Dmitri has three type-22 tracks containing 29, 127 and
3 cues (159 total, all visible and no same-lane overlaps). Lost Girls
has no such records. The 83 type-8 media-less visual occurrences have
Effect-chain IDs rather than subtitleSource; inspect inventories them
separately as effect-only candidates, not as text titles or proven
adjustment layer semantics. Their 3,600-second authored source offsets
are retained rather than normalized speculatively.


Import can now use `--subtitle-style-map STYLES.json` to render
type-22 cue layers with existing native lyric/caption rendering.
The map is a list of records containing `template_sha256`,
`animation_sha256`, `layout_sha256` (from the subtitle inventory)
and a native `style` with pinned font. The three exact source
identities explicitly select a native appearance candidate: unknown
identities remain blocked. Neutral parent clip geometry and blend,
observed metadata flags and source clocks are validated. An authored
boolean edit lock is retained in the receipt, not treated as a render
mute. The style candidate is not an automatic Filmora font/scale
conversion and does not imply decoded pixel parity; use reference
comparisons to refine the explicit styles.


`--adjustment-profile type8-backdrop-optics` with an explicit
`--effects-profile` maps the observed media-less Filmora type-8
effect-only clip to a native adjustment clip. Neutral parent geometry,
observed userdata and normal PIP blend are validated; effect processing
uses the existing typed native optical candidates. Exact source keys
are retained: the three mapped HueShift records have absolute
source-hour curve times around 3600 s, not zero-based clip offsets.
No offset is subtracted and no key curve is regenerated. Dmitri has 22
of 83 such occurrences mapped (14 Chromatic Aberration, 4 Glow,
3 HueShift, 1 RGB Split); Lost Girls has none. Other active proprietary
effects/unknown metadata still block conversion. This is an explicit
backdrop-compositing comparison candidate, not proof of vendor parity.


### Forward speed offset candidate

`--retime-profile offset-affine-forward` accepts only the observed
forward two-knot interpolation-6 descriptor, exact initial/terminal
values and consistent secant derivatives, positive bounded source
offsets, and endpoint span consistent with the initial rate within the
serialized decimal and tick quantization budget. This is an explicit
affine comparison hypothesis, not a claim that interpolation-6 is a
verified editor speed-ramp rule. Native playback uses exact rational
offset endpoints and output duration, never rounded source ticks.
Raw integer trim fields and curve digest remain in evidence. On real
metadata, all 12 forward-retimed Lost Girls visual clips, 114 Dmitri
visual media clips, and one Dmitri compound visual occurrence meet
this clock candidate. Other effect, geometry and source extent
requirements still apply. Unknown/animated retimed property clocks,
retimed audio remains blocked; no PCM is silently copied at the wrong
speed. The extended explicit `--retime-profile
offset-affine-forward-reverse` admits the same forward candidates and
the observed reverse descriptors, requiring consistent outer and inner
reverse flags. It also admits the observed unit-speed reverse two-knot
shape. Reverse uses ordered exact media bounds with inward PTS
selection, not an approximate timestamp subtraction. All 13 reverse
visual records in Lost Girls and 28 in Dmitri have clock candidates.
Vendor visual parity and animated property clocks still need comparison.


### Explicit retimed audio and sample grid

`--audio-retime-profile affine-pcm-varispeed` independently admits
retimed PCM leaves whose Filmora offset/initial-rate and direction
records match the existing affine candidate. The existing audio mix
uses exact rational source endpoints, explicit forward/reverse direction,
and output sample count. A separately selected
`--audio-grid-profile nearest-sample-boundaries` places output
boundaries at nearest samples and records signed error for every
mapped boundary; a unit source endpoint may differ by at most one
sample from its independently rounded end to preserve the exact output
length. Default audio grid remains strict. With the same explicit
audio-retime profile, type-16 compound parents and nested parent paths
can now compose their independently validated affine clocks with each
explicit child audio occurrence. Source endpoints are clipped in the
parent's source time; output boundaries remain rational ticks until the
final sample grid. Reversed parents reverse leaf order and combine
directions (two reversals yield forward playback). Adjacent mapped
boundaries use the same exact rational value; partial ticks are never
rounded once per nesting depth. The grid evidence records fractional
ticks as rational strings. Unit compound parents can still trim retimed
leaf intervals exactly before mixing.

Non-neutral compound audio effects, unavailable source samples, and
retimed source-tail silence remain blocked. An explicitly omitted, validated
neutral muted audio track may retain the observed two-key unit speed record
with a shorter declared endpoint (up to 100 ms). The evidence preserves the
raw clock and exact discrepancy and states that the unavailable source was
not opened and no source-tail PCM was verified. This does not relax audible
clip validation or infer silence padding. The actual Lost Girls missing
muted stem has a 6.3333 ms discrepancy; its clock no longer blocks an
otherwise explicit muted omission. Source layout/rate profiles
are separate explicit requirements. Filmora pitch-preserving behaviour
has not been validated; this is explicitly varispeed, not silent
pitch-preserving inference. Real metadata gives 3 Lost Girls and 74
Dmitri ordinary retimed audio clock candidates plus one Dmitri compound
audio clock candidate. The verified compound parent maps approximately
0.768 seconds to 4.032 seconds of source time; its immediate child
sequence contains no explicit audio clips. No vendor PCM or inferred
embedded audio parity is claimed. Synthetic nested, forward/reverse and
fractional-boundary tests exercise actual PCM mixing and publishing.

### Observed authored audio effect candidate

`--audio-effects-profile observed-volume-fade-v1` enables the narrowly
observed **root ordinary audio clip** BasicFollow controls. It recognizes
numeric Filmora type-2 `VolumeGain` as decibels, rendered by the native
gain-dB node (including −100 dB as amplitude, not a presumed mute sentinel),
and `FadeInTime` / `FadeOutTime` as seconds, compiled into ordered
sample-clock gain envelopes, with the exact original rational duration,
nearest half-up sample count and signed quantization error in evidence.
A fade ends on the last sample, with no implicit source or programme
extension. Unknown active controls, envelopes, parameter maps and effects
remain blocked. The existing validated neutral metadata additionally
accepts audio userdata key 107 **only** as eight zero bytes, observed on
retimed audio clips. No assumption about nonzero values is made.

The two real project metadata audits now recognize all five ordinary audio
clips in one project as neutral, and 98 neutral plus three authored
volume/fade candidates in the other. These are metadata mapping results,
not proof of vendor PCM parity. Exact media layout, timing and source
availability are separate requirements; compound audio effects still
require a separate mapping that preserves clipped automation origins.

### Observed mono/float PCM source layouts

`--audio-layout-profile observed-pcm-mono-float-v1` permits pinned,
same-rate integer WAV and float32 WAV on an explicitly declared mono or
stereo Filmora timeline. The native PCM mixer performs mono-to-stereo
duplication (not inferred pan law), and nearest-away float-to-PCM32
quantization with the existing internal headroom and final clipping
checks. Stereo-to-mono, unknown multichannel layouts, float64, encoded
sources, and sample rate conversion still require a separate explicit
candidate. Each pinned source has its exact format, width, sample rate,
sample count, channels and selected mapping in the conversion evidence.
The single whole integer PCM identity source remains zero-copy; float
or mono-to-stereo requires the prepared mix. Short source-tail silence
remains separately explicit and bounded to 100ms.

Header-only audit of the three available actual WAV sources recognizes two
44.1 kHz stereo PCM16 masters and one 44.1 kHz mono float32 sound element.
The latter is eligible for native mono duplication and explicit float
quantization; authored dB attenuation is separately mapped by the volume
profile. The native PCM output tests use synthetic source samples and do
not establish Filmora channel-law or complete export parity.

### Explicit embedded audio stream preparation

First prepare an **authorized local** MP4/MOV/MKV/WebM stream, choosing
the absolute audio stream index reported by FFprobe (not an inferred
Filmora stream ID). This produces one reusable float32 WAV and its
checksum-bound decode receipt in a new directory:

```powershell
framerudiments-import prepare-audio-source source.mkv --stream-index 2 --output selected-audio
```

The selected stream's native sample rate and channel layout are preserved.
No other streams are decoded. The decoder version, original SHA-256,
selected stream metadata (including start/duration when available),
decoded SHA-256 and actual sample count are recorded. The sample clock
starts at the first emitted sample; no implicit timestamp gap repair or
vendor-resampler equivalence is asserted. Disk preflight, a bounded
output size (default 256 MiB, maximum 1 GiB), timeout and exact header
readback apply. IEEE-float WAVE_FORMAT_EXTENSIBLE with standard mono/stereo
mask is recognized by the shared native reader. Retain the prepared WAV
and receipt for reuse rather than decoding per occurrence.

Supply an explicit `--audio-stream-map` JSON file alongside the normal
`--media-map` (which still points to the original container), with
`--audio-layout-profile observed-pcm-mono-float-v1`:

```json
{
  "schema": "framerudiments.filmora-audio-stream-map.v1",
  "bindings": [{
    "source_uuid": "SOURCE-UUID",
    "filmora_stream_id": 1,
    "container_stream_index": 2,
    "decode_receipt": {"path": "selected-audio/decode.json", "sha256": "<actual receipt SHA-256>"}
  }]
}
```

Root ordinary audio clips resolve only their explicit matching binding.
Where Filmora declares source sample rate/channels, the decoded header
must agree. The original container, receipt and prepared WAV remain
independently pinned in the native mix provenance. Unknown stream IDs,
wrong original hashes, changed media, missing files and different
timeline sample rates fail closed. The real project has three nominated
unmuted embedded streams declared as 48 kHz stereo on a 44.1 kHz
programme; an explicit native sample-rate-conversion candidate is still
needed. No missing sources were fetched or recreated and no real
embedded audio was decoded in this development step.

### Explicit native source sample-rate conversion

Add `--audio-rate-profile native-bandlimited-source-rate-v1` together
with the explicit native PCM layout profile when the selected WAV
or prepared embedded stream has a different sample rate from the
Filmora programme. The native mix consumes the original source rate
directly (no new resampled intermediate WAV). Each source interval is
expressed on its exact rational **native** sample clock. Unit-speed
conversion uses the nominal source/output rate ratio, not a time
stretch, and requires the declared source duration and output grid
to agree within one output sample. The existing nearest-sample
boundary profile remains separately explicit; any grid adjustment
is retained as evidence. Resampling uses bounded windowed-sinc
sample-centre interpolation with anti-alias filtering and selected-trim
edge extension. No implicit source-tail padding is composed with
different-rate conversion yet. Fractional interpolation requires NumPy.

For an explicitly retimed clip, the affine native source interval
instead determines the sample step; the source rate is recorded and
rate conversion is composed with that varispeed, not represented as
pitch-preserving time stretch. This distinguishes the two policies.
The three actual 48 kHz embedded stream declarations on the 44.1 kHz
programme classify as two unit-rate conversions (421155 and 33075
output samples, exact duration) and one separately authored varispeed
candidate (199966 output samples). Source availability, stream decode
and vendor parity remain independently required; no real source was
decoded in this implementation step.

### Source interpolation and proxy declarations

Filmora records `frameInterpType` and optional `proxyFilename` on source clips. The observed token `3` is not a proven vendor mapping: `--frame-interpolation-profile token3-floor-comparison`, `--frame-interpolation-profile token3-linear-blend-comparison` and `--frame-interpolation-profile token3-optical-flow-comparison` explicitly select alternative native comparison hypotheses. Unknown tokens, malformed/remote proxy URIs and unselected profiles block conversion. The proxy declaration is retained as evidence only; the pinned original media map remains the source and the proxy is never opened. This applies to root and nested source clips.

Native `video-clip.frame_interpolation` defaults to `auto`: opt for structure-aware `optical-flow` when the clip speed differs from 1×, the source is variable-rate, or source and output frame rates differ. An explicitly authored `floor` or `linear-blend` remains authoritative; optical flow can also be selected explicitly. Adjacent presentation timestamps are sampled using exact rational weights before source grading, chroma key and placement. The renderer does not interpolate across the exclusive source trim end or invent frames past the verified presentation extent, and holds at the terminal eligible frame. Motion vectors are forward/backward consistency checked, the bounded current pair is reused, and detected shot cuts use a nearest-source-frame guard. Reports include actual interpolation mode, frame indices, rational weight, motion confidence and runtime version. This is a native comparison rather than a claim about Filmora token semantics.

Metadata-only audits of the supplied project examples found 26 affected Lost Girls clips, all accepted as comparison candidates, and 212 Dmitri My Talisman clips, of which one uses a different, deliberately unsupported token. Native synthetic pixel tests establish the FrameRudiments rendering behaviour; independent Filmora reference measurements remain necessary for vendor parity.

### Authored standard Dissolve edge comparison

`--transition-profile standard-edge-dissolve-comparison` explicitly enables the observed standard Dissolve resource, UUID `2981D185-D52E-44f4-ABD5-3CE83890E32E`, for pre/post transitions wholly inside their source clip and anchored to the matching edge. The native candidate scales the already-rendered source layer's alpha against the existing compositor backdrop with a rational linear envelope. It preserves all authored trim and timeline ticks, works after geometry/source/optics, and does not replace existing opacity animation. The reusable native image/video `opacity_envelope` accepts the existing exact clip, source, timeline or beat key clocks. If BPM is known for a newly authored project, use a beat clock; imported Filmora declarations retain their original rational times. Centered transitions, unknown resource IDs or parameters, included trim frames, overlapping edge windows and proprietary transition shaders remain unmapped rather than discarded.

Metadata-only inspection of the real projects yields six Dmitri My Talisman source clips with eight fully mapped transition placements. Two additional individual standard edge Dissolves share clips with other unsupported transitions, so those whole clips remain blocked. Lost Girls has one centered standard Dissolve and ten other proprietary transition occurrences; all remain blocked. Synthetic lossless video and still renders verify actual blend pixels and frame reports with and without caching, as well as the beat clock and rejection cases. These results establish the native comparison behaviour, not measured Filmora parity.


### Centered standard Dissolve comparison

`--transition-profile standard-dissolve-hold-trim-comparison` additionally supports the observed centered standard Dissolve where `includeTrimFrames` is false and the outgoing end equals the incoming start. An authored odd-tick window may be one tick asymmetric; its endpoints are preserved exactly. The native timeline group collects adjacent connected normal source clips without changing either clip's timeline or retime. It renders both actual inputs and reuses the premultiplied RGBA effect-graph dissolve, in bounded strips, over the existing backdrop. Where the incoming/outgoing clip has not yet begun or has already ended, the explicit comparison policy draws the corresponding inward exact trim endpoint (not a fabricated source handle or a silently extended clip). Frame reports retain both exact source sample clocks, approaching sides and rational progress. Unsupported resources, missing/overlapping pairs and included trim frames still block compilation.

On the supplied projects, the sole Lost Girls centered standard Dissolve and 27 of 29 Dmitri centered standard Dissolve declarations pass exact metadata and adjacent clock checks. The Lost Girls pair is two separate reverse-retimed instances of the same source, both with full declared source trims: endpoint holds are a comparison hypothesis, not evidence that Filmora does the same. Other effects on the same clips can still block complete project conversion. Actual synthetic still and lossless video renders verify two-source pixel weights and inward clocks before/after the cut; vendor reference parity remains unverified.

### Authored audio edge transitions

`--audio-effects-profile observed-volume-fade-and-edge-transitions-v1` retains the earlier explicit volume/fade profile and additionally maps the observed root source-clip `audio/blender/transition-fade` pre/post records. Known resource markers, payload lengths, edge anchoring, direction and no included trim frames are validated. Each transition appends a native audio-effect-graph gain node with an exact timeline-clock linear envelope (the original 10 MHz Filmora tick position is preserved as a rational second value). This is a continuous half-open output-sample comparison: the last sampled value of a fade-out may be positive because the authored zero is the next, excluded sample. Any earlier clip volume/fade controls remain in their original effect order; no external audio is generated or recovered. Newly authored effects with a known BPM can use the existing beats/ticks/pips envelopes; imported exact Filmora clocks are not silently quantized. Centered, overlapping, unrecognized and nested effects whose clock remapping is not verified remain blocked.

Dmitri My Talisman metadata contains 13 edge transitions on 11 root clips that pass the complete audio metadata profile. Three additional centered fades require an explicit two-source audio comparison. Synthetic PCM output checks cover both fade edges, a non-sample-aligned authored endpoint, and the exact exclusive trailing sample. Vendor audio parity remains unverified.

### Centered audio transitions on explicitly muted tracks

The three centered `audio/blender/transition-fade` occurrences in Dmitri My Talisman are all on authoritatively muted root audio tracks. With both `--audio-effects-profile observed-volume-fade-and-edge-transitions-v1` and `--omit-muted-audio`, validate their exact standard transition identity, direction, markers, centered tick boundaries, programme extent and original clip retime, then retain explicit omission evidence (including whether a same-track adjacent clip exists). This means no PCM input is opened, no source handle is inferred, and no audible crossfade rendering/parity is claimed. One occurrence is terminal without an adjacent clip; two have adjacent source clips. An audible centered occurrence or a muted track not explicitly selected for omission still blocks conversion. This narrowly handles every centered audio transition in the supplied project without adding or losing audible audio.

### Observed optical transition comparisons

`--transition-profile observed-optical-transitions-hold-trim-comparison` extends the previous standard dissolve comparison with exact observed resource identities, direction markers, payload hashes and authored transition windows for the following Lost Girls records: RGB Spin → `rgb_spin`; Rotary Zoom → `spin_zoom`; Phantom parallax zoom 02 → `phantom_in`; ColourDistance → `colour_distance`; Parallax Smooth Zoom In → `cross_zoom`. The arrows identify **native comparison hypotheses**, not equivalent Filmora shaders. Spatial effects reuse the native effect graph on the complete bounded 4K canvas rather than independently warping strips. Centered transitions hold the exact inward trim endpoints only outside each source's declared interval. Observed one-sided Parallax Smooth Zoom In transitions are compared against a transparent counterpart composited over the actual backdrop, at the original exact clip edge. No unknown resource or overlapping window is silently discarded.

Metadata and adjacent-clock audit now maps all eleven Lost Girls visual transition occurrences (nine centered, two edge) into eight native groups across tracks 7 and 9. Actual source blend/easing/warp output still needs Filmora reference comparison, particularly the approximate mappings. Synthetic asymmetric image renders match the corresponding native full-frame effect implementation, with exact progress and endpoint evidence. With the new explicit profile the actual Lost Girls full compiler advances to a different blocker: unknown visual effect resource metadata.

### Pinned original LUT and clip-grade comparisons

`--effects-profile post-placement-source-hermite-and-pinned-lut-comparison` retains the existing animated optical comparison and recognizes the exact observed Beautiful Memories, AI White Balance 02 and Contrast resource declarations. The user-supplied original local LUTs are bound through media-map keys `effect-lut:9D8B19BE-FF56-49F5-B1B5-E50C2A47731B` (unit-domain red-fastest 3D `.cube`) and `effect-lut:40ECE9C3-889F-41D3-9CF4-498270115708` (512×512 RGB 64³ row-major tiled image LUT). Both assets are pinned by SHA-256 and registered in the native project input ledger. No vendor LUT is bundled, copied into the repository or retrieved externally. The native clip optical stack uses the existing Pillow trilinear 3D LUT sampler, preserves alpha, rejects malformed grids and changed hashes, and supports a bounded mix. Beautiful Memories uses the bound local cube at full mix; AI White Balance 02 uses the bound tiled LUT with the observed manifest's default strength 100 (or explicit strength), only for Enhance=0. Other AI behaviour remains unmapped. Contrast maps the exact observed signed percentage into the existing native SDR contrast comparator, validating the auxiliary Allpurpose Adjust resource. These are named comparisons; original vendor color space, algorithm and output parity are not claimed.

The actual Lost Girls local asset audit found the two original installed LUT files and validated 14 Beautiful Memories, one AI White Balance 02 and one Contrast occurrence. The complete original project compiler with the explicit asset map advances to `Clip userdata has unmapped keys`. Other audio-driven effects and proprietary color blur/SunKissed remain unmapped. Synthetic independently generated cube/texture tests verify channel axes, alpha, project asset pins and pixel output without redistributing any local vendor assets.

### Observed clip selector flags and stored cutout masks

Only the observed paired zero bytes for userdata keys 13003/13008 and ASCII selector codes 0, 2, 3 for key 30315 are retained as comparison metadata. All other unrecognized or nonzero values still block, and independent active transform/color/effects controls must also map. The original `dropShadow` selector and active shadow processing are not silently accepted.

The original WFP contains two v5 IVOS static luma masks. The bounded decoder validates the exact archive-local `%Anonymous_dir%/Anon/Extra/<32hex>.ivos` member, unique ZIP entry, file header/UUID, dimensions, stride, compressed length and footer; it decodes the original alpha bytes in memory and hashes both payload and cropped alpha without writing an extracted file. On Lost Girls, the original active 1024×1024 bitmap matches its 1024×1024 still, and the disabled mask's 2011×3244 extent uses a 2048-byte row stride. Two explicit disabled Flashing Border cutout occurrences validate both the disabled segmentation and preset flags plus the original stored mask; their data is retained as evidence but never applied. The active Neon Border case remains blocked pending native source-mask and preset comparison, not silently omitted. In total, 34 of 37 source visual clip metadata records now validate; two have a drop-shadow selector and one is the active cutout. The actual full compiler advances to `Unmapped PIP settings, algorithm or opacity animation`. Synthetic tests verify exact byte order, stride, hash, rejection of malformed members, disabled-only behavior and existing metadata regressions.

An observed paired audio track with no clips and explicit mute may retain the
exact eight-byte all-zero track userdata key 19. Its vendor semantics are
not inferred; nonzero values, audible tracks or populated tracks with this
field remain blocked.

Source-grade effect ordering follows the serialized Filmora BasicFollow and
Color chains through the native effect DAG. An explicit source_effect_order
records each supported active native operation once, instead of sorting by
a hard-coded editor effect list. The observed AutoEnhance tail at exactly
zero amount is validated and recorded but not applied. Nonzero or animated
AutoEnhance remains unmapped. Source and post-placement stages remain separate
coordinate domains; cross-domain order still requires a verified mapping.

Placed clip effects and adjustment-layer effects now also compile into the
native effect DAG, including pinned LUT nodes. Their exact sampled order and
canvas/backdrop isolation are retained. The importer does not need a second
rendering engine or an implicit effect sort.

The explicit `--cutout-profile ivos-still-neon-glow-comparison` supports the
observed static active still mask when the original archive and interactive
compressed result decode to exactly the same source-sized alpha bytes. The
source matte maps authored `boarder` and `feather` in source pixels (a candidate
interpretation), then a separate native outer glow uses observed preset colour
and strength. This is deliberately a static comparison to the active vendor
Neon_Border afterimage, not its temporal shader or exact output parity. Without
the explicit profile, active dynamic preset metadata still blocks conversion.

The named `post-placement-reactive-optics-comparison` effects profile extends
the pinned LUT/animated profile: SunKissed maps to an explicit warm SDR grade
candidate, ColorBlur to alpha-normalised independent RGB blur with zero
enhancement, and a Glitch Scan Line with exact zero static mix and a single
zero key is retained as non-rendering evidence. Audio Motion Blur, Audio
Visualizer ColorShift and Zoom connect by default to the named
`filmora-visual-programme` master audio DAG port. The audible output is an
identity copy of the authored, composited mix. A visual-only lowpass at 5 kHz
(or a full-band copy when Nyquist is at most 5 kHz) drives causal RMS controls
on the exact programme audio clock, including nested visual sequences. No
separate StemLab recording or exported stem is required. When both explicit
`effect-audio-source` and `effect-audio-analysis` entries are supplied, the
legacy pinned StemLab comparison remains available with its one unprocessed
full-programme audible clip requirement. Partial bindings or a wrong source
fail explicitly. Both routes remain comparison mappings, not proprietary
shader or response-curve parity.


The reactive comparison profile now accepts the observed Basic transform
with an enabled, opaque black, zero-blur drop shadow (distance token 2),
followed by the explicitly disabled InnerShadow resource. The source affine
geometry is retained, and the shadow becomes a native unary `layer_style`
graph node before later post-placement effects. The diagonal `(2, 2)` canvas
pixel offset is an explicit comparison hypothesis, not a verified Filmora
angle or distance-unit conversion. The original signed ARGB and shadow
controls are preserved in evidence. Unknown settings, active inner shadows,
and unbound `dropShadow` selectors remain blocked. All four Lost Girls
root occurrences (tracks 21, 23, 25, 27) use this observed payload family.


Centered and optical-edge transition groups retain a common supported clip
blend mode on the isolated group. The source clips are rendered normally
inside the group, transitioned on transparent RGBA, and blended **once**
against the real containing backdrop. This preserves the authored shared
Darken/Linear Dodge mode on the nine centered Lost Girls source pairs. A
mixed-mode pair remains explicitly blocked; the vendor's order of operations
has not been pixel-qualified. Native timeline groups support the same
validated blend modes as ordinary native clips.


### Bounded actual-frame parity diagnostics

`python -m framerudiments.project_importers compare-project-samples project.json --reference original.mp4 --frame 0 --frame 120`
compares up to 16 unique authored frame ordinals without exporting a full
PNG sequence. It requires the exact reference canvas, CFR metadata/count,
zero-start time base and duration, verifies the requested decoded integer
PTS, renders the actual native compositor, and reports per-frame RGB hashes,
changed pixels, mean absolute RGB error and maximum channel error. The
project and reference hashes are verified before/after, including project
media pins. Diagnostic sampled equality never qualifies full output or audio
parity; use `compare` on all decoded frames and PCM when exact comparison is
required. Color conversion and editor-export compression may differ, so these
are decoded comparisons, not proof of the proprietary processing order.


Dmitri My Talisman's named transition resource comparisons now recognize
Dissolve 02, Fade Dissolve, Fade Dissolve Up, Blur Dissolve Transition,
fade_black, dispersionblur, both observed Epic Shockwave presets, Abstract
Glass, Exposure Zoom, Floral, and Y2K Pink Star. Exact observed combinations
of resource ID, marker, direction and resource version are required. Native
soft/rise/blur dissolve, dip-black, prism, shockwave, glass, exposure, petal
and star optical joins retain exact source windows and inherited shared
blend modes. These are native comparisons of named motion families, not
measured vendor parity (notably dip-black versus the authored fade-black,
and the stylized resource-specific appearances). Opaque timeline-backed
resources and transitions carrying embedded audio or unrecognized auxiliary
resource chains remain blocked rather than silently discarded.


Dmitri's observed Audio-Driven Blur, Pulse Blur, Glitch 02/03, ColorShift
and Audio Motion Blur variants use the existing programme DAG port. Explicit
threshold_min/threshold_max clamp the normalized RMS input before the native
control response. The threshold maximum defaults to unity only in the named
comparison when absent; missing sensitivity defaults to 0.5, recorded in
comparison evidence rather than asserted as a Filmora default. Pulse Blur is
an alpha-aware static blur controlled by audio; glitch approximates RGB split
rather than the proprietary glitch script. Exact observed marker, version,
resource-path presence and optional empty settings are checked. The original
sound mix is unchanged, and unknown resource/parameters remain blocked.


### Shine Flare 01 source-clock comparison

The animated optical profiles recognize the observed Shine Flare 01 resource
identity and its exact parameter metadata. Angle, Stretch, Number and Intensity
map to a native source-highlight ray operator with a continuous fractional ray
count and intensity evaluated on the authored source-time curve. A constant-zero
curve is an exact no-op even when the static parameter is nonzero. The native
operator preserves source alpha, ignores hidden RGB beneath transparent pixels,
and uses bounded directional taps. This is a comparison hypothesis, not a
reproduction of Filmora's proprietary shader. Unknown interpolation or resource
metadata remain blocked.


### Compact parallax zoom effects

The observed compact resource declarations Parallax Smooth Zoom Left and
Parallax Smooth Zoom In, with explicit Speed=100 and no authored parameter
curves, now map to native ordered 2D transform comparison stages. Each uses a
smoothstep scale of 1 to 1.18 across the actual clip duration; the left variant
adds a synchronized horizontal camera offset of 0 to 0.06. This is a
named comparison recipe, not an inferred vendor curve or depth-aware parallax.
The reusable clip-optics clock `clip_fraction` samples an exact rational
fraction of the effective timeline duration, including retimed or reverse
source playback, and rejects keys outside [0,1]. Other speed values and
unknown resources remain unmapped.


### Programme light beam and motion blur comparisons

Audio Light Beam uses a programme audio DAG visual RMS port to drive native
light-beam amount, while authored Sensitivity remains static or uses the exact
source Hermite curve. The optical stage requires an explicit phase clock
(source, clip or timeline); the Filmora candidate selects source time and samples
phase before graph rendering, with no phase reset on random seeks. The native
periodic beam is a comparison and does not reproduce the proprietary Shock Beam
script. Zero RMS or sensitivity yields no visible light beam.

Observed Motion Blur with Speed=100 uses a native horizontal smear with
normalized Blur. The distinct Blur/Radial Blur resource maps its ZoomRate,
PhaseIncrement and alpha into a native zoom-spin comparison with explicit
mix. Vendor blur units, directions and phase equations are not established;
other speed settings, resource states or animation remain unmapped.


### Fingerprinted embedded transition comparison

For the exact observed Quick Push And Pull and Fast Blur Zoom embedded timeline
templates, validate the entire embedded JSON string fingerprint, virtual
occurrence identity, resource version, marker and direction. The templates
contain the two transition source placeholders and optical effects; they are
not executed or materialized as independent vendor projects. The corresponding
native push-pull and fast-blur-zoom joins operate on the actual adjacent sources
or transparent backdrop at the declared exact window. Distinct embedded media,
vendor overlays, unknown recipes and SFX resources remain unsupported.

The observed Data Signal Crack resource also pins its complete three-element
optical auxiliary chain before using the native signal-crack comparison.
Two Color Dissolve variants use the native colour-distance comparison. One
explicit centered standard dissolve metadata-version omits only the source
field. For mixed standard and optical non-overlapping clip edges, promote
the standard opacity envelope to an ordinary transparent-backdrop graph join
exactly once; overlapping windows remain rejected. None of the named native
comparisons claims verified vendor pixel parity.


### Remaining radial and zoom effect comparisons

The exact observed three-key RadialBlur endpoint template (tokens 15/1/15,
values 50/10/1 and explicit observed handle metadata) supports a named
piecewise-linear visual comparison only in the reactive comparison profile.
The original exact times and values remain intact and the curve fingerprint
is retained; token 15 is not interpreted as Hermite or otherwise claimed to
match Filmora. Other token/handle combinations remain held. Zero FocusRadius
with Type=1 uses the existing centered zoom-blur comparator.

Mini Zoom maps the source-time Range Hermite envelope to a native quarter-scale
cosine pulse with Speed compared as percentage of one cycle per second. The
periodic native kernel uses sampled source phase; the frequency is constant and
never silently inferred from output frame index. Parallax Zoom Out maps its
explicit Strength to starting scale and Speed to normalized clip-fraction
completion. These units and shapes are comparison choices, not vendor claims.
Highlight Glow uses the alpha-preserving tinted highlight operator with exact
Intensity animation; the observed Psychedelic Waves RGB-only configuration
uses the native RGB split, requiring all other controls at zero.


### Compact shake, zoom, spin and colour comparisons

The compact Extreme effect preserves exact source-time Frequency, Pos_X, Pos_Y
and optional Rot_Z controls. A rational integral of supported native keyframe
envelopes drives the periodic shake phase, including Hermite curves, rather than
multiplying seek time by instantaneous frequency. Frequency/100 cycles per
second and rotational turns are named native comparison units. Compact Fast
Zoom compares Speed=75 (or explicitly documented default 100) with a cosine
pulse local to the clip. RotateBlur uses a bounded radial spin smear with an
unblurred center controlled by BlurRadius and authored intensity curves. The
Hue adjustment validates its auxiliary Allpurpose_Adjust resource and retains
the exact original source-time hue keys. The observed HumanClone5 zero-alpha
variant is an explicit no-op only, not segmentation or clone synthesis.


### Energy VFX multilayer video asset comparison

The observed Energy VFX Overlay 12 16-9 resource declares separate colour
video and alpha-layer video in its installed multilayer metadata. Bind the
actual local files explicitly with media map keys
`effect-overlay:d3d7a0b1-b8ed-ee11-9d96-d8bbc1e12cbf:color` and
`effect-overlay:d3d7a0b1-b8ed-ee11-9d96-d8bbc1e12cbf:alpha`. Both are
hash pinned, decoded by exact presentation ordinal, and must have matching
bounded constant-rate geometry and timestamps. A reusable `pinned_overlay`
graph node composites the RGB video through the alpha video while preserving
the input clip's alpha channel. The clip stage samples the complete overlay
through its exact normalized clip clock, a documented native comparison timing
rather than a claim of proprietary playback parity. Missing, changed or
misaligned assets fail instead of substituting procedural visuals. No audio
is decoded or included by this visual operator.


### Installed Kuai Suo curve graph and audio turbulence defaults

An explicit `effect-graph:463536D2-5215-41EE-9883-0C014C6FAEF0` local binding
may point to the installed resource's declarative project.json. The importer
validates the exact observed graph fingerprint and resource auxiliary chain,
then extracts its four connected cubic Bezier scale segments, without executing
vendor shaders. The native clip-time comparison preserves the segment start/end
times, values and four easing controls (1 to 1.15 to 1 to 1.15 to 1, across the
observed 0–10 second intervals), with deterministic monotone time inversion.
Different graph versions remain blocked. No original template is redistributed.

Audio Visualizer Turbulence now recognizes the exact resource and its observed
installed defaults: RMS band 0–5000 Hz, threshold 0–0.32, sensitivity .85,
intensity .5, compressor-ratio default .33 and audio type 0. A native periodic
wave warp uses the programme audio graph RMS with an explicit power response
of .33 and source-time phase; this is a native comparison, not reproduction
of the vendor audio compressor or shader.


### Installed Dark Spell and Film Glow Leak resource sequences

Explicit local bindings for resource graph and actual media are required:
`effect-graph:<effect-id>`, `effect-overlay:<effect-id>:color`, and
`effect-overlay:<effect-id>:second` (Dark Spell 03) or
`effect-lut:<effect-id>` (Film Glow Leak). Complete installed graph fingerprints
and observed auxiliary resource chains are validated. Dark Spell 03 references
two visual textures with loop set true; the native sequence uses screen then
multiply, labelled a comparison of the vendor's numeric blend controls, with
no audio decoding because its graph connects only texture outputs. Film Glow
Leak references one vertically stacked colour/alpha video and a local tiled
512×512 LUT; the native sequence uses the observed upper colour/lower black-
white alpha, screen comparison, then the LUT at authored Filter strength.
These normalized visual comparisons are not claimed to match proprietary blend
or resolution-adaptation kernels. The new bounded `sequence` clip stage expands
to ordered native graph nodes, preserving every pin and source alpha. The
single-video graph supports RGB or stacked vertical colour/alpha layouts,
normal/screen/multiply blend, and exact clip-time looping.

### Filmora Gaga mirror repeat comparison

The observed Gaga resource (42069, exact resource marker and integer alpha) uses the native ordered optical graph `mirror_repeat_2x2`: two horizontal repetitions of the full input, a vertically reflected upper row, and an upright lower row. The installed silent preview establishes the layout; the authored alpha is retained as the premultiplied optical mix. The native comparison supports odd dimensions, transparent inputs and deterministic seeks. It does not reproduce the proprietary shader or establish original-editor pixel parity. Unknown metadata, parameters and animation are rejected.

### Vlog animated mask transition

The exact My Daily Vlog Vol2 Pack Transition 02_L0 resource (119113) is supported by an explicit media-map entry `transition-mask:B9DE5D35-4C24-489A-A656-822DB775B1AF` pointing at the installed local 1920×1080 25 fps 50-frame mask. Its pinned SHA-256 and presentation geometry must match. Its actual red channel progresses from black to red; red coverage (not grayscale luminance) selects the incoming surface. The animation is sampled at the exact normalized authored transition fraction, with unmodified endpoints and premultiplied alpha. With an edge transition the second input is transparent, preserving the existing underlying tracks; disjoint pre/post declarations remain ordered. Native comparison only, not vendor shader or verified original-editor pixel parity. The file is not redistributed.

### Keyed-subject contour effects

Human Border, Flashing Outline 7 (Beam Edge Flow FireAfterimage), and Burning Outline 5 (Beam Saber Energize) have explicit native comparisons using ordered original-alpha contour, gradient paint, core, glow and composite graph branches. Each actual Dmitri guitar source has an authored active ChromeKeyV2; the candidate refuses an active subject contour without a validated source matte in that clip's BasicFollow chain. Actual silent source sample key results preserve the guitarist and guitar. The original matte, rather than earlier expanded effect alpha, drives each contour. Declared color/width/blur/feather and dynamic controls are retained as native comparison inputs and evidence. Flashing uses a deterministic source-clock palette pulse; Burning uses a warm pulsing glow and retains the authored radius, duration, feather and segment, with the documented native period bounded to 0.125–60 seconds. These are not reproductions of vendor accumulated temporal afterimage or distorted fire shaders; original-editor output parity needs visual verification. No vendor shaders or media are bundled.

### Morph transition comparison

The observed Filmora morph resource 39181 and exact marker/direction map to a native `coverage_morph` graph join. It aligns two coverage bounds using an interpolated affine shape and premultiplied blend, or contracts an outgoing subject into its own coverage centre for an authored one-sided edge with transparent counterpart. A bounded foreground-contrast registration is available for opaque inputs with approximately uniform borders. Unlike a plain dissolve, separated silhouettes move to a shared intermediate position; exact endpoints remain unmodified. The observed Dmitri PNG has a post-edge transition and a subsequent compound clip. The edge comparison is against transparency, not an invented overlapping source. No claim of dense optical-flow, vendor shader, or verified original-editor parity is made.

### Glitch sound-effect transition

SFX Trans Glitch 02 (resource 34783374, exact direction 2 marker and type-2 VolumeGain) maps to an ordered native RGB-separation edge transition and a separate PCM audio-graph contribution. The local preview shows offset colour channels; the declared manifest names `4.mp3`. Supply the installed local file using media-map key `transition-audio:3EFA3A80-BA33-4078-B112-C3788B4B86BD` and a selected-stream decode receipt via `transition-audio-decode:3EFA3A80-BA33-4078-B112-C3788B4B86BD`. Prepare the local MP3 with the existing selected-stream audio decode tool (stream index 0); its source fingerprint, decoded PCM and receipt must validate. The native comparison fits the complete decoded waveform to the exact authored transition window using bounded varispeed, not pitch-preserving stretch, and retains authored gain in the audio effect graph. Existing programme rate/layout stay authoritative; the normal explicit sample-grid and rate-conversion profiles apply. No audio is silently dropped. Nested sound transitions are explicitly blocked until compound audio occurrence routing is implemented. This is a native visual/audio comparison rather than a claim of identical vendor timing, pitch or shader. No local media are bundled.

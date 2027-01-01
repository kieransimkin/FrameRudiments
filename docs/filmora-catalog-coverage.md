# Installed Filmora effect and transition coverage

The Filmora project importer now has a read-only installed-resource inventory
and a native-comparison graph entry point. It keeps several distinct evidence
levels rather than claiming that similar effect names prove identical output:

- installed built-in, downloaded render payload, downloaded metadata, or
  cached online listing;
- an existing WFP comparison registration, a conservative built-in identity
  comparison, a native visual/audio comparison only, or an unmapped item;
- a separate pinned-asset/mask requirement;
- per-project and per-reference-render output parity, which remains unverified
  until actual Filmora exports have been compared.

Run the audit on the computer that has Filmora installed, selecting the actual
versioned application directory and its roaming profile:

```powershell
uv run framerudiments-import audit-filmora-catalog `
  --install-root "$env:LOCALAPPDATA\Wondershare\Wondershare Filmora\15.7.20.21613" `
  --profile-root "$env:APPDATA\Wondershare\Wondershare Filmora" `
  --output filmora-catalog.json
```

The SQLite connection is read-only and only reads public resource catalogue
columns, not custom/user/account records, resource download URLs or credentials.
Resource identity is deduplicated by type and numeric ID; conflicting identity
is explicitly recorded. No vendor shaders, binaries, media or remotely listed
effects are downloaded, copied or executed. Built-in descriptor fingerprints
are from small configuration metadata only. The catalogue covers the local
application's observed resource directories and its cached provider listings,
not an assertion that every listing is currently licensed or available.

To generate an ordinary native effect graph for a registered comparison:

```powershell
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry resource:2:1668922 --progress 0.5
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry builtin:video-effect:Cartoon
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry builtin:audio-effect:echo
```

The result is an existing EffectGraph or AudioEffectGraph specification, not a
separate renderer. The native timeline and effect-graph clocks and beat timing
remain authoritative. Optical combinations are ordered DAG connections. Audio
uses only existing audio-DAG primitives with explicit native comparison defaults.
Presets requiring particular original LUTs, matte assets or sound resources are
not silently replaced with arbitrary files.

## First observed installation coverage

The inspected Filmora 15.7.20.21613 installation returned 11,892 distinct local
built-in and resource-catalogue entries (including non-effect resource types),
with 48 downloaded standard transitions and 21 built-in video transition
directories. All 48 downloaded standard transitions have a native comparison
or an existing pinned-asset route; nineteen built-in transitions have native
comparisons. MaskBlend requires an explicit mask graph rather than a two-input
transition; fade2 and the AI Smooth Transition remain open pending source
evidence. The downloaded Glitch SFX resource uses its existing original-audio
binding. Nine built-in transitions additionally admit the existing optical
comparison WFP profile when their installed GUID, catalogue ID/slug, standard
metadata, flags and controls all agree. This is not an observed instance or
vendor-kernel parity claim.

The same catalogue now routes the independently implemented Boris/NewBlue
visual comparison families, 87 built-in video effect families/variants,
and 18 built-in audio presets into already existing native nodes. Actual
coverage counts can be regenerated on the installed application, and differences
between version snapshots should remain visible rather than silently changing
a candidate. Expand the registered maps with reviewed installed metadata and
reference tests; only add a new native primitive when none of the existing
effect graph, optics, audio graph, segmentation or asset-binding infrastructure
can express the desired operation.

## Downloaded effect expansion and original asset reuse

A second local audit identified 44 normal colour/alpha video pairs explicitly
declared by installed `filter.xml` and single-layer `.ml` descriptors. Every
pair had matching nominal dimensions, rate and frame count; this is not a
claim of full PTS equality until the selected comparison runs through the
existing native pinned-overlay validator. Other blend codes, multiple layers
and ambiguous layouts are left unresolved. Local cube LUTs explicitly declared
by filter descriptors and 25 built-in cube files use the existing pinned LUT
renderer. The inspected 25 built-in and five downloaded cubes have bounded
unit-domain 3D tables. No original overlay video or colour lookup table is
copied into the repository.

To preview a selected original asset, pass its explicit original root:

```powershell
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry resource:4:1629572 --profile-root "$env:APPDATA\Wondershare\Wondershare Filmora" --progress 0.5
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry "builtin:colour-lut-file:Cool Film" --install-root "$env:LOCALAPPDATA\Wondershare\Wondershare Filmora\15.7.20.21613"
```

Existing WFP asset registrations retain priority in the coverage ledger;
recipe-based local assets are revalidated at preview time against the exact
descriptor hashes. The native overlay index proves actual PTS/frame geometry
and hashes; the native LUT loader verifies the cube encoding and unit bounds.

The expanded typed resource-ID/slug comparison map records 209 installed
procedural identities: 163 optical, 29 subject-matte and 17 programme-audio
families. A subject comparison requires an explicit reviewed source matte
(`--source-matte`) and uses the native matte DAG node, never an implicit
segmentation download. Programme-audio comparisons reuse the existing master
audio-DAG visual port and ClipOpticalStack audio binding, preserve audible
PCM, and return the native linked graph/stages; they are not claimed to
reconstruct the original vendor spectrum algorithms. Temporal native optics
with elapsed phase sample the explicit clip clock. Existing static and
previously observed WFP controls remain unchanged.

### Clip motion and native geometry animation

The inventory distinguishes named legacy motion references, installed numeric
motion templates, downloaded version-2 motion descriptors, and separate
AnimationNew, AnimationKeyFrame and PanZoom inventory groups. Named references
have independent native comparisons; they are not claimed to contain vendor
curves. Numeric descriptors are hash-pinned to their local installed metadata.
The adapter preserves key values and actual source clocks, including the final
frame hold of downloaded presets, and uses the existing exact geometry and
opacity envelopes. Unknown interpolation semantics are explicitly treated as
linear endpoint comparisons rather than claiming equivalent proprietary curves.
Zero scale endpoints are represented by invisible native geometry.

At known BPM, specify the duration and absolute programme anchor in beats:

```powershell
uv run framerudiments-import filmora-catalog-graph filmora-catalog.json `
  --entry "builtin:clip-motion:Zoom In" --install-root $install `
  --duration-beats 4 --start-beat 16 --canvas-width 3840 --canvas-height 2160
```

The returned placement and animation belong to the existing video-clip geometry
path; there is no separate motion renderer. Clock-time durations remain
available for footage without a tempo. All comparisons remain unverified for
exact Filmora output parity.

The AnimationKeyFrame folders use the same native keyframe adapter as legacy
clip motion. AnimationNew motion folders additionally pin the local info,
parameter pointer and referenced numeric payload, distinguish in/out/loop
categories, and preserve the declared source duration. Opaque algorithm,
text-character, transition and MG2D references are not mislabelled as numeric
geometry. PanZoom normalized crop descriptors are separately supported: x, y,
width and height are checked on the common source clock, then converted to
33 exact rational affine samples for the native geometry envelope. This is a
sampled crop comparison, not a claim about proprietary interpolation. The
downloaded Arc Slide In and Film Roll In use existing native optical graph
comparisons at explicit preview progress. Other shader motion presets still
need independent scene evidence.

AnimationNew also contains explicit transition references and algorithm IDs.
The reference adapter pins the installed info, parameter pointer and selected
JSON payload. Fourteen in/out pairs resolve to the existing transition
registry and render a one-layer entry/exit as a native transition to or from a
transparent copy of that same layer. The existing beat timing supports a
programme beat anchor, with explicit clock-time progress ramps as a fallback.
Directional insertion uses the native wipe, and ordinary insertion and roll
use native geometry envelopes; roll returns one authored period for reuse.
These are named native comparisons, not proprietary algorithm parity.
Explicit None descriptors use the unmodified source. Character and MG2D
references require actual character layout/animation semantics, not a generic
full-frame motion substitution.

Character and MG2D catalogue references now resolve to native timed subtitle
style patches. A reusable `unit_animation` style applies deterministic glyph
or word transforms, opacity, blur, stagger, directional/centre/random
ordering, wave or alternating movement, and independent entry/exit timing.
It reuses the existing pinned-font text layout, shaped-row fallback from
type choreography, vector supersampling, and fractional alpha placement.
Unchanged visible endpoints use the original native text render exactly.
Unsupported rich text appearance combinations are rejected rather than
discarding appearance controls. Complex shaping retains the whole shaped row
rather than splitting ligatures, marks, or bidi text.

The 16 character XML references retain observed numeric control metadata;
the 51 MG2D named references use independent native glyph/word motion
comparisons and retain their opaque reference IDs. These are not claims
that Filmora's proprietary character timing or MG2D algorithms are identical.

Given a known BPM, generate the style patch with `--duration-beats 2
--start-beat 8`. Apply the returned `style_patch` to a native
`timed-subtitles` style with its pinned font, text box and appearance.
Without known BPM, `--duration-seconds` uses cue-relative timing; exit
animations finish at the cue end. This adds no separate lyric renderer.

A further 42 installed audio-effect names resolve to native DAG comparisons:
room/echo dry/wet branching, tonal filters, linked dynamics, chorus, stereo
Haas, channel mapping, ring modulation, tremolo, stereo rotation and fade.
The catalogue reuses the audio DAG and its existing sample-clock controls.
Use `--audio-channels 2 --sample-rate 48000 --bpm 142` for a stereo musical
comparison (creative modulation periods and fades use beats; physical room
delays retain milliseconds). Exact native graph state survives chunk
boundaries. These are independent comparisons, not Filmora filter parity;
the tonal speech/hiss filters do not claim learned denoising or enhancement.
Pitch-shifting, sidechain ducking and specialised cleanup require separate
native implementations or verified existing tools.

The generic pitch shifter and eight voice-change names now use the native
dual-window granular pitch processor. The generic pitch preview uses +4
semitones (the installed descriptor's neutral default is 0); voice-type
IDs do not encode an observed semitone, so the per-name settings are
independent native choices. Click removal uses a causal isolated-spike
processor with a detection multiplier of 8 and bounded 10-sample predictor.
Speech enhancement, rain/wind and reverb-denoise names have conservative
native spectral/dynamic comparisons, not claims about proprietary neural
cleanup, source separation or blind dereverberation. Audio ducking now binds two explicit upstream audio DAG branches:
the programme and detector. The catalogue master graph declares the
`clip:programme` and `clip:detector` port names; bind those to the corresponding
real clip IDs in the mix. Detector audio is audible only if the graph
explicitly sums it back in. The ordinary mixed input remains available.

Built-in colour filters additionally bind local alpha-only descriptor
textures using the existing pinned LUT graph node. The Ash-family 64-step
tiled RGBA tables require fully opaque alpha; 256x1 RGB tables and 256x3
explicit R/G/B row curves use a native per-channel lookup preserving the
source alpha. Only descriptor-approved table files are selected, with exact
local config and asset hashes; no vendor shader is read or executed. The
catalogue distinguishes single-table comparisons, descriptor-ordered curve
chains, and partial colour-component comparisons that retain a list of
unmapped textures. Complex filter/lighting controls remain separate.

Downloaded ContrastTwo uses the same native tiled RGBA table path. Its
GPUFilter XML must point to the actual local config with a matching GUID,
one declared Ash-family texture and alpha-only controls; both descriptors
and the selected LUT are pinned.

Fifty further installed visual descriptors resolve to independent native
effect graphs. The exact local config/GUID and observed default controls
are recorded, and revalidated at selection. Caption plate animation/glow
uses native geometry, optical blur and alpha-derived styles; camera shake
uses existing phase-shake, RGB split and directional blur; background
blur bars use native composition; 3D plate movement uses the existing
plane projection; wave/turbulence, light, grading and texture effects use
existing graph operators. Subject and face effects need an explicit source
matte and blend the processed branch against the original image through the
native matte transition. No new segmentation model is implied. These
sampled native comparisons do not claim proprietary Filmora effect parity.

### Explicit interactive and mask controls

Six additional built-in entries are fingerprinted from their actual root
configuration files or `Data/data.xml` filter identities. The Light adjustment
uses the existing full colour-correction node (native exposure in stops, six
bounded tonal controls). Cursor spotlight and magnification use existing
ellipse matte, colour overlay, outline, optical magnification and composite
nodes with explicit pointer coordinates in target canvas pixels. The cursor
position is not guessed from the vendor placeholder coordinates. Ratio Crop
uses the existing optical mask family with a rectangular shape and normalized
ROI; other numeric crop preset codes are not inferred. ImageMask and ShapMask
require an explicit same-sized luminance matte supplied through the existing
matte graph port. These are native comparisons, not output parity claims.

Use `--visual-controls controls.json` to supply an object of values for the
inspected descriptor, for example
`{"iMouseX":640,"iMouseY":360,"Radius":0.12}` on a 1280×720 canvas.
The default Light/ROI comparison preserves its source when all adjustments
are neutral; missing pointer or mask input fails rather than returning a
misleading effect. Descriptor changes or unrecognized controls fail validation.
The remaining opaque vendor descriptors (Aibao, AmPlash, Baltan, DelayGrab,
Sequence 1 and 2) are not assigned invented shader semantics; BaseFilter is
an inventory container requiring separate child enumeration.

### Default transitions, mask presets and nested utility effects

All four installed default transition folders now use fingerprinted local XML
identities: default/numbered dissolve, fade through black, and flash through
white. The white dip joins the native transition operator family, retaining
exact endpoint frames. MaskBlend in both the transition and video-merge
catalogues uses the existing three-input matte transition with an explicit
matte provider, never an unannounced crossfade.

The 19 installed legacy and modern mask presets are separate catalogue entries.
Geometric defaults are read from the installed JSON parameter list; the
existing optical mask family renders circles, rectangles, hearts, stars and
single/parallel lines. Their normalized geometry is a native approximation,
not verified against the vendor renderer's scale or feather units.
None preserves the source exactly. Drawn, imported and AI mask presets need
a caller-supplied matte, because the installed entries contain placeholders,
not completed user masks. No placeholder image path is opened.

BaseFilter is now classified as a container, and all immediate child
directories are enumerated in a separate nested-video-effect group rather
than conflated with ordinary selectable built-in effects. Eighteen
identity-pinned utility comparisons use the existing Gaussian/bloom filters,
optical blur, chroma key, geometry, matte, layer styles, warp and copy nodes.
These cover the named utilities, not arbitrary encrypted vendor kernels or
unobserved controls. Other nested descriptors are retained as unmapped
inventory with local hashes. All routes remain distinct from WFP and
cross-render output parity.

### Installed audio transitions

Six installed audio transition/mix descriptors now have exact local identity
and metadata fingerprints. The native comparison implements edge fade-in,
constant-gain crossfade, constant-power crossfade, exponential and logarithmic
crossfade, and a two-input sum. Crossfades operate on two explicit aligned
audio DAG clip ports, not an implicitly mixed programme; nonlinear ones use
separate outgoing and incoming gain branches followed by the native sum.
Analytic comparison curves have exact endpoint gains and up to 65
bounded rational envelope keys, rather than claiming the vendor's
unobserved transfer function. All graphs use the native sample clock;
`--bpm` and `--duration-beats` select beat timing (two beats by default
with a known tempo). Explicit seconds remain available. The native audio
mixer and original graph execution handle PCM and channel alignment. The
ambiguous audio_dealiasing descriptor remains unmapped.

### Installed colour-adjustment presets

The 29 installed ColorAnd3dLutPreset/default entries contain actual numerical
colour adjustment controls, not independent cube files. The catalogue now
fingerprints their version-specific configuration and reuses the existing
Filmora SDR slider and selective HSL mapping at full native correction
strength. Positive and negative vignettes are ordered native optical nodes;
the observed vignette exposure is represented by a separate native exposure
adjustment. The fixed Filmora hue bounds and neutral auto-colour controls
are checked explicitly, not mistaken for a newly generated LUT. Unknown
controls, changed feature flags, nonempty LUT paths, altered hue bounds or
unobserved vignette roundness are rejected instead of being dropped.
The resulting native adjustment and vignette transfer functions remain
comparison approximations until measured against Filmora exports.

### Default effects and core/service utilities

Additional installed service descriptors are identified by their exact
local GUID or unique service name and fingerprinted. The three default
audio adjustments reuse the existing audio-DAG comparisons (including
explicit programme/detector branches for ducking). Native optical,
matte, compositing and layer-style nodes provide the default advanced
effects, core crop/transform/track-matte/panoramic comparisons, default
geometric and externally supplied service mattes, flips, motion,
alpha-plate fill/stroke/shadow, and normal two-source blend/overlay.

A source-matte is explicit for segmentation, custom/AI/text masks and
track mattes. Background replacement additionally requires the caller's
second source. Hair segmentation is a matte component only, not a
comparison of the unidentified vendor hair-rendering kernel. Text and path
style comparisons apply to an already rendered alpha plate; no
placeholder font, user path, or background file is opened. Static
crop-to-fill and transform comparisons permit bounded `--visual-controls`
overrides for the named geometry controls. Animated source crop/motion
continues to use the existing native geometry animation infrastructure.
The unaudited vendor mode enumerations and nondefault controls are not
claimed; all comparisons remain distinct from WFP and output parity.

### Audio visualiser comparisons driven by actual audio DAG outputs

Thirty-five installed nested visualiser descriptors now bind to a native
rudiment layer and native audio effect graph together. The audible
programme passes through unchanged; separate parallel Biquad bandpass
branches publish their real post-graph RMS through the existing causal
visual-output capture infrastructure. The new generic
`audio-graph-bands` motion binds ordered explicit named ports to
`graph-band-display` rudiment geometry (bars, dots, line, radial bars,
ring or radial dots). The compositor samples the latest completed
programme bin, including explicit programme time in repeated excerpts.
It never synthesizes a fake signal or uses the video frame number as audio.

Use the returned `audio_effect_graph` in the programme audio mix and
`rudiment_layer` in the native project layers. The current per-graph
visual port budget admits up to 16 separately measured bands; the
display may interpolate up to 256 geometry elements to retain the
installed preset's observed count. Frequency intervals, measured port
count and requested/display counts are explicit in the comparison plan.
This is a filter-band view, **not** an FFT or calibrated StemLab spectral
measurement. The original StemLab Fourier spectrum renderers still
require their own calibrated recording. Unresolved subject-contour
visualizers and ambiguous non-geometric descriptors remain separate.
The installed gradient stop palette, alpha, intensity and frequency
ranges inform native comparisons, not exact vendor-rendered parity.

### Explicit moving bubble masks and texture animation

The two installed VertMovingBubbleMask descriptors are identified by
their exact local names and GUIDs. Both expose native explicit circular
mattes with authored centers, pixel radii, signed vertical travel and
inversion. Existing path ellipse nodes form the circles; the existing
ordered matte max-union preserves overlapping coverage and source alpha.
Offscreen circles are omitted, and an empty moving mask is transparent.
No vendor geometry, path timing or variant defaults are inferred.

TextureAnimation has no selected texture, cell sequence or timing in
its installed descriptor. The native comparison returns a sprite-layer
plan with an explicit digest-pinned local sheet, grid dimensions, width,
center and beat-clock cycle. The existing SpriteSheet and BeatSpriteLoop
validate and render the sequence. The caller chooses a source or
continuous beat clock; there is no second animation engine or invented
frame rate. Vendor UV rules and pixel parity are not claimed.

### Explicit animated image and overlay plates

AE Bodymovin Json Node and Animated Overlay pin the exact installed JSON
alongside their descriptor. Both use the existing native corner-pin
sampler, compositor and matte graph, with the shared cubic Bezier time
easing (including authored overshoot). The supported single-plate subset
samples position, anchor, scale, rotation and opacity, with spatial cubic
tangents. AE uses the existing native perspective camera and requires an
explicit camera FOV and caller-supplied image plate; the referenced
installed image is absent. Animated Overlay requires caller-supplied
colour and mask frames and an explicit mask channel; its installed
descriptor leaves media paths blank. Neither automatically loads assets
from the JSON. Plate inputs fill the source canvas; the declared layer
size and anchor define the resulting projected footprint. Progress
samples the declared composition frames from the first to last visible
frame at matching aspect ratio. Vendor playback speed, auto-orientation,
spatial arc-length, blur, camera and pixel parity remain unverified.

### Explicit AI portrait, background and pose services

The installed ai_background_effect and ai_portrait_effect descriptors have
no authored visual parameters. Their native comparison uses the existing
premultiplied masked-mix node: the supplied processed plate affects only
the indicated background or subject as defined by the supplied alpha matte.
The portrait transform descriptor is nested one directory deeper; its
observed position, scale, rotation and portrait opacity controls bind to
the existing matte, transform and opacity nodes. No implicit subject
detection, hidden model, background reconstruction or shadow selector is
invented. The two-point pose-binding comparison fits an explicit pair of
source and target points in pixel metric and uses the existing transparent
corner-pin and compositor. It deliberately does not guess vendor pose
indices or BindingType enums. ai_combine_effect_end is inventoried as a
workflow boundary, not falsely counted as a standalone rendered effect.

### Installed path shape library

The path_shape directory contains two ordered local manifests and twelve
shape descriptors (seven normalized presets and five end-marker glyphs).
The comparator verifies the exact manifest-selected local names and all
SHA-256 digests, reads normalized points and paired cubic handles, and
adapts them to the existing native path topology. Preset handles belong
to vertices; the installed endpoint circle stores paired handles on
each arriving segment. Endpoint coordinates are fitted to explicit
caller bounds; vendor automatic glyph scaling and orientation are not
guessed. Curves are tessellated into the native 128-vertex budget with
up to 32 samples per cubic. A reusable closed-path fill uses the existing
antialiased signed polygon coverage; open paths and explicit outlines
reuse the existing physical-width path stroke. No vendor asset is
redistributed, and output parity and marker placement remain unverified.

### Downloaded control descriptors

Eight additional downloaded entries are bound by exact resource type, ID,
slug, filter XML and matching GPU configuration GUID and name. Copy and
None relight preserve source bytes; AI Mosaic None is an explicit empty
face selection, not a learned face detector. Allpurpose Adjust and Position
use native SDR colour/hue correction and normalized affine geometry;
ResolutionAdaptation exposes the declared grid through the existing
nearest-grid comparison, without claiming the proprietary resampler.
Allpurpose BlendMode requires an explicit caller-supplied straight RGBA
overlay and named native blend mode, avoiding the placeholder texture and
unverified numeric vendor enum. Lut Color Filter uses its actual local
tiled colour table through the existing pinned LUT loader, then native SDR
controls. Observed descriptor defaults remain recorded; their precise
vendor transfer functions and effect ordering remain unverified.

### Paired video overlays with explicit native blends

Four more installed downloaded overlays have exact observed non-normal
XML blend-code pairs: Music Pack Overlay 11, 12 and 14 (0,6) and Strong
Glitch (8,0). These are recognized by descriptor GUID and code pair;
their two local video streams must still pass the existing complete
presentation-timestamp and frame-geometry validation. No vendor numeric
blend semantics are assumed: select a named native blend using
`--visual-controls` (for example `{"blend_mode":"screen"}`). The
pinned overlay now supports the full existing native SDR colour-blend
family while preserving its independent grayscale video matte and source
alpha; normal/screen/multiply retain the previous exact paths. The asset
decoder selects only visual frames and does not use audio streams.

### Downloaded multi-aspect video overlays

Eternal Hearts Overlay 11 and Music Visualizer Overlay 01 declare local
16:9/9:16 and five standard aspect variants, respectively. The selected
visual file is resolved from the exact manifest and target canvas aspect,
never from an arbitrary filename or nearest aspect. Actual local
video dimensions contain equal-height colour and lower luminance-matte
planes; the existing native stacked overlay decoder checks that the
colour half matches the declared canvas aspect. Select an explicit named
native blend; numeric vendor selectors 100 and 101 have not been
reconstructed. The preview uses visual frames only, with no audio access.

### Downloaded lighting and 3D slideshow motion components

Yellow Purple Light preserves the exact descriptor's eight light slots,
named Point/Directional and Both/People/Background selectors, colours,
positions and numeric ranges. The native alpha-preserving gradient
overlay uses radial or directional screen-light falloff, with selective
branches through the existing explicit matte graph. Unknown vendor
highlight transfer is rejected; no inferred normals, hidden model or
depth is claimed. Radius, distance and intensity are native comparison
units rather than a proprietary relight shader reconstruction.

Three downloaded 3D Slideshow motion shaders and Slideshow Style 3
have no authored endpoint curves in their local metadata. Their native
comparisons require two explicit perspective poses and use shared
quintic time easing, geometric scale, transparent plane projection and
native blur/glow components for Style 3. Speed is recorded but not
interpreted as a vendor clock; progress is normalized shot time. The
native graph does not pretend different opaque variant names supply
unobserved transforms.

### Downloaded PNG animation and external AI templates

The Aesthetic Music Player Effect 05 descriptor declares 125 frames at
25 fps, while its installed folder contains 250 individual RGBA PNGs.
The native comparison samples only the declared first cycle; the role of
the additional 125 files and proprietary procedural rectangle/glow controls
is unverified. A hash-pinned single RGBA plate uses the existing overlay and
fractional transform implementation, retaining its alpha and aspect ratio
without copying the sequence or reading audio.

Planet in Hand is an identified one-image external image-to-video workflow
boundary, not a native shader. Smooth Transition declares two image
endpoints; an explicit native strong edge-mesh comparison is available,
not a reproduction of generated hair motion. Neither calls external
services, transfers images, nor claims vendor output parity.

### Core and plugin descriptors; reference-only effects

The installed four chroma plugin variants now expose native RGB24
chroma-key comparisons, using the same mapping as source-clip import.
The packed V2/V3 unselected colour sentinel requires explicit RGB input;
legacy offset and unverified mode/shadow transfer functions are not
guessed. Core LogRestoration and the LUT plugin require an exact local,
hash-pinned LUT and declared encoding; AlphaTransition requires an
explicit source matte. These are native component comparisons, not
proprietary shader pixel equivalence.

The six opaque video shaders (Aibao, AmPlash, Baltan, DelayGrab, Sequence 1
and 2), fade2 and audio_dealiasing are identity-checked and labelled
reference-required rather than counted as native coverage. Their
metadata contains insufficient render semantics or media to reproduce
their behavior; actual controlled Filmora reference renders are needed.

### Nested colour plugin components

AdjustColor and AdjustColorV2 are separately inventoried as component
containers; each exact local descriptor receives its own comparison row.
Eleven components use the existing SDR colour and fixed named hue bands,
native vignette/clarity and digest-pinned LUT graphs. Only declared numeric
controls with native meaning can be supplied. Unmapped flags, alternate
hue interval boundaries, custom colour selectors, skin protection,
contrast pivot, white-balance slope/bias and unknown clarity kernel factors
are retained in the audit but rejected as overrides. The native graphs
are component comparisons, not a reconstruction of vendor processing order,
flag semantics or proprietary kernels.

### Background-fill plugin components

The installed BackgroundFill group exposes six native comparisons:
copy, box blur, directional blur, radial focus blur, directional grain
blur and independent alpha-safe RGB channel blur. Radial spin and the
new radial zoom mode share fractional smear sampling at a user-selected
centre; a named native mode is mandatory instead of guessing the vendor
Type enum. Grain Smoothness remains unverified, and channel blur radii
are bounded by the existing native implementation. Beam Eclosion has
insufficient independent render semantics; its exact descriptor is
recorded as reference-required.

### Utility plugin components

Eleven exact installed Utility descriptors expose native corner pin,
crop/matte, independent rounded corners, supplied face replacement
and image/path masking, mosaic, solid border and two tilt-shift modes.
Crop zoom and duplicate Mosaic/Border descriptors reuse the existing
core/service comparison paths. Image and shape masks take explicit
native pose/path inputs instead of guessing unavailable profile/ROI
semantics, and Face Off requires both an explicit face matte and
replacement plate (no automatic vendor face tracking claim). Mask
channel selection is explicit. Rounded corners use the shared native
polygon coverage renderer and independent physical corner radii.

### Timeline plugin components

Twelve exact installed descriptor identities are preserved. Six native
comparisons use the existing graph: Auto Enhance / V2 (alpha-preserving auto
levels with amount), explicit named Blend (two source plates), Drop Shadow
and Inner Shadow (explicit native pixel offset, blur, strength and RGB colour),
and exact red/blue channel exchange (alpha preserved). The four internal
inner-shadow passes and two lens-correction variants are reference-required:
their pass formats, lens calibration and vendor units cannot be inferred
from control names. A comparison is not Filmora pixel-parity evidence.

### CommonFx plugin components

44 exact descriptor fingerprints from Filmora 15.7.20.21613 become individual
catalogue entries. 15 native comparisons use explicit matte, layer-style colour
and gradient paint, SDR colour wheels, selective HSL, six cross-property curves,
RGB Bezier curves, supplied paper plate, quarter-turn transform and sharpening.
The graph accepts native coordinates and controls only; the proprietary encoded
curve strings, calibration, AR/face tracking and opaque component passes are not
interpreted. Other components remain reference-required rather than being falsely
reported as supported. The same existing effect graph renders every comparison.

### AiEffect plugin components

All 27 exact installed AiEffect descriptors are independently recognized.
Fourteen comparisons use an explicitly supplied subject, animal, skin or
semantic-region matte (including RasterMoves segmentation output); no model
or vendor mask is implicitly inferred. Existing matte, alpha-derived outline,
grain, background blur and composite nodes implement the native comparisons.
The sequence-frame comparison uses pre-positioned, same-canvas supplied
background, behind-subject and foreground plates. Edge expansion, feather,
colour, strength and opacity use explicit native units. Remaining proprietary
model outputs, landmark/pose tracking and unknown passes need references.
This is graph-level compositing support, not model-output or pixel parity.

### Aurora combined colour plugin

The exact installed Aurora description contains 123 indexed parameter entries
(including two distinct controls named amount). The fingerprinted catalogue
comparison accepts explicitly ordered native colour correction, colour wheels,
tone curves, sharpening, vignette, auto levels and pinned LUT stages. Ordering
is expressed by actual EffectGraph edges; the proprietary colour-match
coefficients, internal flags, custom hue boundaries and unknown stage order are
not guessed. The comparison is not an exact Filmora output claim.

### Downloaded visual plates

The installed Pattern Background 09 RGBA PNG and three VP9 alpha WebM
elements (Cool Subscribe And Like 08, Thanks For Subscribing 11, Party Animals
09) use the same native pinned overlay node. The existing presentation index
selects an exact frame; tagged VP9 alpha is explicitly decoded with libvpx-vp9
rather than silently discarded by the default RGB decoder. Fractional native
pose, aspect-preserving fit, mix and source-over blend are explicit. Existing
filter overlays retain their input-coverage semantics. No audio is decoded,
no source assets are copied, and vendor timing/layout parity is unverified.

### Remaining downloaded title and subject effects

AI Horizontal Blur recognizes its exact GPU descriptor and renders an explicit
asymmetric native pixel grid through a supplied alpha/luminance segmentation
matte, feather, opacity and reverse. Vendor Strength/FaceMosaicID calibration
and tracking are not inferred. Basic 1 and Subtitle 3 retain their exact 25 fps
125-frame clock, one/two caption-slot identities and source transform metadata;
explicit pinned native styles and replacement text produce ordinary
timed-subtitle layers. DJ and Explosive thumbnail templates are recognized
reference-required boundaries, not guessed face tracking or thumbnail rendering.

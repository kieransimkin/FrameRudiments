# Project format v1

The [`sam_matte` node](sam-matte.md) tracks a named subject on the output of
any upstream node. Route its alpha to one or more downstream mask inputs.
The [`ai_redetail` graph node](ai-redetail.md) accepts one RGBA image and
up to eight optional masks. Choose [a full generated background](ai-redetail.md#reimagine-a-background)
with `ai_mode: "reimagine"` and `ai_reference: "plate"` for a locked shot.
Use `ai_ramps` for independent strength, structure, detail and prompt blend
envelopes in seconds or beats. [Generate between prompts](ai-redetail.md#generate-between-prompts)
with `ai_prompt_mix` and choose independent `ai_structure_seed` and
`ai_detail_seed` values, sequences or motion bindings.
All three seed inputs (including shared `ai_seed`) accept decimals.
Both AI detail and `rastermoves_zoom` can use source-derived ControlNet guidance
under `refinement.options.controlnets`; see
[source structure guidance](rastermoves-zoom.md#keep-the-existing-image-structure).
The ordered selections carry model, strength, denoising window and Canny
thresholds. They do not add or repurpose graph input ports: optional AI effect
inputs remain masks. Existing structure/detail controls retain their meanings.
For example `1842.25` is a quarter of the way from 1842 to 1843 in noise space.
Seed sequences use `"interpolation": "linear"` by default. Choose
`"smoothstep"` or `"hold"` for easing or deliberate jumps.
[See the examples](ai-redetail.md#change-texture-while-keeping-the-shapes).
[Crossfade masks or images](ai-redetail.md#crossfade-two-masks-or-images)
using a dissolve transition with `progress_ramp`, beat `timing` or a motion
binding on `progress`. [Compare motion tracking on and off](media/ai-redetail.mp4).

[Optical effects, transition examples and speed keyframes](optical.md)

## Motion-interpolated footage

[Play the 60 fps comparison](media/video-interpolation.mp4). The upper ball holds each 15 fps source picture for four frames. The lower ball uses motion interpolation between those same pictures.

Prepare the clip once at the project rate. These commands turn a lower-rate clip
into a 60 fps prepared sequence and encode a standalone video-only MP4:

```sh
framerudiments interpolate-video input.mp4 --sha256 SOURCE_SHA256 --fps 60 --output smooth
framerudiments encode-video smooth/footage/frames.json --output smooth.mp4
```

For a music render, use the printed manifest path and hash in a Club Lens
footage reference. The project supplies the soundtrack. FFmpeg's minterpolate
filter estimates motion in both directions and detects scene changes. Fast
occlusion, fine detail and missed cuts can produce visible errors. The last
picture holds through its display interval. Rational rates such as 60000/1001
are supported. The prepared sequence limit is 12,000 frames and 2 GiB of PNGs.

## Exact-clock native video clips

A `video-clip` layer uses the pinned local native `VideoInput` decoded PTS
index directly, without preparing full-frame PNG sequences. The default neutral
layer accepts full-canvas coded video geometry, no display rotation, and a
forward 1x trim. It selects the previous decoded presentation at each exact
output sample instant. The clip interval is half-open and the original integer
tick edges are retained, even when not on the output frame grid. It never uses
an average source frame rate to choose a decoded frame or silently extends the
last picture beyond a verified container display extent.

```json
{"id":"clip-1", "type":"video-clip",
 "asset":{"path":"source.mp4","sha256":"<actual SHA-256>"},
 "ticks_per_second":10000000,
 "timeline_start":200000, "timeline_end":800000,
 "source_in":400000, "source_out":1000000, "stream":0}
```

This is an output-clock placement, not a beat or source-audio slice duration.
All tick fields are integers, and the timeline and source lengths must agree
exactly. A neutral clip on a 25 fps canvas in this example appears only on
output frame 1, with source time 0.06 seconds; no timeline edge is rewritten.
Audio remains the separately pinned project audio. The existing local FFmpeg
and FFprobe installations are used, and input bytes are verified by the native
video adapter. The layer supports opaque RGB decode, with optional explicit
`geometry` fields:
- `fit`: `exact` (default), `contain` (transparent letterbox), `cover`
  (centered clipping), or `stretch` (independent X/Y ratios).
- `scale`: positive [X,Y] multipliers applied after fitting.
- `offset`: fractional output pixels [X,Y] from the canvas center.
- `rotation`: authored degrees counterclockwise about the source anchor.
- `anchor`: normalized source edge coordinates [X,Y] (each 0-1), default
  [0.5,0.5]. The chosen source point maps to canvas center plus offset;
  fit, scaling and rotation apply around that point.
- `source_crop`: optional nonempty integer rectangle [left,top,right,bottom]
  within the full decoded raster. Source chroma key (if any) precedes
  cropping; fit and normalized anchor use cropped dimensions. The expected
  coded source size remains the full, uncropped dimensions.
- `opacity`: 0–1 layer opacity, not an encoded source alpha channel.
- `expected_source_size`: optional exact coded dimensions verified on load.
- `animation`: per-channel exact rational keyframes with an explicit
  `clock`: `clip` (elapsed edit time), `source` (media time including trim),
  `timeline` (output time), or `beat` (the native beat context).

For example, an authored two-beat fade:
```json
{"fit":"contain","animation":{"clock":"beat","channels":{
  "opacity":{"keys":[{"time":"0","value":"0","ease":"smoothstep"},
                      {"time":"2","value":"1"}]}}}}
```
Channels are scale_x, scale_y, offset_x, offset_y, rotation and opacity.
Unkeyed channels keep their static values. Imported raw clocks should retain
their exact time basis, not be snapped to the project's musical grid.
Native envelopes accept integer, decimal or rational values, clamp only
outside the keyed time interval, and support hold, linear, smoothstep and
explicit cubic Hermite interpolation. Hermite tangents are property units
per clock unit; outgoing and incoming tangents are required. A conservative
exact control-hull bound rejects potentially out-of-range geometry.
Sampling converts rational values to floats only at the native raster
transform.

The video layer also accepts top-level `blend_mode` from the existing SDR
colour blend catalogue (default `normal`). The blend operates against the
already-painted backdrop in native layer order, with layer alpha included.
An optional top-level `chroma_key` uses the existing native CPU chroma
matte **on the decoded source before fitting and animated geometry**.
For example: `{"key_color":"#00ff00","key_space":"rgb","tolerance":0.1,"softness":0.05}`.
Key colours, tolerance and softness must be explicit; optional existing
despill and edge controls retain their native meaning. Chroma input is
limited to 8,388,608 coded pixels. Only the last keyed source picture is
retained, reused while its geometry changes, and released with the clip.
It does not imply compatibility with a third-party editor's colour packing,
key-distance metric or default parameters.

The native associated-alpha affine renderer clips allocation to the visible
canvas; one transformed tile is cached per source ordinal and sampled
placement. Changes in animated geometry do not restart the source decoder. Non-square
known pixel aspect ratios and nonzero container display rotations are not
silently compensated. Color transforms, encoded source alpha/audio,
retiming and reduced adaptive preview require separate authored mappings. The bounded sequential decoder uses one owned FFmpeg process and one cached
source frame per active clip; repeated samples reuse the frame, backward seeks
restart by exact ordinal, and inactive clips release their decoders. It writes
no prepared frame folders. Source bytes are pinned at admission and verified
again at teardown and before successful export publication. See
[the sequential reader contract](video-io-m11-4.md#bounded-sequential-source-reading).
No parity claim follows from creating a native layer alone.

## Exact-clock native still-image clips

A pinned `image-clip` shares native video fit, transforms, optional exact
keyframe animation, opacity, source chroma key and alpha-aware blend modes.
It accepts a bounded single RGB/RGBA PNG, not an animated image or sequence;
explicit color interpretation is required for unsupported source metadata.
It preserves the integer source and timeline ticks but always reads the
same still image (a virtual media trim does not seek the file).

```json
{"id":"cover","type":"image-clip",
 "asset":{"path":"cover.png","sha256":"<actual SHA-256>"},
 "ticks_per_second":10000000,"timeline_start":0,"timeline_end":50000000,
 "source_in":36000000000,"source_out":36050000000,
 "geometry":{"fit":"contain"},"canvas_fill":"#000000"}
```

`canvas_fill` is an optional opaque RGB color across the output canvas.
On still, video and isolated timeline-group clips it may instead be
`{"mode":"source-blur","radius":20,"matte":"#000000"}`. The prepared
source is flattened against the explicit matte, centered-cover fitted
to the parent canvas and blurred with a bounded Gaussian radius in
output pixels (0–128). Foreground geometry affects only the sharp
foreground; clip opacity affects the combined fill and foreground, then
clip optics apply. No fill changes the programme background outside the
clip interval.
The fitted source is composited onto that fill before clip-level opacity
and blending; with no fill, unpainted pixels are transparent. Source alpha
is preserved by default; `source_alpha: "opaque_rgb"` explicitly discards
the source alpha channel, never implicitly. Pixel dimensions and file
identity are checked, the full source is loaded lazily on first activation,
and one rendered placement is cached rather than preparing frame copies.
Both source and tile are released when the clip becomes inactive.

## Prepared exact-sample audio mix

For a neutral editable PCM arrangement, prepare a pinned native audio source
from a manifest using `framerudiments-import mix-audio mix.json --output mix.wav`.
The manifest is separate from visual composition; the prepared PCM32 WAV remains
an ordinary native `audio.source` and its receipt can be pinned in
`audio.mix_manifest`. Source references are verified on admission and before
publishing native output, but only the prepared mix is consumed at render time;
optional runtime input staging does not duplicate the original source WAVs.

```json
{"schema":"framerudiments.audio-mix.v1", "sample_rate":48000,
 "channels":2, "sample_count":96000,
 "clips":[{"id":"a", "source":{"path":"source.wav","sha256":"<actual SHA-256>"},
           "timeline_start_sample":0, "source_start_sample":48000,
           "sample_count":48000, "gain":[1,2], "mute":false,
           "fade_in_samples":480, "fade_out_samples":480}]}
```

PCM16/24/32 signed mono or stereo WAV inputs must share the exact programme
sample rate/channel count. Clips are additive, with explicit rational linear
gain, mute and non-overlapping linear sample fades. The first fade-in and last
fade-out sample have zero gain; untouched samples outside clip placements are
silence. Processing uses bounded chunks, deterministic signed integer scaling
and nearest rounding with ties away from zero, and rejects output clipping,
source shortage, off-sample trims or mismatched rates/channels rather than
normalizing, padding or resampling. Optional NumPy acceleration and the standard
library fallback produce identical WAV bytes. Float/encoded sources require a
separate explicit conform policy; the source audit can read raw float WAV
metadata and sample bytes without converting them. This is a neutral native
mix candidate, not proof of another editor's audio processing parity.

## Particle raster scaling

Emitter layers accept optional `raster_scale`, a finite number from 0.125 to 8
(default 1). It scales native raster diameter, stretch height and trail distance
after the reference particle size is computed. For an approved 480×270 design
rendered on a native 3840×2160 viewport, set `raster_scale: 8`; retain style sizes,
cue times, seed, speed, growth and normalized trajectory.

```json
{"id":"large-native-particles","type":"emitter","kind":"particles",
 "bounds":[0,0,3840,2160],"raster_scale":8,
 "style":{"seed":42,"size":24,"speed":0.2,"rate":20}}
```

Both layer evidence and frame reports retain the scale. Source sprites/masks
are rasterised at the scaled size, bounded to a 2048-pixel tile. A low-resolution
viewport or preview video is not enlarged. Positions use the actual viewport,
preserving native motion precision. Birth times, counts, age, alpha and movement
remain unchanged. Default or explicit unit scale preserves existing pixels.

![Actual native particle raster comparison](media/particle-raster-scale.png)

*Actual deterministic test particles on a native 3840×2160 canvas, shown at the
same reduced display size. Synthetic API output, not music or listening evidence.
Larger raster tiles increase cost; calibrate before a long render.*

The schema identifier is `framerudiments.project.v1`. Unknown fields are errors.
All file references are `{ "path": "relative-or-absolute", "sha256": "64 hex digits" }`.
Hash each final input, including the font; a changed file fails preparation and
the inputs are checked again before and after a render.

| Field | Meaning |
| --- | --- |
| `title`, `artist`, `notes` | Private project description; text appears only through `identity`. |
| `purpose` | `short` (120 ms endpoint fades by default), `visualiser`, or `canvas` (no fades by default). |
| `width`, `height`, `fps`, `fps_reason` | Even dimensions, fps defaults to 60; other rates need a reason. No platform compliance is inferred. |

For native MP4 `canvas` output, the video presentation edit ends at the audio
loop duration, with movie-timescale quantisation recorded. Coded frame samples
retain their selected cadence. See [Canvas presentation](canvas-presentation.md).
| `audio` | `source` file reference, verified `sample_rate`, start-inclusive `start_sample`, end-exclusive `end_sample`, optional positive integer `repeats` and `fade_seconds`. |
| `clock` | `bpm`, `beat_grid` or source-bound `beat_alignment` file reference; `authority`, `status` (`confirmed`, `estimated`, `synthetic`), optional `origin` in source seconds and `phase_status`. A reading owns its BPM/origin and cannot be combined with `beat_grid` or `origin`. |
| `font` | Pinned default TTF/OTF for authored text; text blocks may override via their own pinned `font`. |
| Text materials | Reuse alpha-masked pigment texture, fixed uneven edges and rich-text relief through the [painted-lettering graph and appearance recipe](textured-lettering.md). |
| `lyrics`, `cues` | Separate LRC references; `.cue` files are also supported for structural cues. |
| `word_lyrics`, `word_captions`, `word_indicator` | Word LRC source, optional word lane, and word-following sprite/effects. |
| `render_quality` | High-quality default: 4× source-vector/font raster, 8 distinct source-time samples per encoded frame and 3-pass edge-aware finishing; explicit `enabled`, `spatial_scale` (1–4), `temporal_samples` (1–8), and AA controls lower the quality for chosen projects. |
| `canonical_lyrics` | Optional pinned plain text whose performed nonempty lines must exactly match the LRC. Bracketed structural lines in this comparison file are excluded. |
| `background` | `colour`, optional pinned `image` and `fit` (`cover` or `contain`). |
| `captions` | `box` [left,top,right,bottom], `font_size`, optional `min_font_size`, `colour`, `panel`, `stroke`, `line_spacing`, `mode` (`current` or `neighbours`). |
| `identity` | List of `{text, style}`; each style uses the same text-block fields as captions. |
| `layers` | Ordered [rigged sprite](rigged-sprites.md), sprite, legacy bar and modular rudiment layers described below. |
| Peak and spectrum visualisers | Use `type: "sonic-visualiser"` for [saved StemLab-driven views](sonic-visualisers.md), including [fluid modes](sonic-fluid-visualisers.md). |
| MIDI practice | Use `type: "notes"` with [vocal-guide, rhythm-receptors or keyboard-practice](note-practice.md). |
| Beat-synced sprite sheets | [`sprite_animation` and individual frame offsets](sprite-animation.md) across image-backed sprite and particle renderers. |
| Chained particle effects | Optional [emitter program](particle-programs.md) for child events, true path trails, shapes, and collisions. |
| Group sprite motion | Use `type: "sprite-group"` for [swarming, flocking, shoaling and schooling](sprite-groups.md), with native Rudiment steering and beat-driven predators. |
| Native radial petals | Use `type: "rudiment", renderer: "rangoli"` with independent scale/spin/lift axes; see [rangoli configuration and actual demo](rangoli.md). |
| `visualiser_routing` | Optional per-element GPU input/overlay policies. Feed continuously, only for first N native pips after visibility onset, or never; see [routing](visualiser-routing.md). |
| `effects` | Ordered Butterchurn/projectM stages. Butterchurn may set a denser `mesh_width`/`mesh_height`; any stage may set `input_effects`, retained-loop `feedback_effects`, `output_effects`, a multi-stop `output_palette_grade`, and a stage-level `composite` containing chroma key, named alpha/luminance matte and opacity controls. projectM stages may use `preset_timeline` for ordered changes at canonical source seconds through the native soft transition on one retained feedback instance. See [visualisers](visualisers.md). |
| `effect_graph`, `effect_graph_controls`, `effect_graph_backend` | Optional bounded compositor DAG, native DanceRudiment control bindings and `cpu`/`gpu`/`auto` execution request. A `procedural_field` can generate escape-time, geometric and Newton fractals and 1D–3D cellular automata with per-node beat tracks and timed cell inputs; see [procedural imagery](procedural-imagery.md) and the [fractal library](fractal-library.md). |
| `rastermoves_lod_blend_frames` | Project default for the frame-timed reveal of new RasterMoves depth (0–120 encoded frames). See [RasterMoves zoom](rastermoves-zoom.md#fade-new-depths-over-output-frames). |
| `gl_transition` graph node | Two isolated sources, a bundled shader ID and SHA-256, and fixed, beat-timed or DanceRudiment-controlled progress. Requires an OpenGL 3.3+ context. See [GL Transitions and the 60 fps comparison](bundled-gl-transitions.md). |
| Refractive rain | `spatial_warp` with `warp_type: "raindrop_ripples"` provides `rings`, `droplets` and `storm`; `transition_style: "wash"` uses the same seeded field between two sources. See [raindrop ripples](raindrop-ripples.md). |
| Layer shatter | Unary `layer_transition` cuts an RGBA layer into seeded triangular shards with rotation and analytic gravity. Use native progress controls or beat timing; see [layer transitions](layer-transitions.md). |
| `lyric_art` | `{items: [{text, asset}], placement: <sprite fields>, fallback: "text" or "error"}`. Exact text lookup preserves canonical lyric association. `error` requires every visible lyric to have an asset. |
| `stemlab_loop` | `{file: <pinned loops report>, id: <accepted loop id>}`; imports native bounds/rate, verifies source SHA, rejects conflicting explicit audio values. Does not approve a seam. |

Visualiser stages may also set `composite.underlay.source` to a named isolated
surface beneath their RGBA output. See the [underlay contract and real synthetic
demo](visualisers.md#isolated-underlay); output opacity reveals the underlay,
whereas opaque black output covers it.

Sprites use `id`, `asset`, `center` [x,y], `width` and optional `bounds`
[left,top,right,bottom]. Optional `crop_alpha`, `opacity`, `motion`, `mapping`,
`atlas`, `trail`, source-time `start_seconds`/`end_seconds` and `cue_labels`
control their appearance. `mapping` amplitudes are `dx`, `dy`, `rotation`
(degrees), `scale` (magnitude less than one); `x_axis`, `y_axis`, `rotation_axis`
and `scale_axis` select index 0,1,2 of the motion projection. Defaults are
0,1,2,2 respectively. Set `y_axis: 0` to map a one-dimensional bounce vertically.

![Actual encoded original/aligned clock example: captions and recorded bands retain source time](media/beat-alignment.png)

[Watch the synthetic clock example](media/beat-alignment.mp4) and follow the
[source-bound alignment setup](beat-alignment.md). Its first click at 0.125
seconds maps to pip zero; the screenshot is encoded frame 75 at source 1.25
seconds. [Verification and media hashes](media/beat-alignment-evidence.json).

Atlas configuration is `{columns, rows, count, cycle_ticks, phase_beats?}`.
The atlas must divide into exact cells. One beat is 16 ticks; cycle ticks are
explicitly authored rather than silently quantised. Cycles use a continuous
beat clock across repeated source excerpts. `trail` accepts `offset` [x,y],
`opacity` and `radius`, with the expanded result included in bounds checks.

Motion kinds:

* `composite`: `channels` is a list of one-to-three `{motion, axis}` entries;
  each output axis samples its own native motion route. Use this for independent
  sway, bounce and tilt rather than conflating their periods or phases.
* `named`: native `pattern`, optional `rate`, `phase_beats`, `origin_beat`.
* `table`: pinned `file` containing an existing native sample export and
  `pattern`. Requires 64-pip, version, binary-hash and exact period identity.
* `match`: pinned StemLab report `file`, explicit zero-based `source_index`
  and `match_index`, optional `source_offset_seconds` for a documented excerpt
  report. Uses the selected pattern/phase and source-window origin. Extrapolation
  requires `allow_outside_match: true`; it never implies approval.
* `recording`: pinned native recording `file`, optional one-to-three named
  `axes`. Its BPM, beat zero and negative start pip stay authoritative. Outside
  capture `outside` is `error` by default, or explicitly `neutral`. Rate,
  and phase overrides are rejected. `interpolate: true` optionally blends
  adjacent native recording samples on this same source clock, holding the
  final sample without extrapolation.

`interpolate: true` on named/table/match routes explicitly blends adjacent
integer native samples for continuous movement. Default sampling is native
integer-pip. Named/table `repeat_clock` is `continuous` by default; `source`
replays the source phase each cycle. Recorded and matched motion always use
absolute source time.

All native image positioning and scaling retain fractional values through the
[subpixel sampler](subpixel-motion.md), including control-driven transforms.
`layer_animations` also supports fractional `scale`, `scale_x` and `scale_y`.

A layer with `type: "bars"`, `bounds` and a recording motion displays every
dimension on a signed -1..+1 scale, including Fourier buckets. It does not
extract frequencies or generate envelopes: StemLab supplies that evidence.

The Python `scene(image, FrameContext)` hook supports release-owned custom
flight physics, fog, backgrounds and choreography. Pure/random-access hooks
are easiest to test; a stateful simulation must advance by encoded frame in
a deterministic order and own its collision/occlusion QA. Custom drawing is
not automatically covered by sprite bounds. All external assets must be pinned.


A modular layer uses `type: "rudiment"`, `renderer` (`particles`, `bars`,
`waveform`, `path`, `spectrum` or an explicitly registered trusted Python renderer),
`motion`, integer-pixel `bounds`, optional original-dimension `axes`, `style`,
`history_frames`, `history_stride`, `opacity` and the existing source-time/cue
visibility gates. Every rudiment layer additionally accepts optional `visual`
(palettes, gradients, colour grading and image transforms) and `modulations`
(up to 32 native DanceRudiments driving numeric renderer `style.*` or shared
`visual.*` properties). See [rudiment-renderers.md](rudiment-renderers.md)
and [annular-modulation.md](annular-modulation.md) for validated controls.
All rudiment layers share the same native sample and
source/frame clock as sprites; waveform views trace the supplied rudiment
values and do not compute PCM audio or frequency evidence.


## Scoped compositor post effects

The optional top-level `post_effects` object assigns ordered, deterministic
`VisualStyle` effect stages to individual components (`background`, `scene`,
`layer:ID`, `identity:N`, `caption`, `lyric-art:N`) using `elements`, to all
individual elements using `all_elements`, or to the completed composited frame
using `frame`. Every numeric effect setting accepts a source-clocked independent
DanceRudiment modulator; palettes and gradient settings use native-driven
categorical `choices`. See [scoped-post-effects.md](scoped-post-effects.md).
Stages run before the optional full-frame Butterchurn/projectM `effects` chain.
The original compositor pixel path remains unchanged when no post effects are
configured.

`post_effects.feedback` adds an explicit delayed native recurrence after source
sampling and the optional historical shutter, before final output quality and
external effects. It requires `delay_frames` (1–64), with optional `mix` (0–1,
default `0.5`), `reset` (`"repeat"` or `"programme"`, default `"repeat"`),
checkpoint cadence/count and reconstruction/state budgets. A native modulator
may target `feedback.mix`. Missing pre-reset history uses the current native
image unattenuated; otherwise its linear-light blend reads an earlier feedback
output. See [M11.2 feedback history](feedback-history-m11-2.md) for the complete
field table, exact reset semantics, actual checkpoint API and qualification.

`post_effects.temporal_fx` adds M11.3 motion echoes, observed-frame directional
blur, slit scan and exact rational time remap. It selects bounded native RGB8
taps before optional `feedback` recurrence; each tap retains the legacy
subframe and historical-shutter pipeline. Declare explicit remap window bounds,
source-repeat/programme sampling policy and optional native strength drivers.
For a UHD plan that exceeds the default 256 MiB retained native RGB bound,
explicitly declare `retained_rgb_budget_mib` (integer 64–2048), inspect the plan
and provision the machine for its separate scratch/callback memory as well.
See [M11.3 native temporal effects](temporal-fx-m11-3.md) for parameters,
ordered stages, limits, read-only plans and qualification.
The existing same-frame effect graph continues to reject cycles.

## Optional local video adapters (M11.4)

The independent [M11.4 video adapters](video-io-m11-4.md) inspect checksum-pinned
local input video by its exact decoded presentation timestamps and encode an
ordered SHA-pinned RGB PNG manifest to video-only H.264 at a rational frame rate
(such as `30000/1001`). These are CLI/Python adapter operations, **not** new
`framerudiments.project.v1` fields. The project `fps` field stays an integer,
and existing rendering, beat/source clock and H.264/AAC output are unaffected.

## Bitmap and sprite-backed Rudiment renderers

All existing renderer names still select vectors. The 52 new `sprite-*` names
render transparent PNG atlas tiles rather than Pillow vector primitives, with
LCD segment options, custom `style.sprite_asset` SHA-pinned files, on/off segment
states, radial layouts, deterministic animation-cell selection and native
DanceRudiment modulation of numeric style properties. See
[sprite visualisations](sprite-visualisations.md).

## Source-clocked shooting stars

`type: "shooting-star"` is a native source-beat layer with a checksum-pinned
transparent sprite, seeded per-cycle origin, travelling head and fading
path-matched echoes. It rotates the sprite about a local anchor and preserves
aspect; seek, chunk and repeat sampling is stateless. See
[configuration, actual 60 fps demo and limits](shooting-star.md).

## Particle and smoke emitters

`layers` may include `{ "type": "emitter", "id": "haze", "kind": "smoke", ... }`.
Emission modes are `continuous`, `cue` and `hybrid`. Cue `.lrc` files use
DanceMoves/StemLab source-time labels; `.json` accepts DanceMoves cue objects
or StemLab cue-snap/cue-generate reports. Optional custom particle PNGs and cue
files must use ordinary `{path, sha256}` file references. Independent native
DanceRudiment modulators can target validated numeric `style.*` or `visual.*`
settings. See [particle and smoke](particle-smoke.md) for the full schema,
selection patterns, repeat/excerpt behaviour and safety limits.

## CPU fire materials

For CPU blue flames, use `type: "material", kind: "fire", method: "alcohol"`.
Put a normalized `surface_curve` of 2–33 increasing `[x,y]` pairs in `style`;
it must span x=0 through x=1. Flame alpha stays above this curve. Existing
source-time gates, layer masks and finite material modulations apply. See the
[actual 60 fps example and full contract](alcohol-fire.md). The six earlier
fire methods and their default appearance remain available.

## GPU water and rain materials

`type: "material", kind: "water"` supports explicit `method: "gerstner"`
or `"fft"`; `kind: "rain"` uses individually seeded exposure-aware streaks
at three depth strata. Both use native-size OpenGL framebuffers and normal
alpha-over. `drive` accepts a 0–1 number or keyframe envelope in original
source seconds, separate from `progress` opacity. A water `asset` can pin
an optional LDR reflection backplate. Both compose through existing masks,
layer caches, animation and effect routing. See the
[research, bounds, actual 60 fps demo and native 4K evidence](water-and-rain.md).

## GPU fog and snow materials

`type: "material", kind: "fog"` or `"snow"` uses the original EPK shaders,
depth/inertial particle movement and shared seeded wind, sampled on the existing
source clock. These layers require `[gpu]` and default to `blend_mode: "screen"`.
Configure `opacity`, integer-pixel `bounds` and the explicit `style` reference
viewport/DPR/seed, optional drive windows, replayed pointer input and original
source offset. Existing fire/ice defaults stay unchanged. See the
[complete contract, actual screenshot, browser comparison and 60 fps video](weather.md).

## Variable tempo and dual LRC subtitle sources

`clock.beat_timeline` is a pinned `stemlab.beat-timeline.v1` file: beat/sample
anchors control procedural phase with local interval BPM and fractional pips,
but must not be combined with `beat_alignment`, `beat_grid` or `origin`.
A supplied `bpm` is a display hint, not the effective rhythm.
`lyrics` remains the per-line LRC and `word_lyrics` is the optional,
independently hashed per-word LRC. `captions.word_mode` may be `off`,
`highlight`, `progressive` or `current`; the default with both files
is `highlight`. `word_captions` is an independent text-block configuration
for a second, simultaneously rendered word-only subtitle lane.
See [variable BPM/word LRC guide](variable-bpm-word-subtitles.md).

## Rich text and word indicator

Set `effects` and optional checksum-pinned `font` on any `captions`, `word_captions`, or
`identity[].style` text block. Rich styles include multi-point gradient fill, stroke, bevel,
emboss, inner/outer glow and drop shadow. `word_indicator` needs both line and word LRC,
a full-line captions block and a selected native one-axis Rudiment bounce driver. Its
particle options support constant emission, timed word/cue bursts and trigger-driven
appearance changes. `travel_mode: "between_words"` can use the pinned next-word
timestamp to follow a smooth pre-hit arc and land exactly on the word frame;
its default `gap_policy: "bridge"` keeps the decorative cursor/trail visible
through sung-word release gaps without extending the highlights. Explicit
`gap_policy: "hide"` preserves the former gap visibility;
see [full schema and examples](rich-lyric-effects.md).

## Optional full-frame effects

Use [ISF metadata inspection](isf-metadata.md) to examine a local Interactive
Shader Format fragment and retain its typed controls and SHA-256. The project
format also supports explicit, pinned [ISF audio generators](isf-audio.md),
[image filters](isf-filters.md), and [timed transitions](isf-transitions.md)
as sonic visualiser layers. For shaders declaring momentary event inputs,
`isf_audio.events` accepts a [source-frame schedule](isf-audio.md#schedule-momentary-events)
that repeats with the excerpt. Shaders that read `DATE` require
[a pinned UTC start](isf-audio.md#pin-a-calendar-clock).

The top-level `effects` list is additive to v1. See [visualisers.md](visualisers.md)
for the `id`, `engine`, `preset`, `input_mix`, `seed`, `trusted_preset` and
stage-level `composite` fields,
runtime setup and sequential feedback contract. Both engines process all existing
layers, including native moving sprites/atlases, captions and lyric art, before
encoding. Existing projects without `effects` keep the original composition path.

![Actual synthetic frame before and after both visualisers](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v0.1.4/docs/media/full-frame-comparison.png)

Actual FrameRudiments 0.1.4 candidate output: timed captions and native moving
sprites/atlas before composition effects (left) and after both real engines
(right). Synthetic oscillator audio and example words; this is a software demo.
[Play the four-second demonstration](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v0.1.4/docs/media/full-frame-demo.mp4)
and [read its transcript](https://github.com/kieransimkin/FrameRudiments/blob/v0.1.4/docs/media/demo-transcript.md).
Playback is user-controlled; no automatic media playback is required.

![Generated processing-order illustration; not a screenshot](https://raw.githubusercontent.com/kieransimkin/FrameRudiments/v0.1.4/docs/media/effects-pipeline.svg)

Generated vector illustration of the processing order. The comparison above
and linked video are captured renderer output; the diagram is explanatory.

## High-quality anti-aliasing and motion blur

The new `visual.antialias` and `visual.motion_blur` controls can be applied to individual elements or the finished frame and modulated with native DanceRudiments. `post_effects.temporal` separately integrates observed past encoded frames with a bounded historical shutter; see [quality effects](quality-effects.md) for safe settings, constraints, and the CI gallery.

[M11.1 temporal scheduling](temporal-scheduling-m11-1.md) derives exact native
sample dependencies from these existing fields and `render_quality`. It adds
no project JSON field or alternative clock. `inspect-temporal` reports the
resolved native plan, and `plan` includes its structural temporal contract.
Shutter taps remain inside the same exact source repeat, including nonintegral
frame boundaries and repeats shorter than the shutter window. True quality
subframes continue to sample the existing programme grid.

With M11.2 feedback enabled, the native temporal plan describes one recurrence
input. The separate `feedback_plan` and CLI `feedback` fields describe the
encoded frames reconstructed from a reset or retained checkpoint. Final output
quality follows the recurrence, while stored feedback history stays before that
finishing pass.


## Optional captured OSC controls (0.4.35)

The optional osc_control_take field is a normal path/SHA-256 file reference to a
complete closed numeric OSC take. It requires effect_graph, joins the canonical
input ledger and validates the source audio/slice/repeats, clock, FPS, graph and
native bindings before replay. It opens no connection. See the
[OSC contract, actual frame comparison and 60 fps demo](osc-controls-m15.md).


## Optional captured MIDI controls (0.4.36)

The optional `midi_control_take: {path, sha256}` pins a closed finite numeric
MIDI take and requires `effect_graph`. It joins the ordinary input ledger and
replays without importing MIDI or opening a port, including on Python 3.13.
Use one recorded take per project: MIDI or OSC. Native motion bindings can
still target other numeric properties. Capture uses an explicit API/port on a
qualified Python 3.11/3.12 host, with bounded CC/pitchbend mappings, source-frame
leases and exact cleanup. See the [MIDI contract, actual frame comparison and
60 fps native demonstration](midi-controls-m15.md).


## Show effects pack

The [Show Effects Pack](show-effects.md) adds original procedural optics, material and
kinetic artwork to the normal `sonic-visualiser` layer. Use existing pinned bands and
peaks, alongside source cues and optional DanceRudiment control bindings. For
time displacement behind a moving native mesh, see [Depth Echo](depth-echo.md).

[Artwork impacts](impact-effects.md) add a `show_effect.impact_timing` track
for backdrop effects such as Radial Punch and Tape Splice. They treat the preceding composite
within `bounds`, can count back from a recorded peak, beat subdivision or named
cue, combine cues and recorded peaks with `source: "cue+peak"`, omit visual
peaks near selected cues using `cue_peak_guards`, use later cues
for the start and end of recovery, crossfade anchor-selected looks,
and animate settings with style cues inside a held look. Turbine Glass, Elastic
Tiles, Orbit Imprints, Louver Flip, Pendulum Lens, Holographic Foil, Aurora Cutout, Gobo Orbit, Paper Shadow Stack, Collage Peel, Ink Drift, Tidal Mirror, Prism Current, Wire Relief, Facet Mosaic, Spiral Tunnel, Halo Eclipse, Gravity Melt, Comet Bloom, Crosshatch Press, Salt Print, Zipper Split, Cylinder Roll, Chroma Dial, Lens Ghosts, Hex Portal, Ribbon Slalom, Thermal Wake, Contact Sheet Pulse, Moiré Screen, Diamond Split, Interference Pool, Banner Wave,
Split Exposure, Radar Sweep, Slit Stretch, Lens Array, Ember Wash, Silhouette Cast, Twist Loop, Perspective Carpet, Folded
Corners, Prism Petals, Tilted Planes, Pixel Embers, Cellular Reveal and Chromatic Bleed use `pulse_period_beats` for motion on the source tempo map;
`pulse_swing` and `pulse_curve` add swing or shape movement within each pulse.
`pulse_rate_cues` can pause or change the ongoing rate without resetting phase,
either instantly or over beats or up to another named cue. `pulse_pose_cues`
can land a chosen visual phase at a named cue without rescheduling the pulse,
with optional steering direction and extra complete turns. Optional
`lead_curve` and `recovery_curve` reshape motion inside those windows without
changing any scheduled landmarks.
All of this uses the source clock without changing audio timing.

## Visual performance suite

See [Beat Prism](beat-prism.md) for masked source-frame timing,
[Relight the Set](relight-the-set.md) for geometry-aware light,
[Type Choreography](type-choreography.md) for readable animated type,
and [Performance Score](performance-score.md) for cue-driven effect-graph controls.
The four share the existing project source clock; none retimes the audio track.

## MIDI note layers

A `type: "notes"` layer consumes a hash-pinned finite note timeline through `file`.
Its `view` includes `piano-roll`, `note-highway`, `arrangement`, `drum-lanes`,
`pad-grid`, `pitch-wheel`, `fretboard`, `tablature`, `score` and `note-impacts`;
normalized timing and MIDI values
survive viewport quality changes. The keyboard can use falling lookahead or
causal rising history. See the [note contract, actual native image and video](note-visualisers.md)
for layer fields, explicit highway maps, note/CC64 semantics, SMF import and owned capture.

The [arrangement and note suite](note-suite.md) defines track filters, named
parts, authored pad/fret/glyph mappings and bounded note-on particles, with
actual native screenshots and 60 fps demonstrations.

The [effect and transition control audit](effect-controls-catalogue.md) exports
the full native registry with `effect-controls`. It documents numeric/choice
routes for retained StemLab FFT/peaks and native DanceRudiments, ice/shatter and
temporal controls, and actual full-frame engine input/palette consumers. Shared
constructor fields, configuration-specific applicability and fixed source,
allocation and history identities remain explicit. The guide includes actual
60 fps demonstrations and the reproduction path.

## Camera on any rendered output

A `viewport_camera` node takes one RGBA input from any effect graph node.
Put it after a raster effect, a particle or sprite layer, or the completed
`frame` surface to move the whole composition. A native layer such as
`layer:particles` can be used directly as the source. This is useful for
any renderer whose output is already pixels.

```json
{
  "effect_graph": {
    "nodes": [
      {"id": "frame", "type": "source"},
      {"id": "crt", "type": "raster_effect", "inputs": ["frame"], "raster_type": "crt"},
      {
        "id": "view", "type": "viewport_camera", "inputs": ["crt"],
        "field_camera_border": "transparent",
        "field_camera_timeline": {
          "clock": "source_seconds",
          "keyframes": [
            {"at": 0, "pan": [0, 0.16], "zoom": 2.4},
            {"at": 2, "pan": [-0.1, 0.05], "zoom": 1.6},
            {"at": 4, "pan": [0, 0], "zoom": 1}
          ]
        }
      }
    ],
    "output": "view"
  }
}
```

The camera keeps the output canvas the same size. Pan, anchor and drift are
fractions of the input width and height, measured from its centre; positive
pan looks right or down. Border choices are `transparent` (default),
`clamp`, `repeat` and `mirror`. It uses alpha-correct bilinear sampling
and transforms original-alpha lineage along with the visible image. An
identity camera preserves the input bytes. It runs on the CPU, including
when the graph uses automatic backend selection.

Use the same [timeline and audio-driven bindings](fractal-library.md#camera-flights-pan-and-zoom)
on this node as on a fractal. A raster camera resamples pixels that are
already present: it cannot recover detail or reveal scene content outside
the upstream canvas. For new detail while zooming a fractal, put the camera
controls on the fractal itself, before rasterization.

## Deep zoom on large bitmap images

For a finite generated-depth viewport, [retarget individual depths and pan at
a fixed magnification](rastermoves-zoom.md#retarget-depths-and-pan-at-a-fixed-zoom).
For a changing zoom and pan, [derive depth coverage from camera
keyframes](rastermoves-zoom.md#plan-depth-coverage-from-a-keyframed-camera)
instead of declaring a fixed pan window. This is separate from streaming
tiles from a large source image.


Use `bitmap_camera` for a photograph, map or mosaic too big to decode as a
normal image layer. Unlike [the output camera](#camera-on-any-rendered-output),
it samples original image detail at render time. The input supplies **only the
canvas dimensions**. Composite the camera output over any other layer as
needed; pixels beyond the source boundaries are transparent.

It reads a local [Deep Zoom Image (DZI)](https://openseadragon.github.io/examples/tilesource-dzi/)
descriptor and sibling `<name>_files/<level>/<column>_<row>.<format>` pyramid,
with dense JPEG, PNG or WebP tiles. For a regular TIFF, PNG or JPEG, create a
pyramid once with the separately installed libvips CLI:

```sh
vips dzsave original.tif atlas --layout dz --tile-size 256 --overlap 1 --suffix .png
```

Keep `atlas.dzi` and `atlas_files/` together next to the project (or use a
project-relative path). Normal rendering never downloads tiles. An absent
or corrupt tile in the requested view is an error, not a lower-quality
fallback. The optional `bitmap_manifest_sha256` verifies the **descriptor**;
it does not pin every tile. Keep tile assets immutable for reproducible
exports, and make them available to each render worker.

```json
{
  "nodes": [
    {"id":"frame","type":"source"},
    {"id":"photo","type":"bitmap_camera","inputs":["frame"],"bitmap_manifest":"atlas.dzi",
     "field_camera_timeline":{"clock":"output_seconds","keyframes":[
       {"at":0,"pan":[0,0],"zoom":1},
       {"at":12,"pan":[0.069,-0.073],"zoom":53.55925925925926}
     ]}}
  ],
  "output":"photo"
}
```

Zoom 1 fits the full image without stretching it. Pan is measured from image
centre as fractions of its original width and height, with positive Y down.
Anchor and drift follow the shared camera controls, using the fitted image
axes rather than the letterbox dimensions. The timeline accepts output seconds,
source seconds, output beats or source beats; existing named DanceRudiments
motions and pinned peak recordings can drive the same camera parameters.
Zoom interpolates geometrically. The loader opens only intersecting tiles at
the selected detail levels and blends adjacent levels briefly to avoid jumps.
This is an RGBA8 host effect (`cpu`/`auto`, not strict GPU), not an HDR or FITS
reader.

For **native maximum detail** without upscaling, use
`max(source_width / output_width, source_height / output_height)` as the
end zoom. Higher values are allowed as artistic magnification but cannot
resolve additional data. For the [Roman Orion mosaic](https://science.nasa.gov/asset/roman/orion-nebula/),
55,320 × 57,844 source pixels into 1080 × 1080 gives the 53.559× endpoint in
the example. The original tiled asset is linked from the
[STScI interactive gallery](https://www.stsci.edu/roman/news-and-events/roman-first-images).

## Astronomical survey flythroughs

The [survey flight guide](space-flythrough.md) documents the pinned sky-asset
format, the COSMOS demo, camera controls and distance conventions.

## RasterMoves detail past native resolution

See [RasterMoves deep zoom](rastermoves-zoom.md) for the optional continuation
of a bitmap or viewport camera beyond 1:1, including model, runtime and
diffusion controls.

## Coverage opacity for locked raster zoom

Fixed viewport and eligible bitmap cameras with RasterMoves zoom enabled
default to coverage opacity and whole-frame-first depth generation. See the
[RasterMoves controls](rastermoves-zoom.md) for one-based per-depth settings
and compatibility modes.


## Explicit musical timing

Prefer musical timing whenever a justified BPM or pinned variable beat map
exists. Numeric values in existing projects keep exactly their original
seconds, frames, beats or pips. In supported authored timing fields, use a
single explicit unit object:

```json
{"beats": "3/2"}
{"ticks": 24}
{"pips": 96}
{"seconds": "3/4"}
{"frames": 45}
```

The first three values are exactly 1.5 beats. Fractional beats, seconds and
frames accept rational strings or finite numbers. Ticks and pips require
integral counts; their sign is governed by the existing destination field.
A position maps to an exact source or repeated-output clock, and a duration
maps from the actual start through the **whole** pinned tempo interval.
Encoded positions use the existing half-up endpoint rounding; duration in
frames is the difference of the rounded endpoints.

The ecosystem clocks are not interchangeable with MIDI PPQ:
[DanceRudiments native 64 pips/beat](https://github.com/kieransimkin/DanceRudiments/blob/c6ae7ce2e02a010a70d9128f2449e13fdc7c9e98/README.md)
exposes `PIPS_PER_BEAT` in its native Python binding;
[DanceMoves 16 ticks/beat](https://github.com/kieransimkin/DanceMoves/blob/0811fcdc80e4e9816aa0c74124cbca0642ad6aa2/README.md)
uses 4 pips per browser tick;
[StemLab](https://github.com/kieransimkin/StemLab/blob/5160fd5c2d1029d209afdb7432b697007771034d/README.md)
exports signed 64-pip phase and documented DanceMoves conversions;
[TuneMoves](https://github.com/kieransimkin/TuneMoves/blob/d9c107edac5b9dfdc78d7d1e02063a1580f35f91/README.md)
owns MIDI ticks separately. Explicit FrameRudiments ticks keep their exact
integer duration or position (24 ticks = 1.5 beats); the separate browser
DanceMoves CSS duration-rounding convention is not silently applied.

Examples in a project:

```json
{
  "audio": {"fade_seconds": {"beats": "1/2"}},
  "rastermoves_lod_blend_frames": {"ticks": 8, "at": {"beats": 24}}
}
```

Endpoint audio fades use the same specified musical span at both ends, so
the two measured clock durations may differ on variable tempo. The LOD
renderer uses a fixed encoded-frame history window: on a variable map,
specify its explicit representative event anchor (here output beat 24).
For a fixed-time preset transition, the event itself provides the anchor:

```json
{
  "at_source_seconds": {"pips": 256},
  "transition_seconds": {"ticks": 8},
  "preset": "reviewed-preset"
}
```

Source-position beat zero refers to the pinned grid's origin, while output
positions use the selected excerpt start, including an exact concatenation
of beat spans across repeats. ISF transition windows are excerpt-relative.
Layer windows, sprite facing/variant keys, layer animation envelopes, score
page windows, camera keyframes with a declared clock, visualiser preset
switches, supported creative second/frame duration fields and native beat
transition fields resolve explicit units using that established domain.
For example, a native transition `"duration_beats":{"pips":96}` retains
native beat-phase interpolation. Existing seconds/frames values continue
to use their own interpolation and rounding rules. A musical duration with
a known event/position needs no extra anchor. A variable-tempo fixed-span
parameter without such a boundary must provide `"at":{"beats": ...}` (or
one explicit clock position); it never silently uses the average BPM.
Word indicator travel, trigger profiles and particle lifetime instead
resolve at each actual word/cue/birth event (landing-bound travel backwards
from the next word). Existing bounds remain enforced.

```text
framerudiments timing project.json --position '{"ticks":16}' --duration '{"pips":64}'
framerudiments plan project.json --output plan.json
```

The timing CLI reports exact rational seconds and rounded encoded endpoints;
`--domain source` selects the pinned source grid rather than output time.
The plan uses the same actual project admission and preserves its original
authored document. Native authoring control catalogues expose the allowed
units and original tagged value for transition start/duration/period/phase;
the draft editor avoids flattening other tagged fields when editing a
numeric parameter. Numeric-only graphical clients may need an explicit
unit editor before changing an existing tagged value; the API rejects an
ambiguous overwrite rather than changing it silently.

Use numeric clock time or frame counts for physical shutter/exposure,
sample rates, imported measured analysis/MIDI/OTIO frame ledgers,
technical timeouts, cache/chunk budgets and backend physics sampling
intervals. Low-level APIs without a project clock cannot infer musical
time; pass resolved values or the native MusicalTiming API. Fixed
historical-frame filters such as LOD blending do not become per-trigger
beat-phase filters just because their span is authored in beats. Their
resolved interval is fixed at the explicit anchor. Existing native beat
controls remain native. No already-authored numeric values, external timing
receipts or immutable render jobs are rewritten.

Native still/video `chroma_key` accepts `matte_pedestal` (0..1, default 0) to raise the soft keep-mask black point before edge refinement. Source alpha remains a limiting mask.

Native still, video and compound clips accept `source_effect_order`, an explicit
list containing each authored source operator exactly once. Operators are
`chroma_key`, `color_correction`, `source_sharpen`, `hue_curves`, `tone_curves`,
`color_wheels` and `zone_grade`. When omitted, the historical order is retained.
The native effect DAG links the sampled operators at the source raster size,
before affine placement; colour animation is evaluated at its existing exact
clock. No cross-domain reordering of source and canvas effects is implied.

Native still/video clips also accept a static `color_correction` object.
It runs after any chroma key and before crop/fit/affine placement, preserving
straight source alpha. Available signed controls (-1..1, neutral zero)
are brightness, contrast, saturation, warmth, tint, vibrance, highlights,
shadows, white_level and black_level; exposure is -3..3 stops. The same
bounded SDR correction is available as an `optical` graph node with
`optic: color_correction` and prefixed controls (e.g. `optic_brightness`).
Native graph amount/mix modulate correction strength and graph timing
can animate the controls. Legacy optical grade remains unchanged.

Selective HSL controls use the same native `color_correction` operator:
red, orange, yellow, green, aqua, blue, purple and magenta each have
`_hue`, `_saturation` and `_lightness` suffixes, signed -1..1.
The hue centres are 0,30,60,120,180,240,270,300 degrees and interpolation
is circular smoothstep between neighbours. Hue shifts by up to 60 degrees;
saturation/lightness interpolate toward 0 or 1. The first 5% of HSL
saturation fades the correction to protect grayscale/noisy near-neutrals.
Selective correction follows global correction and preserves source alpha.
Use `optic_red_hue` etc. in the same native optical graph mode for
animated or static authoring, or `red_hue` in clip source correction.

Native still/video `color_animation` uses the same exact clock bases
as geometry: clip, source, timeline or beat. Its channels are the native
color correction controls and each uses exact rational keyframes,
including Hermite tangents. Unkeyed values retain the static
`color_correction` base. Corrections resample on every output time even
when the video presentation frame repeats, and unchanged sampled values
reuse the prepared tile. No additional persistent full-resolution still
copy is needed.

Native clips also support `tone_curves` with `channels` named
luma, red, green and blue. Each channel contains normalized `knots`,
`first_controls` and `second_controls` coordinate pairs (one handle
pair per segment); decimal or rational strings preserve precision.
Input knots strictly increase and handle x coordinates must be ordered
inside their segment. Outside the authored knot range, endpoint outputs
are held. The native curve inverts cubic Bezier x by bounded bisection,
then uses a 4096-interval transfer table for rendering. Luma is evaluated
first using encoded Rec.709 weights; its delta is added to RGB subject
to gamut clipping, then individual channel curves apply. Alpha is
unchanged. Native clip order is key, correction, curves, geometry.
The same reusable operator is available as optical `tone_curves` with
`optic_curves` and amount/mix; graph without a curve is a neutral no-op.

Native still/video `hue_curves` and optical `hue_curves` with
`optic_hue_curves` support six normalized Bezier transfers: hue_hue,
hue_sat, hue_lum, lum_sat, sat_sat, sat_lum. Each channel includes a curve
and exact normalized `offset`: hue-input curves are periodic, close
exactly at input 0/1, and use the offset to rotate the seam. Non-hue
inputs require zero offset. Output 0.5 is neutral; hue output spans
-180..180 degrees, gain outputs span 0..2. The six curves sample the
same original HSL/encoded Rec.709 luma properties; saturation and
lightness gain products are clamped, hue-dependent changes taper out
near grayscale and alpha is unchanged. The native clip order is key,
global/selective correction, hue curves, RGBY tone curves, geometry.


### Native signed source sharpening

Still and video clips accept `"source_sharpen": {"strength": 0.35}`.
The strength range is -1 (full alpha-weighted binomial blur) to +1
(full high-pass residual), with exact identity at 0. The fixed 3x3 kernel
replicates edges, normalizes by alpha, preserves the original alpha and
hidden RGB, and processes bounded row blocks. It operates in source pixels
after keying and global colour correction, before HSL/RGBY curves and
placement. The same operator is available as `optic: "sharpen"` with
`optic_sharpness` (-1..1), `optic_amount` and `optic_mix` (0..1);
strength can be keyframed through the existing optical controls.


### Native three-zone colour wheels

Still and video clips accept `"color_wheels": {"gain": {"exposure": -1,
"red": -0.5, "hue": 30, "saturation": 0.2}}`. The three available
regions are lift (shadows), gamma (midtones), gain (highlights).
Their weights smoothly interpolate at encoded Rec.709 luminance 0, .5 and 1.
Exposure and red/green/blue channel controls are stops (-6..6),
hue is degrees (-360..360), saturation is a signed multiplier adjustment
(-1..3, zero neutral). Weighted stops are applied before HSL hue/saturation.
All weights use the original source luminance; exact neutral, alpha and
hidden RGB are preserved. The native operator is applied after source
RGBY curves and before geometry. For effect graphs use
`optic: "color_wheels"` with `optic_color_wheels`, amount and mix.
This is SDR encoded-RGB math, not a scene-linear HDR transform.


### Native luminance-zone grade

Still and video clips accept `zone_grade`, with an optional `global`
wheel and up to 16 `zones`. Wheel fields are exposure (stops -6..6),
saturation (0..4 multiplier), angle (0..360 degrees), and strength
(0..1 channel tint stops). Each zone additionally supplies low, high,
threshold (stops -16..16), direction (below or above) and falloff (0..1).
Strictly ordered low < threshold < high is required. The original
linearized sRGB Rec.709 luminance sets the EV coordinate relative to
18% gray. Each wheel uses a one-sided smoothstep threshold with an
asymmetric transition determined by falloff and the low/high bounds.
Zero falloff is a hard threshold; above and below weights complement.
Exposure plus hue-directed channel-stop vectors add, saturation factors
multiply. Clip back to SDR and convert to sRGB before HSL saturation.
Alpha and fully transparent RGB are preserved. Neutral grade/mix zero
are exact identities. This is a native SDR candidate, not HDR PQ/HLG
colour management. The operator follows source colour wheels before
geometry, and is available in optical graphs with `optic: "zone_grade"`
and `optic_zone_grade` plus amount/mix.


### Ordered static clip optical effects

Native image/video clips accept `clip_optics`, a bounded list of up to
16 static optical node configurations. The native DAG executes them in the
listed order for image, video, compound and adjustment clips, retaining
the established source/canvas boundary and exact sampled animation clocks.
Linear CPU clip graphs release consumed intermediate images after their last
use. General forked graph execution and backend planning remain unchanged.
The source colour chain and
placement run first; the placed tile is expanded to an isolated transparent
programme canvas, then the ordered optical effects run before compositing
against lower tracks. No neighbouring track pixels are sampled by the clip.
The output is cached with the existing source/placement/colour identity.
Time-independent modes are validated explicitly. Each stage may have an
optional animation object with clock clip/source/timeline/beat and exact
channels keyed by native numeric optic_* controls. Exact rational linear,
hold, smoothstep and Hermite envelopes are compiled once and sampled at
output time; the sampled settings participate in cached layer identity.
Signed hue_shift uses optic_hue_turns (-1..1), rotating the native HSV hue.
Intrinsic time-dependent operators still require an explicit implementation.
`optic: "channel_offset"` adds separate signed horizontal red, green,
and blue offsets as fractions of canvas width (-1..1), with premultiplied
bilinear resampling, transparent border and maximum shifted alpha.
Other supported modes reuse the native optical implementations.


### Explicit output frame count

Projects normally derive the output frame count by taking the ceiling of
the exact audio programme duration times FPS. An explicitly authored
`output_frame_count` and nonempty `output_frame_count_reason` can instead
select a positive integer grid within one frame of the exact audio duration.
Audio start/end samples, programme duration, source clocks and beat timing
are unchanged. Native image/video clips may clamp the exclusive output
sample interval only to that explicit limit (at most one otherwise
sampled frame). The final video frame count and audio sample count are
verified independently; no source retiming or implicit audio padding is applied.
Temporal supersampling uses the explicit video frame count times the exact
subframe factor, while audio remains on its original sample clock. An
explicit longer grid can expose the existing background beyond authored
clip coverage, not an invented final-frame hold.


### Native isolated timeline groups

A `timeline-group` layer uses the same exact ticks-per-second,
timeline_start/end and source_in/out clip clock as image/video clips.
It additionally declares source_duration_ticks, source_size and ordered
native image/video/timeline-group layers. Its children compose against
a transparent sequence-sized surface; nested local time is an exact
rational and is not rounded to a local output frame. The group's affine
geometry (including animated controls), opacity and clip optics apply
after the isolated composition. The same explicit native source chroma key,
colour correction and exact-clock colour animation, signed sharpen, hue
and tone curves, colour wheels and zone grade used by image/video clips
are available on the composed sequence, before parent placement and
opacity. They never key or grade the surrounding programme canvas.
Child blend modes are evaluated within
the group; the parent initially supports normal blend. Explicit beat
envelopes continue to use the programme beat. Audio is not inferred:
nested audio must be represented separately in the mix contract.
The group is bounded to depth four, 64 aggregate child instances and
33,554,432 aggregate sequence pixels. Inactive descendant decoders are
released and source pins checked even when a cached group raster is used.


Native optical mode `tinted_halation` adds a visible-highlight halo
without changing source alpha. Its numeric controls are
`optic_radius_px` (0–128 output pixels), `optic_glow` (0–1 gain),
`optic_amount` (0–1 effect strength), and normalized
`optic_tint_red`, `optic_tint_green`, `optic_tint_blue` (0–1),
plus the usual `optic_mix`. These controls are seekable and can use
the exact clip optical envelopes. It does not replace legacy halation.


### Exact timed subtitle layers

A `timed-subtitles` layer reuses the existing lyric/caption TextBlock
renderer, including its ordinary text layout, rich appearance and
vector supersampling. The layer declares the standard exact clip clock,
`styles` (named native TextBlock configs, each with a checksum-pinned
font), and `cues` (ordered `{start,end,layer,style,text}` entries in
source ticks). At an exact sample time select cues whose half-open source
interval contains that time, paint by ascending explicit layer then
authored order, and composite their text on the current canvas.
Independent tracks and nested timeline groups retain the same exact
source clocks. No new lyric timing or glyph renderer is inferred.


### Exact-clock adjustment clips

An `adjustment-clip` reads the already-composited lower layers at its
paint position. It declares the same exact clip clock as media clips,
an ordered `clip_optics` stack, and optional opacity (0–1). The existing
native optical pipeline samples source/clip/timeline/beat curves and
filters a copy of the backdrop. The adjusted plate replaces the lower
plate (or interpolates in associated alpha for partial opacity), rather
than alpha-over compositing a duplicate image. Upper layers are not
affected. Inside a timeline group, the group-local backdrop is the input.
The same restrictions as other backdrop-dependent layers apply to
isolated matte/routing targets.


### Exact forward affine visual retiming

Native image, video and timeline-group clips accept an explicit
`retime` record `{"mode":"affine-forward","source_start":"1/10",
"source_end":"3/10"}` with rational media seconds. The clip retains the
authored integer timeline/raw trim fields; the explicit media endpoints
define its forward affine playback rate over the half-open output
interval. The unit-speed contract is unchanged when retime is absent.
Media presentation timestamps use the native floor selector; nested
source time stays rational. Native source-clock animation samples media
seconds, clip-clock animation samples elapsed output time, and
timeline-clock animation samples the exact parent output position.
The explicit `affine-reverse` mode traverses the same ordered media
endpoints backwards. A rightward output sample maps to the left limit
of the source: at an exact PTS it selects the preceding frame rather
than sampling outside an exclusive upper extent. Nested reversal
propagates the approaching side, so child intervals and subtitle cues
use (start,end] when sampled from the left; reversal twice restores
[start,end). Held keyframes likewise use the approached side, while
continuous curves retain exact boundary values. No epsilon or tick
rounding is introduced. Audio time-stretch remains separately authored.


### Explicit PCM varispeed

Native audio-mix clips may declare `retime: {"mode":"varispeed",
"direction":"reverse","source_start":"1/2","source_end":"100"}`
with exact rational source **sample positions**, ordered lower and upper
bounds. The existing output sample_count and timeline_start_sample
determine the exact output span. Source_start_sample equals the floor
of the lower bound. Integer unit-rate reverse/forward copies complete
PCM sample frames losslessly; fractional or nonunit rates use a bounded
sample-center windowed-sinc reconstruction with cutoff adjusted for
speed, explicit extension at the selected trim edges, and nearest-away
PCM32 quantization. This changes pitch with speed; no pitch-preserving
stretch or implicit source-tail padding is inferred. Source pins,
channel layout, fades, clipping rejection and prepared output sample
count remain part of the original mix contract.

A standalone effect graph supports `type: "pinned_lut"`, exactly one RGBA
input, `lut_asset` (path + SHA-256), `lut_encoding` (either
`cube-3d-red-fastest` or `tiled-64-row-major-rgb`), `mix` (0�1) and normal
output opacity. Local pins are resolved from the project and registered in the
input ledger. This uses the existing alpha-preserving CPU LUT implementation;
strict GPU execution refuses this node rather than claiming GPU parity.

A still clip can supply `source_matte` as a pinned same-sized static coverage
asset (`png-luma` grayscale PNG or `filmora-ivos-v5` from the original WFP
archive), decoded `alpha_sha256`, and explicit `expand`, `feather`, `invert`
controls. The IVOS encoding also requires the exact `member` and
`member_sha256`. The graph multiplies the source alpha rather than replacing
it. `source_style` optionally maps native alpha-derived layer-style controls
through a separate graph node; both appear in `source_effect_order`.

A clip optical stage can use `audio_drive`: explicit `clock: "programme"`,
`source` (pinned soundtrack), `motion` (native `kind: "analysis"`, recording
file and matching `source_sha256`), and `channels` mapping native optical
controls to two bounded endpoints. The existing StemLab/DanceRudiments
analysis motion supplies a bipolar sample at the programme output clock,
never at a media clip's source-hour trim. Silence maps to the low endpoint.
This is evaluated before the native graph and included in cached stage
identity. No DSP or recording extraction runs in the renderer.

`optic: "channel_blur"` exposes `optic_red_blur`, `optic_green_blur` and
`optic_blue_blur` in pixels (0�128). These independent alpha-weighted native
blur radii preserve the input alpha and channels with zero radius.

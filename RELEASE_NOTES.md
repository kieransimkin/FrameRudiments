# FrameRudiments 1.17.0 — source update

- Add source structure guidance to AI zoom and AI detail through RasterMoves 0.9.1's reusable tiled refiner. Use one source-edge ControlNet, or combine Tile and Canny, with independent strength and denoising windows.
- Expose shared guide controls in the graph editor for AI detail and configured bitmap/viewport cameras. Source guides follow the actual structure and detail pass geometry; existing mask inputs, seed interpolation and depth ramps retain their meaning.
- Changing guidance invalidates generated caches. Model changes rebuild the resident refiner; scale and timing changes reuse its weights. Old projects remain compatible with RasterMoves 0.8.1; new guidance requires the new API and fails clearly if it is unavailable.
- [Configuration and limits](docs/rastermoves-zoom.md#keep-the-existing-image-structure). Source changes and model-free validation do not establish pretrained output quality or Dragon GPU performance.

# FrameRudiments 1.16.0

- Planned opaque 2× RasterMoves zooms with a fixed anchor now use integrated detail automatically, including rectangular output. Select `"lod_reveal": "coverage"` for the previous area blend, or `"integrated"` to require the new path.
- Keep a shared opening with `AtlasCompositor.integrated_zoom(..., shared_depth=6)` for a 64× parent. Depth-tree cameras plan their own model changes before playback.
- [Watch the 60 fps comparison and check the display mode](https://github.com/kieransimkin/FrameRudiments/blob/v1.16.0/docs/rastermoves-zoom.md#integrate-the-levels-of-a-fast-zoom)

# FrameRudiments 1.15.0

- Generate each change of prompt blend in the diffusion model. Set two prompts, draw a curve or use a motion binding. A fixed background reuses the same reduced image through the transition.
- Choose separate structure and detail seeds. Change either on frames, beats, explicit keys or DanceRudiments motion. A detail-only change on a locked shot reuses the exact image made by the structure pass.
- Fractional seeds blend adjacent noise streams before diffusion with RasterMoves 0.8.1. Intervals and keys interpolate by default. Choose **Hold then jump** for hard changes.
- [See the controls, example settings and limitations](https://github.com/kieransimkin/FrameRudiments/blob/v1.15.0/docs/ai-redetail.md#generate-between-prompts)

# FrameRudiments 1.14.0

- Use `AtlasCompositor.integrated_zoom` to blend registered 2× detail layers during rapid zooms and pullbacks. The root image stays unchanged for a clean handoff between locations or prompt variants.
- [Setup, synthetic 60 fps comparison and frame-by-frame checks](https://github.com/kieransimkin/FrameRudiments/blob/v1.14.0/docs/rastermoves-zoom.md#integrate-the-levels-of-a-fast-zoom)

# FrameRudiments 1.13.1

- Use RasterMoves 0.8 for optional raster detail and depth zoom. The CPU integration matrix checks the published 0.8.0 wheel.
- [Raster detail setup](https://github.com/kieransimkin/FrameRudiments/blob/v1.13.1/docs/rastermoves-zoom.md)

# FrameRudiments 1.11.0

- Animate wax inside arbitrary alpha masks with a seekable speed curve, adjustable globule size and colour intensity. Cast matching light onto selected parts of the room.
- [See the controls and 60 fps demonstration](https://github.com/kieransimkin/FrameRudiments/blob/v1.11.0/docs/lava-lamp.md)

# FrameRudiments 1.10.0

- Add **AI detail (no zoom)** to the graph editor and renderer. Reduce any
  graph image, generate structure and detail with RasterMoves, and restore
  the input framing and alpha.
- Track generated changes through motion, reject unreliable correspondences,
  reset at cuts and reuse held frames. Modulate the result with DanceRudiments.
- [Setup, controls and 60 fps comparison](https://github.com/kieransimkin/FrameRudiments/blob/v1.10.0/docs/ai-redetail.md)

# FrameRudiments 1.9.0

- Browse 421 editable CPU graph recipes, including 50 colour looks, seven
  gestures for isolated titles and 71 transition recipes.
- Add 52 optical modes and 25 transition styles. Animate masks, rim lighting,
  cutout treatments, colour channels and panorama projection.
- Choose linear, hold, smooth, ease-in or ease-out independently for each
  optical keyframe interval. Existing tracks retain linear interpolation.
- Use a one-way transition window on the shared source beat clock. A saved
  StemLab timeline preserves uneven beat intervals.

[Watch the original 60 fps study](docs/media/optical-library.mp4) and
[read the recipe guide](docs/optical.md#editable-graph-library).

# FrameRudiments 1.8.1

- Let particle anticipation and expiry sample the original beat clock while
  the camera graph is still being prepared. The planned AI camera uses its
  selected smoothed phase once the graph is available.
- Let the test runner take an explicit scratch directory for project-local
  temporary storage.

# FrameRudiments 1.8.0

- Add 122 optical modes and 32 transition styles. [Watch the twelve-second comparison](docs/optical.md#extended-optics-in-18).

# FrameRudiments 1.7.1 (source tag only)

- Render planned AI-camera poses through the regular Project and Compositor
  entry points, using the same pose for tile selection and model branches.
- Keep camera speed continuous through centre and zoom keys, and smooth the
  clock between variable-tempo beat anchors without moving the anchors.
- Shape native motion with gain keys and optional continuous subpip
  interpolation. Hybrid depth fades soften detail changes on a pullback.

# FrameRudiments 1.7.0

- Add CPU optical effects with output-time keys and motion bindings, sixteen two-source transitions and integrated playback speed ramps. See [the optical guide](docs/optical.md).

# FrameRudiments 1.6.5 (source tag only)

- Modulate planned AI zoom flights with native DanceRudiments pan and zoom
  on the source or continuous beat clock. Tile planning covers the full
  motion range while prompt branches follow the base flight.

# FrameRudiments 1.6.4

- Default structure and detail now reach 75% and stay there. Existing
  explicit strengths still take precedence. See [the paired schedules
  and migration notes](docs/rastermoves-zoom.md#plan-a-plateau).
- Add a curved structure option and a target calculator for four or more
  new levels at peak after a shared parent.
- Check VibeFlow startup for monitored zooms. Opt in to local
  [desktop replay](docs/asset-ipc.md#recover-a-missed-zoom) when direct
  subscription is unavailable. Confirm recovered images and MP4s by readback.

# FrameRudiments 1.6.3

- Restart the zoom strength ramp on the first new depth after a prompt or
  model setting changes. Shared parent images keep their original settings.
  Seeking, reversing the camera or repeating an identical setting leaves
  the ramp intact. Fixed strengths and depth-based seeds stay unchanged.
  See [RasterMoves zoom](docs/rastermoves-zoom.md).

# FrameRudiments 1.6.2

- Keep edge blending stable as a fixed zoom crosses detail levels. The
  feather now stays attached to its tile throughout the camera move.
- Use a depth tree to change prompts while retaining shared parent images
  across zoom reversals. See [RasterMoves zoom](docs/rastermoves-zoom.md).
- Verify staged MP4 exports before promotion and notify VibeFlow of the
  finished video. See [asset monitoring](docs/asset-ipc.md).

# FrameRudiments 1.6.1

- Fix exact-source bitmap crops at integer offsets on Python 3.11.
- Repair the atlas manifest regression fixture and exercise it in smoke CI.
- Run model-independent RasterMoves cases against the pinned RasterMoves 0.6.0
  package in the CPU matrix, with separately selectable local-weight tests.

# FrameRudiments 1.6.0 development snapshot

- Add procedural imagery and camera tools, including fractal families, orbit
  traps, cellular automata, planar maps, voxel fields and field choreography.
  See [procedural imagery](docs/procedural-imagery.md) and the
  [fractal library](docs/fractal-library.md).
- Expand registered raster detail, swept pan atlases, native parent crops,
  persistent depth compositing and zoom-out camera paths. Include reproducible
  Christmas Tat deep-zoom examples and supporting regressions.
  See [RasterMoves zoom](docs/rastermoves-zoom.md).
- Add procedural space-flight examples and gallery integration.
  See [space flythrough](docs/space-flythrough.md).
- Include Deep Zoom and survey-flight controls in the read-only effect
  catalogue with their required project asset references.
- Integrate FrameRudiments asset and bitmap publishing with its own VibeFlow
  producer; pin the published VibeFlow 0.3.0 transport.
  See [asset IPC](docs/asset-ipc.md).
- Correct lint errors in raster-pan examples and their tests without changing
  their intended numerical operations or coverage assertions.

# FrameRudiments 1.5.2

- Accelerate channel-separable brightness, contrast, gamma and posterization
  with native Pillow lookup tables. Preserve exact scalar rounding, alpha,
  invisible RGB and existing effect order; retain scalar handling for coupled
  grades and solid backgrounds. No new dependency or backend setting.
- Include a reproducible synthetic UHD benchmark with equal raw-pixel hashes
  and focused scalar-parity regressions. Operation timings do not predict a
  complete film's speedup. See [channel grading](docs/channel-grade-performance.md).
- Add [M16 GPU scene composition](docs/gpu-compositor-plan.md) to the maintained
  roadmap, with resident layers, transforms, masks/blends, text/particles,
  temporal samples, memory budgets and encoded qualification gates. This is
  planned work, not an implemented compositor or a change to active renders.

# FrameRudiments 1.4.0

Animate pinned cutout parts on a hierarchical rig. Reuse one profile for both travel directions with instant flips or timed turns. See [rigged sprites](docs/rigged-sprites.md) for the layer format and demonstrations.

# FrameRudiments 1.3.0

- Render checksum-pinned local RGBA8 PNG batches with the opt-in
  [WebGPU](docs/webgpu-transition-m15.md) and [Vulkan](docs/vulkan-transition-m15.md)
  adapters. The shared manifest supports dissolve, directional wipe, radial
  reveal, geometric zoom and three-input matte reveals. Matte transitions can
  use alpha, alpha-weighted luminance, or up to eight RGB or OKLab chroma keys
  per case, with inversion, gamma, threshold and feather controls. Endpoints
  preserve the exact source RGBA bytes; output receipts pin inputs and frames.
- On little-endian Linux, inventory Vulkan devices before selecting an index and
  class. Optionally pin the selected device's UUID and record the driver's
  memory budget estimates separately from measured adapter allocations. Neither
  adapter silently falls back to CPU. Software parity is not physical GPU
  qualification and does not change production backend selection.
- Add explicitly consented [H.264 RTP/TCP capture](docs/rtp-tcp-m15.md),
  [restartable capture sessions](docs/rtp-session-m15.md) and
  [single-connection recording](docs/rtp-recording-m15.md) through optional
  GStreamer. Receipts preserve actual receiver timestamps and checksum-pin
  decoded frames. No project or audio clock changes, A/V muxing, or physical
  LAN qualification are implied.

# FrameRudiments 1.2.0

Circular Reveal and Ripple Wipe now ship as pinned two-source transitions. See the [shader catalogue and 60 fps comparison](docs/bundled-gl-transitions.md).

- Keep the current karaoke highlight visible during a release gap before the
  next consecutive timed word in the same displayed line. This fixes first-word
  flashes back to the base text colour and lost progressive colours.
- Add `captions.word_gap_policy: bridge|hide`; highlight/progressive default to
  `bridge`, while word-only/current modes retain acoustic hiding by default.
- Keep acoustic `WordTrack.at()`/default `state()`, source word/line ledgers,
  subtitle export intervals and marker/particle event timing unchanged.
- Never bridge before the first onset, after the final release, across a line
  clear or repeat, or over an unaligned intervening word. Both plain and rich
  captions use the same display policy.
- Preserve normalized angular `bar_gap` during vector supersampling. Explicit
  annular gaps now render at maximum quality without becoming invalid pixel sizes.

# FrameRudiments 1.1.1 — explicit UHD temporal-effect memory admission

Native temporal effects can now declare `retained_rgb_budget_mib` (integer
64–2048) under `post_effects.temporal_fx`. The default remains 256 MiB and
oversized plans still fail before any native rendering callback. This permits
UHD Beat Prism and other observed-frame effects to use an explicitly provisioned
larger budget while preserving their pixels, source clock and sampling quality.
Read-only plans and compositor contracts report the chosen byte limit. The
estimate remains a conservative retained native RGB bound; private callback,
NumPy and GPU scratch memory are outside it. No automatic RAM claim, quality
reduction, unbounded allocation or change to existing default output is implied.

# FrameRudiments 1.1.0 — blue alcohol flames and procedural palettes

Add the CPU `alcohol` fire method: sparse translucent blue filaments rise from
an authored normalized `surface_curve`, with no flame alpha below the curve.
Broad roots taper quickly into fine wisps; independent fast brightness and
shape changes give the flame brisk, uneven flicker. Source-time sampling,
seeds, existing bounded fields, layer masks, modulation,
implementation hashes and normal compositor cleanup remain in use. This is an
optical treatment, not a chemical combustion simulation. No new asset download,
GPU or model is required.

Explicit palettes now recolour `stylized`, `fluid_2d` and `volume` fire instead
of being accepted but ignored. The colour mapping preserves alpha. Existing
default fire output and atlas colour-grade semantics stay unchanged.
See [the actual 60 fps comparison and usage](docs/alcohol-fire.md).

# FrameRudiments 1.0.3 — motion-interpolated footage

Use interpolate-video to prepare lower-frame-rate footage for normal-speed
playback at a higher rational frame rate. It generates intermediate pictures
with FFmpeg motion compensation and writes a SHA-256-pinned RGB frame
manifest for Club Lens or the existing standalone MP4 encoder. The music
project supplies its soundtrack. Tests measure interpolated positions, the
final picture hold and decoded timing at both integer and fractional rates.
See the project format guide for commands and the rendered comparison.

# FrameRudiments 1.0.1 — 4K word-marker sizing

Allow 2–256px native word-following markers in both fixed configuration and
DanceRudiments size modulation. The former 128px validation limit rejected a
180px cursor scaled for UHD, although the existing symbol renderer already
supports 256px rasters. Preserve that bounded allocation and all earlier sizes,
word source frames, travel/gap behavior and audio clocks. Add actual 4K rendering,
seek-reconstruction and oversized-input regressions, plus a synthetic 60 fps demo.

# FrameRudiments 1.0.0 — source-timed visual performance

This release brings the work since 0.4.57 into one tested distribution. Existing
source-audio clocks, checksum-pinned inputs, editable text and technical render
QA remain the foundation. Project files retain `framerudiments.project.v1`.

- Expand music-reactive rendering with optical, material and kinetic show
  effects, artwork impacts and cue-to-cue handoffs, Beat Prism, Depth Echo,
  Relight the Set, Type Choreography and authored Performance Score controls.
- Add source-timed fluid, mix, scope and structural views, including beat-synced
  droplets, Living Ink, Motion Paint, Song Echo Map, Circuit Atlas, Club Lens,
  Infinity Shutters, Pressure Emblem and calibrated spectrum/phase views.
- Extend trusted ISF audio generators, artwork/footage filters, transitions and
  persistent feedback. The pinned legacy catalogue recognises 327 source files;
  exact-source compatibility profiles and structural acceptance retain their
  documented limits rather than promising arbitrary shader support.
- Add MIDI instrument and practice views, generated stave/tab, spatial scores,
  harmonic lattices, motif/groove analysis, voice-leading ribbons and calibrated
  photo fretboards. Preserve actual MIDI pitches and source timing.
- Add beat-synchronised sprite sheets, native sprite groups and behaviour
  mixing, music-driven group controls and chained particle programmes.
- Retain fractional transforms, deterministic seeks, bounded resume, five-minute
  storage waits, rich lyric rendering and the existing caption/source ledgers.
- Strengthen release archive checks and CI dependency setup. Optional native/GPU
  engines and analysis extras remain separately installed; no model download is
  required by the portable core wheel.

See the [current feature guide](https://github.com/kieransimkin/FrameRudiments/tree/v1.0.0/docs),
[actual artwork-impact demonstrations](https://kieransimkin.github.io/FrameRudiments/impact-effects/)
and the [visual performance comparison](https://kieransimkin.github.io/FrameRudiments/visual-performance-suite/).
The galleries show real rendered examples; registry acceptance, native-host
availability and artistic approval remain separate checks.

# FrameRudiments 0.4.57 — wait for storage, then resume

- Make low-space waiting standard: stop advancing source frames, check capacity
  every five minutes, and continue automatically with the same clocks, quality
  and completed chunks. Check within chunks, before allocation/mux and during
  verified delivery; preserve already copied files when a partial copy must retry.
- Report paused storage waits and the next capacity check in native progress;
  keep heartbeats and exclude waiting time from render-speed estimates.
- If a chunked encoder actually exits with an explicit disk-full error, retain
  and verify its completed prefix and use native resume for the unfinished chunk.
  Unrelated failures still preserve their original error evidence.
- Cover simulated capacity waits with a real encoded video and full-decode QA,
  source reconstruction, cancellation, cache admission and resumed progress tests.

# FrameRudiments 0.4.56 — fractional motion and shooting-star reveals

- Share an associated-alpha affine sampler across camera, sprite, visualiser,
  particle, follower, meteor, shard, trail and layer-animation transforms. Keep
  floating effective positions/sizes and prefilter minification; allocation and
  clipping rectangles remain integral. Keep explicit legacy camera sampling.
- Support fractional layer-animation scale and source-clocked interpolation of
  continuous native recordings without rate/phase changes or extrapolation.
- Add a deterministic `shooting_star` graph transition for a grouped carrier
  and editable font layer, with exact endpoints and an optional bounded glint.
  Pair it with an ordinary dissolve for simple shared fade-out.
- Integrate narrow GPU rain streaks across their pixel footprint. Require actual
  single-drop motion/coverage qualification at preview sizes and native4K.
- Include focused regressions and an actual synthetic60fps demonstration. See
  [the motion and reveal contract](docs/subpixel-motion.md) for limits and migration.

# FrameRudiments 0.4.55 — catalogue-wide native parameter controls

- Export the rendering registries with `effect-controls`: every registered
  visualiser, graph effect/transition variant, material, particle, temporal
  and full-frame effect owner. Distinguish numeric controls, validated choices,
  configuration-specific fields, structural identities and existing adapters.
- Add ice scale/turbulence/glow/intensity, shatter/tear movement and authored timing
  controls; preserve seeded partitions and source clocks. Extend valid numeric
  binding intervals without changing native motion sampling, lag or FIR.
- Add prevalidated renderer appearance choices and native integer rounding.
  Existing sprite asset/theme pinning and bounded renderer caches remain owned
  by their current adapters.
- Extend native temporal FX from strengths to bounded count/delay/history,
  translations, angle/distance/falloff, strip count and axis/reverse choices.
  Resolve a parameter snapshot before tap admission and preserve it through
  composition; include controlled history in cache invalidation bounds.
- Modulate actual Butterchurn/projectM input injection and palette-grade amount
  and RGB stop components. Keep engine/preset identity, sequential replay and
  exact frame/PCM clocks. Exercise both actual bridges in required GPU CI.
- Retain focused native tests and [actual 60 fps demonstrations](docs/effect-controls-catalogue.md).

# FrameRudiments 0.4.54 — seek-safe chunk resume

- Retain an interrupted encoder's verified delivery/margin reservations after
  exclusive lease acquisition. Reject and preserve mismatched allocations.
- Skip painting the verified saved prefix for native sprite/text/fog/snow
  projects. Weather rebuilds its identical seeded 60 Hz state on source seek.
- Retain full replay for custom drawing, visualisers, feedback, effect graphs
  and unqualified layers. Preserve quality, source clocks, chunk bytes and QA.
- Record reused, skipped and replayed frames separately; scope aggregate
  composition metadata to the newly composed suffix and retain prefix sidecars.
- Calculate resumed ETAs from new work only. Allow relocated weather modules
  only when both old and new bytes match the same hash and all other plan
  fields match. The original plan remains immutable.
- Add real-FFmpeg resumed/reference pixel comparisons and conservative guards.

# FrameRudiments 0.4.53 — two-half tearing layer exits

- Add `layer_transition` style `tear`: a seeded jagged seam opens, then two
  complementary cutout halves separate, rotate and fall under analytic gravity.
  Keep the opening crack visible through the first falling frame.
- Retain exact source/transparent endpoints, native progress and beat timing,
  source alpha outside the rip, premultiplied rotation and deterministic seeks.
  Bound foreground, canvas and rotated-half allocations, including 4K layers.
- Keep gap decisions and intact slide-up returns in the programme adapter.
  Add focused CPU/backend/compositor tests and a generic native 60 fps demo.
  No private song media or runtime is distributed.

# FrameRudiments 0.4.52 — complete native input-cache admission

- Derive the byte count for native path/SHA-256 dependencies before staging,
  including weather provider implementation modules. Retain canonical source
  identities and complete the live cache inventory.
- Preserve hash validation and rejection of an explicitly incorrect size; no
  image, motion, source clock, caption or encoding settings change.
- Add focused regressions for a hash-only dependency, a changed source and an
  incorrect declared size. The [working-cache guide](docs/chunked-rendering.md#working-cache-placement)
  retains the existing architecture illustration and synthetic execution checks.

# FrameRudiments 0.4.51 — music-driven weather and fire

- Extend the existing FFT, peak and native DanceRudiments bindings to rain,
  fog, snow and all six fire methods. Water keeps its compatible API.
- Validate continuous targets per method before recording I/O or GPU allocation.
  Retain native ranges, curves, lag, smoothing, combinations and finite bounds
  through source-time seeking, repeats and layer-cache hits.
- Add rain streak controls, fog density, snow density/size and detached fire
  appearance controls. Simulation and atlas clocks/history stay fixed. Volume
  fire restores its own GL context alongside other GPU materials.
- Add required native GPU/cache/encode coverage and an actual 60 fps demo,
  reusing verified StemLab analysis. See [the control guide](docs/material-modulation.md).

# FrameRudiments 0.4.50 — layer shards with gravity

- Add a unary `layer_transition` node and public RGBA API for seeded triangular
  shatter exits. Shards retain source pixels/alpha and rotate under analytic
  canvas-scaled gravity, with exact source/clear endpoints and no warm-up state.
- Reuse native progress controls and beat timing; keep caption scheduling and
  existing full-frame scene transitions in adapters. Bound grids, pixels,
  durations and geometry caches; preserve glyph holes and premultiplied edges.
- Report the CPU reference honestly in auto planning and reject strict GPU.
  Add deterministic, alpha, physics and compositor regression checks plus an
  actual generic 60 fps demonstration. No private song media is distributed.

# FrameRudiments 0.4.49 — continuous word followers

- Keep between-word cursors and their live particle trails visible during
  explicit sung-word release gaps within the same visible lyric line.
- Preserve acoustic word states, highlight releases, exact next-word landings,
  source clocks, first/last-word boundaries, lyric clears and repeat identity.
- Add `gap_policy: bridge|hide`. Between-word travel defaults to bridging;
  after-hit travel retains hiding, and explicit hide preserves legacy output.
- Add gap/trail/seek/line/cycle regressions and an actual synthetic 60 fps
  comparison. Private recordings, artwork and release adapters remain separate.

# FrameRudiments 0.4.47 — source-driven waves

- Water layers bind up to 32 native DanceRudiments modulators to continuous wave,
  wind, surface and layer controls. Saved StemLab FFT dimensions and peak
  recordings retain their source clocks, finite bounds, normalization and hashes.
- Both ocean methods accept deterministic per-sample controls without changing
  baseline settings or adding a clock. Per-frame evidence survives layer caching.
- Add CPU/native GPU/encode regressions and include the existing water/rain GPU
  suite in required CI. The actual four-panel 60 fps comparison is documented in
  [water modulation](docs/water-and-rain.md#wave-modulation).

# FrameRudiments 0.4.46 — plain UTF-8 subtitles

- Preserve the frame ledger's plain UTF-8 text in SRT delivery files. Basic
  consumers no longer receive HTML entity codes in place of apostrophes,
  quotation marks, ampersands or angle brackets.
- Keep the original frame intervals, clears, simultaneous-event precedence,
  Unicode, line breaks and separate ASS escaping. Do not decode arbitrary
  entity-shaped source text or alter existing delivered files automatically.
- Add exact file-content regressions and illustrated replacement/readback
  guidance. The existing source soundtrack and rendered video are unchanged.

# FrameRudiments 0.4.45 — moving shooting stars

- Add a native source-beat shooting-star layer with seeded cycle origins,
  sine-faded travelling head and eight default path-matched after-images.
- Preserve pinned sprite aspect, local anchor and travel orientation; clip
  transparent/offscreen portions to explicit bounds without rotating the frame.
- Reproduce positions and fading on seek, repeat and chunk boundaries without
  simulation warm-up. Support bounded cross-cycle echoes and source/cue gates.
- Add strict allocation/configuration guards, native compositor/cache regression
  coverage and an actual synthetic 60 fps demonstration. Artwork and lyrics
  remain adapter-owned; technical evidence does not imply artist acceptance.

# FrameRudiments 0.4.44 — water, waves and rain

- Add bounded seeded Gerstner and Phillips/FFT displacement fields, with
  source-time deep-water dispersion, upward normals and compression whitecaps.
- Render native displaced ocean geometry with Fresnel reflection, bounded
  specular highlights, distance haze and optional pinned LDR backplate input.
  Preserve source surface detail through refracted sampling, with explicit
  translucency and correctly decoded sRGB colour authoring.
- Add individually seeded rain streaks at three depths, with explicit shutter,
  wind, illumination and density; preserve actual 4K framebuffer allocation.
- Compose through ordinary material layers, source-time drive envelopes,
  independent caches, masks, effects and fractional quality samples. No new
  audio detector, wall clock, model download or silent appearance fallback.
- Add research comparisons, an actual synthetic 60 fps demonstration and
  required CPU/GPU, back-seek, allocation, cleanup, cache and encoded checks.
- These are bounded appearance techniques, not a breaking-wave, shore,
  collision or measured-droplet simulator. Perceptual acceptance is separate.

# FrameRudiments 0.4.43 — native 4K weather

- Render fog and snow into native 3840×2160 framebuffers with a preserved
  1920×1080 logical scene at DPR 2, without enlarging an encoded preview.
- Retain explicit sixteen-megapixel output/native limits and check the actual
  device texture limit before allocation, with cleanup on rejected hardware.
- Preserve shader equations, seeded wind/particles, source clocks and existing
  DPR 1 pixels. Record native canvas and allocation limits in layer evidence.
- Extend the synthetic 60 fps demonstration helper and require real 4K GPU
  motion, backward-seek and cleanup regression coverage.

# FrameRudiments 0.4.41 — original EPK fog and snow

- Port the original flowing FBM fog and three-mask depth snow shaders, with
  their perspective, shared wind, curl/lift, inertial movement, pointer response
  and drive envelope. Preserve the published static particle attributes.
- Add source-clocked seeded 60 Hz replay, bounded checkpoints and seek-safe
  pointer takes, with explicit scene-owned windows and original-source offset.
- Preserve premultiplied drawing-buffer appearance, fog blur/contrast and
  screen blending, including independent cached layers and multiple GPU owners.
- Require actual OpenGL 3.3 with explicit dependency/runtime failures. Pin the
  implementation and shader hashes; bound canvases, particles, takes and replay.
- Add original-JavaScript reference checks, required native GPU/encoded 60 fps
  regressions, a reproducible synthetic demonstration and browser/native pixel
  evidence. Unseeded live sessions and cross-driver pixels remain distinct.
- Keep song audio, text, artwork and choreography outside public packages.

# FrameRudiments 0.4.40 — arrangement-first note suite

- Add horizontal scrolling and whole-programme arrangement views with named
  parts, track/channel selectors, pitch/duration bars and the source playhead.
- Add authored drum lanes/pads, a voicing-preserving pitch wheel, explicit
  string/fret/capo views and scrolling tablature, reviewed score-image highlights
  and source-onset particles through the existing native emitter.
- Keep all new views on the immutable note timeline, shared source clock,
  independent layer caches, Q0/Q5 and spawned native refinements. Admit score
  pages as ordinary pinned inputs; reject stale/ambiguous authored mappings.
- Bound overview/page raster retention, wheel ripples and event/particle pools;
  retain zero-duration attacks and FPS-independent source-time particle seeds.
- Add actual VexFlow-engraved original score fixtures, focused native tests,
  encoded cache/reference and staging qualification, twelve 60 fps gallery
  presentations and an illustrated contract guide. Existing keyboard/highway,
  capture/tempo/sustain and particle behaviour retain their regression checks.
- These additions do not infer instruments, chords, fingering or notation and
  do not establish physical-device, physical-phone or attended musical approval.

# FrameRudiments 0.4.39 â€” keyboard and note-highway visualisers

- Add source-bound note intervals and native piano-roll, causal rising history
  and explicitly mapped perspective note-highway layers. Keep physical key-up
  separate from sustain-aware sounding duration, including chords, repeated
  pitches, channel/track identity and velocity.
- Capture notes through the existing explicitly owned qualified RtMidi input;
  import synchronous PPQN SMF 0/1 through the optional Mido notes extra with an
  explicit authored offset and native tempo changes. Replay opens no devices.
- Share ordinary composition, effects, per-layer caches, native Q0/Q5 previews
  and actual spawned refinement. Verify repeated input pins without duplicating
  a prepared plan when a compositor reopens.
- Qualify seek-storm sample admission under both normal and catastrophic service
  time, retaining valid profile-window reset semantics.
- Add reproducible silent 60 fps native demonstrations, exact uncached pixel
  comparison, legal two-chunk/resume proof, required native JACK qualification,
  packaged source checks and a first-party research shortlist for later views.

# FrameRudiments 0.4.38 â€” reliable layer-cache releases

- Retain the independent composited-layer cache and exact native pixel/output
  contracts introduced in 0.4.37.
- Pin Windows CI to Gyan's versioned FFmpeg 9.0.1 shared archive and its published
  SHA-256. The previous rotating autobuild release has disappeared upstream.
  Preserve download retries, checksum verification and existing job budgets.
- Qualify real native Q0 and Q5 cache coverage deterministically. Count Q5 entries
  from the served quality; an adaptive downgrade must not look like a lost frame.
- Preserve the immutable 0.4.37 source/tag; this is the subsequent patch version.

# FrameRudiments 0.4.37 â€” separate composited-layer caches

- Keep early localhost HTTP rejection replies readable on Windows with bounded
  staged transport closure; preserve origin and native-admission checks.
- Retain independent bounded raw RGBA rasters for sprites, native rudiments,
  deterministic emitters/materials, text and lyric art. Keys cover each layer's
  own configuration, pinned dependencies, native sample/clock, raster quality
  and imported implementation. A one-layer edit preserves unrelated rasters.
- Reapply masks, displacement, animation, routing and the graph in their native
  order. Preserve legacy canvas-dependent text blending and real metadata.
- Share persistent keys across adaptive preview revisions, quality views and
  real spawned Q5 workers. Add explicit CLI/API cache selection for preflight,
  complete/chunked render and resume, plus an uncached reference route.
- Store cropped tiles under shared RAM/disk quotas. Fence pending publication
  after source validation, verify pixel/PNG/report hashes, and recover corrupt
  or missing raw entries as misses. Keep the durable final-frame cache intact.
- Use a persistent WAL/NORMAL index for disposable working pixels, avoiding
  per-layer durability stalls. A power failure may discard recent raw entries;
  no cached bytes bypass native input or encoded output checks.
- Add real native call-count, pixel, cache reopen, process handoff and encoded
  parity regressions, plus an actual 60 fps gallery and host-scoped measurements.

# FrameRudiments 0.4.36 â€” finite source-clocked MIDI controls

- Add opt-in MIDI 1.0 CC 0..119 and 14-bit pitchbend capture with explicit API,
  exact input name, native numeric endpoints and bounded queues/polls. Use only
  the existing media owner's source frames, source seconds and continuous beat.
- Close/delete the owned native input before freezing finite hash-pinned takes.
  Replay through ordinary projects, plan, preflight, render and input checks;
  preserve lease expiry, random seek and native fractional shutter clocks.
- Share finite numeric take validation, source pins, replay and atomic storage
  with the released OSC route, retaining its v1 schema and exact pinned bytes.
- Keep inspection metadata-only. Use optional official Python 3.11/3.12 RtMidi
  binaries for capture; reject unqualified 3.13+ native entry before import.
  Ordinary 3.13 replay has no MIDI dependency. A local 3.13 source build failed
  native import, so automatic source builds are not a supported capture route.
- Add required native JACK virtual-port qualification with an owned dummy
  server, Windows native binary/closed inspection and a full-decoded 60 fps
  demonstration. Physical controllers and cross-platform pixel parity remain
  separate acceptance, as do remaining M15.5 LAN and GPU-device phases.

# FrameRudiments 0.4.35 â€” bounded CI setup and source-clocked OSC takes

- Give native visualiser and software-EGL preview CI a bounded 50-minute
  package step within 75 minutes. Bound TERM-to-KILL cleanup and derive budget
  regressions from the actual installer. Keep native GPU/no-skip gates required.
- Add opt-in IPv4 loopback OSC int32/float32 capture through existing typed
  numeric graph targets. One owned bounded socket follows native encoded frame,
  source time and continuous beat positions and closes on context exit.
- Freeze finite takes after the final frame and receiver closure. Hash-pin
  network-free replay through ordinary projects, preflight, render and input
  checks. Validate source/clock/graph identity, release expired controls to their
  native base and preserve deterministic random access and temporal sampling.
- Add inspect/validate CLI, real UDP rejection/ownership tests, Windows/Linux
  qualification and an independently decoded native 60 fps demonstration.

M15.5 remains in progress. MIDI, bundles/timetags, authenticated LAN transport,
NDI/Spout/Syphon, Vulkan/WebGPU hardware and perceptual quality retain separate
acceptance gates, as do the existing M9â€“M15 additions.

# FrameRudiments 0.4.34 â€” qualify the current upgrade source

- Restore preview qualification on the shipping cancellable native renderer.
  Injected service/allocation pressure and GPU observations now exercise that
  entry point. A bounded, explicitly injected post-render barrier makes the
  obsolete-result case reproducible without racing native execution.
- Correct the OpenUSD native version gate to compare its actual three-part
  `(0, year, month)` API version. Preserve the required native dependency and
  EXR checks.
- Use an exactly sample-aligned 16 kHz audio fixture for the 60 fps OTIO
  roundtrip, and verify its 53,600-sample duration. Fractional source-frame
  durations still fail admission.
- Replace a superseded single-sample vision test with an actual deterministic
  compositor check for the temporal sampling supported by the current source.
- Remove an unused test import which blocked the full platform CI matrices.
- Route the complete visualiser suites to their GLX host while retaining the
  separate ONNX CPU and physical-provider qualification lanes and no-skip gates.
- Cancel superseded pull-request qualification runs without cancelling main
  or release validation, so obsolete revisions do not occupy runner capacity.
- Preserve context-free legacy graph calls while requiring an explicit frame
  context for opt-in vision inputs. Exercise the required native CPU libraries
  in both PR and release lanes, align their qualified GPU boundaries, and use
  the maintained temporary-directory runner. Retain safe feedback-state
  traceback checks across Python's mapping implementations.

The following M9â€“M15 source additions remain subject to their documented native,
device, licence and perceptual acceptance boundaries. This release does not
assert physical AMD/Intel, capture-device, RTSP or third-party plugin acceptance.

# FrameRudiments M11.3 native temporal effects candidate

- Add opt-in `post_effects.temporal_fx` with deterministic rational time remap,
  bounded motion echoes, observed native-frame directional blur and x/y slit scan.
  Effects read deduplicated M11.1 schedules; source-bound cycles and requested
  frame clocks stay exact, with no synthetic optical-flow or hidden GPU fallbacks.
- Add native DanceRudiment strength modulation, exact plans/contracts, per-frame
  evidence and preview temporal reach for cache invalidation. A bounded native
  stage feeds into the existing M11.2 checkpointed feedback recurrence.
- Retain a pre-AA RGB8 result, finish once, preserve target metadata and roll
  back on failure/cancellation. Validate fan-out and feedback replay budgets
  before expensive rasterisation. Existing projects stay on the original path.
- Add isolated and real-compositor tests and document exact-clock/resource
  limits in [M11.3 temporal FX](docs/temporal-fx-m11-3.md). New code requires
  exact-head CI, distribution smoke and device/perceptual acceptance separately.

# FrameRudiments M11.2 feedback history candidate (unreleased)

- Add opt-in `post_effects.feedback` with an explicit positive encoded-frame
  delay, linear-light mix and exact repeat/programme reset policy. Native
  DanceRudiments may modulate the mix. Feedback advances after source subframe
  integration and historical shutter processing, before external engines and
  final output antialiasing; clocks, source pins and same-frame DAG rules stay
  authoritative.
- Retain a bounded immutable history ring and complete checkpoints. A request
  reconstructs from an eligible live state, checkpoint or exact reset; cancelled
  or failed requests preserve the prior committed state. Enforce checkpoint
  count, replay work and owned pixel-payload limits before accepting work.
- Bind checkpoint reuse to source content at its document role, clocks, quality,
  implementation, runtime and actual backend. Trusted cross-instance restore
  requires the expected checkpoint digest. Checkpoints contain native RGB8
  history, with no disk import format or opaque external-engine/GPU state.
- Expose native feedback contract, reconstruction plan, state snapshot,
  checkpoint and restore APIs. Extend `plan` and read-only `inspect-temporal`
  reports while preserving the separate native source-sampling plan.
- Add authored-Q5 adaptive preview reconstruction, content-free progress,
  cooperative cancellation, pause/resume checkpoint retention and exact
  repeat-aware dependency closures. Butterchurn/projectM retain S6 independent
  prefix verification; native checkpoints do not qualify external engine state.
- Add independent native recurrence and equivalent-encode fixtures, real
  checkpoint work measurements, retained media, Windows/Linux CI qualification
  and source-package admission. See [the M11.2 guide](docs/feedback-history-m11-2.md).
- Repair the inherited quality-gallery synthetic clock fixture to provide the
  explicit sample bounds required by M11.1's exact shutter planning. Regression
  checks cover gallery presets and repeat resets without weakening native clocks.
  Candidate CI, physical-GPU, browser and perceptual acceptance remain separate;
  M11.3 motion echoes, directional blur, slit-scan and time-remapping follow next.

# FrameRudiments M11.1 temporal scheduling candidate (unreleased)

- Declare exact signed temporal offsets and sample grids with immutable frame
  references. Validate explicit programme/repeat boundary policies, complete
  dependency graphs, cycles and bounded task/edge/live-result counts before
  callbacks. Canonical dependency order preserves ordered repeated input ports
  and evaluates shared sources once per invocation.
- Execute the production native compositor through the declared subframe,
  supersample, history-shutter and final-output stages. Retain native source
  clocks, motion, recording, text, routing and final-quality semantics. Release
  scheduler-owned transient results on completion and failure.
- Correct the historical shutter at short repeated excerpts: exact half-open
  repeat identity excludes a prior whole cycle even when its wrapped source
  timestamp equals the current timestamp.
- Add `Compositor.temporal_plan`, `temporal_contract` and bounded detached
  `sample_frames` results. Add read-only `inspect-temporal` CLI output, native
  contract metadata in `plan`, and last-executed schedule evidence. A schedule
  digest identifies dependencies and order; it is not a source/pixel cache key.
- Derive conservative preview invalidation reach from native history and
  forward subframe sampling. Add independent rational/native pixel fixtures,
  shuffled requests, actual CLI preflight/render and reference-encoded pixel
  comparisons to the existing Windows/Linux CI and source-package checks.
- Repair the inherited archive-admission fixture's Windows separator handling:
  expected names now use the stored ZIP entry metadata, preserving the strict
  unsafe-entry rejection and no-write assertions on every platform.
- See [the M11.1 guide](docs/temporal-scheduling-m11-1.md). M11.2 adds delayed
  feedback, checkpoints and random-access reconstruction above. Candidate CI,
  external-engine, physical-GPU and perceptual acceptance remain distinct.

# FrameRudiments M10.5 round-trip candidate (unreleased)

- Share complete immutable history and export modules between the authoring UI
  and fixture qualification. Retain 100 undo operations, preserve redo for equal
  edits, detach accepted proposals from caller aliases and restore every project,
  sidecar, dirty-flag and cue-format value on navigation.
- Use a fresh history identity for real edits, undo and redo. Fence graph checks,
  native proposals, graph gestures, one-shot previews, asynchronous preset loads
  and exports against that revision, including undo followed by redo to the same
  stored snapshot. Retire the revision during layout cleanup on unmount.
- Settle accepted no-op native proposals without leaving the inspector busy or
  manufacturing an undo entry. Unchanged timing gestures do not mark sidecars dirty.
- Capture all export inputs before asynchronous hashing. Preserve complete valid
  JSON, reject values that serialization would omit or alter, retain sidecar ref
  metadata, and choose deterministic filenames that avoid known pinned inputs.
  Reject source conflicts with required bundle entries. Keep CD CUE conversion
  explicit and write valid fixed 1980-01-01 ZIP dates.
- Add a checked-in fixture with independent expected states, real native HTTP
  proposals, complete undo/redo and branch exports, fresh native session reopens,
  pixel comparisons and CLI plan/preflight/render qualification. Check ZIP paths,
  records, CRCs, bounds and source immutability before extracting fixture bundles.
- Extend authoring CI and source-package checks. Browser paint/layout, physical
  GPU acceptance and exact-candidate CI remain distinct from local qualification.
  See [the M10.5 guide](docs/authoring-roundtrip-m10-5.md). Its successor is the
  M11.1 temporal dependency and deterministic scheduling candidate above.

# FrameRudiments M10.4 preview candidate (unreleased)

- Compare a selected native transition or expanded chain stage as From, Result
  and To at the same output frame, using the ordinary native compositor.
- Add Fast / Authored preview quality and exact preview-frame controls. Preserve
  native clocks, motion bindings and temporal post-effect history; authored
  quality retains spatial and temporal sampling. Preview controls do not edit
  the project or seek the shared timeline's audio transport.
- Share one active request plus one replaceable pending cursor across normal
  and transition previews. Invalidate superseded output immediately, verify
  response identity and PNGs, and publish comparison images only after every
  image decodes. Cancellation, explicit retry and owned image cleanup are bounded.
- Validate the entire native draft and retain pinned inputs. Bound one-shot
  frames to 8,388,608 pixels, each PNG to 24 MiB and transition JSON to 64 MiB;
  oversized requests report a fixed error without silently resizing pixels.
- Qualify actual HTTP/TypeScript previews against independent native rendering:
  thirteen cases, 312 transition images and two normal previews, including
  authored quality, repeated seeks, source clocks, motion, cues and chain stages.
  A 202-intent scrub sequence renders only its first and final requests and
  presents only the final result. Extend authoring CI and package qualification.
- Fix an inherited HTTP test-fixture race by waiting for that request's handler
  cleanup before asserting capacity. Production semaphore behavior is unchanged.
  Browser paint/layout, exact-candidate CI and production visual acceptance need
  their own observed evidence. See [the M10.4 guide](docs/authoring-preview-m10-4.md).

# FrameRudiments M10.3 authoring candidate (unreleased)

- Generate parameter forms from native metadata for all fourteen graph kinds,
  with existing palette/band, vector/colour, timing and chain component paths.
- Add native motion binding forms for released named motions and existing
  pinned sources, including categorical choices and ordered relative controls.
- Validate one immutable native proposal before adding one undo entry; fence
  asynchronous responses to the entire draft/sidecar snapshot and selected target.
- Preserve source clocks, pins, graph topology and shader authority. Validate
  actual HTTP/TypeScript ZIP exports against independent native renders in
  22 synthetic cases / 88 byte-exact RGB8 frame comparisons.
- Extend authoring CI and source-package qualification. Exact-candidate CI and
  browser interaction require their own observed results. See
  [the M10.3 guide](docs/authoring-controls-m10-3.md).
- Correct the inherited GPU-isolation test's obsolete direct-pytest assertion,
  and rehash pinned inputs on Windows preview reuse where creation-time/last-
  write metadata can miss a same-length rewrite. The Windows fallback adds disk
  I/O; POSIX retains its existing metadata fast path.

# FrameRudiments M10.1 authoring candidate (unreleased)

- Introduce a topologically arranged executable `effect_graph` canvas in the
  shared React timeline workspace, with named input/output RGBA8 ports and
  selectable node inspector. The existing renderer preview remains available.
- Allow explicit opt-in graph initialisation, immutable insertion of copy,
  opacity and blur templates, bounded numeric editing and safe output/removal.
- Preserve source audio, DanceRudiment clocks, pinned assets, original graph
  configuration and undo/redo/export semantics. Wire editing remains M10.2.
- Test forked port layout, cycle/dangling-edge rejection, property limits and
  preservation of unrelated project fields in browser-independent Node tests.
- Keep the EGL-only M9.5 golden test out of CPU-only CI matrix jobs; it remains
  mandatory in the dedicated GPU acceptance job.

# FrameRudiments M9.5 development candidate (unreleased)

- Add five pinned, deterministic shader-reference PNGs with explicit progress,
  source pixels, time, frame index, pass-chain and SHA-256 provenance.
- Require actual EGL shader output to match every approved RGBA8 golden byte;
  keep host references explicitly distinct from GPU capture evidence.
- Add a GPU qualification command that records the real renderer, GL version,
  source pins, transfer totals and exact pixel hashes without rewriting goldens.
- Include the reviewed shader fixtures in source distributions and run M9.5
  tests in the existing CPU and mandatory GPU CI matrices. Hardware-vendor
  checks and exact-head CI acceptance remain separate gates.

# FrameRudiments M9.4 development candidate (unreleased)

- Admit only a bounded straight-line `transition(vec2)` GLSL 3.30 subset after
  SHA-256 verification and explicit `trusted_shader: true` review opt-in.
- Reject preprocessor includes, loops, extra functions, extra samplers or image
  resources, direct texture fetches, atomics, resource writes and unknown calls
  before shader compilation. Cap per-pass lexical and expression complexity.
- Scrub comments and remove validated host-uniform declarations safely; retain
  original byte hashes. No claims of GPU execution isolation or time limits.
- Add dedicated CPU security regressions and mandatory EGL compilation and
  rejection cases. Correct M9.3 two-pass RGBA8 alpha golden (222 after rounding).
- Require exact-head CI and cross-vendor review before release acceptance.

# FrameRudiments M9.3 development candidate (unreleased)

- Add explicitly bounded 1â€“4-pass GL Transitions chains. All shaders require
  verified local SHA-256 pins and share the native progress/time uniforms.
- Two input uploads and one final readback regardless of pass count. Preflight
  pixel payload bytes and the GPU budget before texture allocation.
- Include pass counts in backend planning and transport receipts, register every
  pass source in the project input ledger and bound cached external programs.
- Add focused CPU and real-EGL tests; acceptance requires exact-head CI.
- Repair Windows CI FFmpeg fetch by pinning an existing 8.1 release asset
  and the published SHA-256 digest from its GitHub release metadata.

# Unreleased â€” M9.2 candidate (not a published release)

- Add a SHA-256-pinned, trusted-only GL Transitions graph style,
  native progress/time bindings and single-pass ModernGL RGBA8 execution.
- Document the GL transition host uniforms, limits, no-fallback behaviour
  and synthetic test fixture; full CI and hardware acceptance remain pending.

# FrameRudiments 0.4.33

- Add `inspect-isf` for local ISF 2 fragments. It reports ordered typed
  controls, supported generator/filter/transition declarations and exact
  source SHA-256, with an optional expected hash.
- Accept a bounded single-pass metadata subset without shader compilation,
  texture imports or an OpenGL context. Document the accepted fields, the
  included tint fixture and the next execution gates.

# FrameRudiments 0.4.32

- Add one portable M8.9 qualification command for renderer identity, CPU/GPU
  spatial warp parity, driver memory scope and bit-identical target reuse.
- On drivers without the optional precision shader extension, verify that
  strict GPU rejects the affected settings before upload and that automatic
  mode produces the CPU reference bytes. Required Mesa/EGL CI covers both
  extension states. Physical AMD and Intel results remain separate.

# FrameRudiments 0.4.31

- Use one effect-graph GPU backend for a project and its temporal subframes.
  Closing the project releases the shared pool. The composition report labels
  last-subframe dispatch and transfers with both sample and encoded rates.
- Exercise native supersampling, CPU/GPU parity, seeking, reuse and cleanup
  in the required Mesa/EGL test suite.

# FrameRudiments 0.4.30

- Reuse resident RGBA8 render targets between evaluations on owned OpenGL
  contexts. Retain at most eight targets of one size and 64 MiB by default;
  count additional idle targets against the next GPU plan. Set
  `max_pooled_target_bytes=0` to disable retention.
- Read optional driver memory hints from supported NVIDIA and ATI OpenGL
  extensions. The driver readings and the graph's texture payload budget
  describe different scopes.
- Compare exact frame bytes and target allocation counts with and without
  pooling in the [GPU resource benchmark](docs/effect-graph-m8-9-gpu-resources.md).

# FrameRudiments 0.4.29

- Render wave and turbulence down to a one-pixel wavelength and up to 4096
  pixels of displacement per axis. Map displacement supports the same
  amplitude range, and radial pinch and bulge use the full `warp_amount` range.
- Support all four polar-wrap borders and preserve the side of a discontinuous
  seam. Tight polar wraps and extreme raindrop settings use a precision shader
  on drivers advertising `GL_ARB_gpu_shader5`. Automatic mode uses the CPU
  reference for those settings on other drivers.
- Check the new limits on the resident and per-node routes, with a required
  Mesa/EGL stress benchmark and a
  [60 fps CPU/GPU seam comparison](docs/effect-graph-m8-9-gpu-spatial.md#full-range-warps).

# FrameRudiments 0.4.28

- Run the rings, droplets and storm raindrop layer warps on OpenGL 3.3 with
  transparent, clamp, repeat and mirror sampling. Both backends use the same
  seeded drop locations and frame timing.
- Keep original alpha aligned with the warped pixels. A standalone resident
  ripple graph makes one source upload and one final readback per frame.
- Use the CPU reference in `auto` for settings outside the GPU precision range.
  The separate wash-away transition runs on the CPU.
- Watch the [three variants side by side at 60 fps](docs/effect-graph-m8-9-gpu-spatial.md#raindrop-ripples)
  and reproduce the HD parity benchmark.

# FrameRudiments 0.4.27

- Run RGBA-map displacement on GPU with all four borders and alpha-weighted
  channel selection, including luminance. A direct source map stays resident.
  A map computed by another node can use the GPU bridge, including an exact
  identity when the map is entirely transparent.
- Run polar wrap on GPU for repeat-border projects, with fractional centres
  and consistent sampling through the angular seam.
- Verify both modes on NVIDIA and through the required Mesa/EGL HD benchmark.
  See the [60 fps map and polar comparison](docs/effect-graph-m8-9-gpu-spatial.md#map-displacement-and-polar-wrap).

# FrameRudiments 0.4.26

- Accelerate wave, turbulence, swirl, radial, mirror, kaleidoscope
  and polar unwrap in OpenGL 3.3, including all four spatial border modes.
- Carry warped original alpha through device-resident forks and into
  host-side mattes and styles. Report the separate transfers when a mixed graph
  needs a host copy of the warped silhouette.
- Keep extreme wave and turbulence parameters and negative radial amounts on the
  CPU reference in `auto`, with a precision-limit rejection in strict GPU mode.
- Include required GPU parity and a [60 fps CPU/GPU comparison](docs/effect-graph-m8-9-gpu-spatial.md).

# FrameRudiments 0.4.25

- Keep prepared plans tied to canonical input paths and checksums when a
  chunked render stages its inputs. Include dependencies registered by the
  compositor in the retained plan.
- Verify newly prepared plans after cache relocation, preserve same-cache
  resume for older plans and reject changed inputs.

# FrameRudiments 0.4.24

- Fix accumulated concat timestamp rounding in stream-copied chunk assemblies.
  Round PTS and DTS independently to the authored frame grid and retain exact
  packet duration without re-encoding pictures or stretching audio.
- Exercise real B-frame H.264/AAC assemblies at 24, 30 and 60 fps, including
  exact native verification and every decoded picture's identity.
- Retain the existing fail-closed frame contract, candidate health and review
  gates. See the measured synthetic timing comparison in the chunk guide.

# FrameRudiments 0.4.23

- Add per-stage visualiser feedback processing scale with full-resolution hooks,
  compositing and clean overlays.

# FrameRudiments 0.4.22

- Register built-in and trusted custom rudiment renderer source through the
  standard pinned input contract. Work-cache staging has both the expected
  checksum and byte count before the first frame.
- Include both cache regressions and a synthetic screenshot and clip.

# FrameRudiments 0.4.21

- Partition mixed effect DAGs into conservative GPU-resident islands around
  unsupported CPU nodes, with exact boundary uploads/readbacks and per-island
  node, draw, allocation and payload telemetry.
- Preserve universal original-alpha semantics by splitting at lineage resets;
  ambiguous multi-exit regions retain the established bridge/CPU route and
  report a machine-readable rejection reason.
- Add a bounded confidence-weighted GPU chroma edge-decontamination pipeline,
  using retained foreground neighbours rather than relabelling feather or
  despill. Radius 0.5â€“12 is GPU eligible; larger valid CPU radii remain explicit
  auto fallbacks and strict-GPU rejections.
- Exercise real-driver parity on Windows' native NVIDIA standalone context and
  the mandatory Linux Mesa/EGL CI route, including mixed-island transfer counts.
- Include an [actual CPU/GPU comparison](docs/media/effect-graph-m8-8-decontamination.png)
  and retained telemetry generated by the documented integration script. A
  video is omitted because the feature changes execution residency and static
  key-edge reconstruction, not time-varying image behaviour.

# FrameRudiments 0.4.20

- Add `raindrop_ripples`, a deterministic refractive spatial warp with three
  related visual models: travelling rings, bounded droplet lenses and seeded
  multi-source storm interference.
- Add the geometric `wash` transition, which reuses the same ripple field to
  refract both clips around a deterministic advancing reveal boundary while
  preserving exact start and end frames.
- Keep every variant random-access and tile-stable so chunk replay, resume and
  distributed frame evaluation do not require mutable fluid-simulation state.
- Expose native effect-graph controls for variant, seed, wavelength, radius,
  phase, amplitude, source count, centre, border handling and mix. Alpha follows
  the same inverse warp as colour.
- Include an [actual three-variant contact sheet](docs/media/raindrop-ripples.png)
  and [silent two-second wash demonstration](docs/media/raindrop-ripples.mp4),
  with an [accessible description](docs/media/raindrop-ripples-transcript.md)
  and a reproducible media generator.

# FrameRudiments 0.4.18

- Expand `procedural_field` from Julia alone to seven deterministic families:
  Julia, Mandelbrot/Multibrot, Tricorn, Burning Ship, Celtic, Buffalo and
  Newton basins. All remain ordinary compositable RGBA/matte/vector sources.
- Add public `escape_time_field()` and `newton_fractal_field()` scalar APIs while
  preserving `julia_escape_field()` and every 0.4.17 Julia control.
- Give the new escape-time and Newton parameters native effect-graph descriptors,
  validation, work budgets and DanceRudiments modulation. Phase and rotation
  use the canonical finite `[-1,1]` range for one exact `2*pi` period with
  byte-identical endpoints.
- Reuse the shared two-to-sixteen-stop palette, colour-space, interpolation,
  coverage and output pipeline across every family.
- Move Windows pytest runs to a probed, unique owned Local AppData root and
  clean each exact run; this avoids stale shared-temp and workspace ACL failure
  cascades. Local work now runs focused tests, while exact-head GitHub CI owns
  the complete CPU/platform/GPU matrices.
- Normalize repository text to LF in Git and explicitly mark media/archive
  formats binary, preventing Windows CR/LF conversion from invalidating
  source-byte hashes.
- Include an [actual seven-family compositor contact sheet](docs/media/fractal-library.png)
  and [silent two-second native-motion loop](docs/media/fractal-library-motion.mp4),
  with an [accessible description](docs/media/fractal-library-motion-transcript.md)
  and retained generation evidence.

# FrameRudiments 0.4.17

- Add a deterministic Julia-set generator to the shared `procedural_field`
  effect-graph source, so fractals can feed ordinary visible composition,
  mattes, transitions, textures and displacement without a private renderer.
- Support the existing stable multi-stop gradient pipeline with two to sixteen
  colour stops, selectable interpolation and output modes.
- Expose the Julia constant, orbit radius, zoom, rotation, iteration count,
  escape radius and power to native DanceRudiments effect-graph controls.
  Recorded samples remain in the canonical finite `[-1,1]` range; Julia phase
  and rotation map that range onto one exact `2*pi` period with joined endpoints.
- Publish public scalar helpers for normalized turns, Julia constants and
  deterministic smooth escape fields, plus focused and full-project regressions.
- Keep CPU release testing aligned with the expanded GPU suite. Real GPU parity,
  transport, kernels and resident spectral/matte tests continue in the required
  no-skip EGL workflow instead of being accidentally collected by a CPU-only
  release build. Windows CI downloads a checksum-pinned immutable FFmpeg build
  that provides both `ffmpeg` and `ffprobe`, instead of depending on
  Chocolatey's unavailable community feed or a rolling package resolver.
- Include an [actual native-motion compositor contact sheet](docs/media/julia-fractal-composite.png)
  and [silent two-second loop](docs/media/julia-fractal-motion.mp4), with an
  [accessible description](docs/media/julia-fractal-motion-transcript.md).

# FrameRudiments 0.4.16

- Rename the ambiguous spectral colour-conversion `l` variable to `l_channel`.
  This resolves Ruff E741 without changing the numerical conversion.
- The immutable 0.4.15 tag remains preserved. Its package publication was
  blocked by lint; 0.4.16 reruns the required full CI, packaging and installed-wheel
  encoding gates before GitHub/PyPI publication.
- Real GPU parity tests now run in the existing EGL-qualified workflow as a
  required part of CI and release validation. CPU/font/FFmpeg matrices select
  the remaining complete suite; both CPU and GPU routes reject skipped tests.
- Existing [actual underlay frames and video](docs/visualisers.md#isolated-underlay)
  remain the relevant media; the identifier-only repair adds no visual behaviour.

# FrameRudiments 0.4.15

- Visualiser stages accept `composite.underlay.source`, a named isolated RGBA
  compositor surface beneath their processed output.
- Layer providers stay out of the clean composition; alpha order, hidden-source
  fallback, shape/mode validation and unknown-source rejection are covered by
  regressions. Existing stage configurations retain their previous behaviour.
- [Actual synthetic frames and video](docs/visualisers.md#isolated-underlay)
  demonstrate shrinking/rotating/fading output revealing a persistent underlay.

# FrameRudiments 0.4.14

- Preflight and render now write an atomic `render-progress.json` and flush a
  human-readable stderr heartbeat every 10 seconds by default.
- A dedicated heartbeat thread reports liveness even while one expensive frame
  is still composing. Status spans single-pass rendering, chunk replay and
  encoding, assembly, verification and final manifest work.
- The status schema retains current/finalized frame counts, elapsed time,
  observed per-frame cost and a provisional ETA. `--progress-seconds` changes
  the bounded cadence without mixing heartbeat text into final stdout JSON.
- Focused regression coverage verifies timed updates with an unchanged active
  frame, durable failure state and final progress state for single-pass,
  bounded-preflight and resumed chunked integration routes.
- Optional `--work-cache`/`FRAMERUDIMENTS_WORK_CACHE` staging now moves all
  checksum-pinned inputs and high-I/O render artifacts to a selected fast
  workspace, while `--reserve-gib` physically reserves the complete declared
  peak plus 2% at both cache and final locations.
- A final output appears only after cached technical QA, complete staging-tree
  hash/size comparison and final-directory promotion. Successful jobs remove
  their cache; interrupted jobs retain recovery evidence but release reservations.
- `cache-status --expect-empty` provides a bounded, non-recursive periodic cache
  health check. Portable guidance recommends a separate physical device without
  embedding any deployment-specific drive letters.

![Generated chunked-rendering architecture diagram](docs/media/chunked-rendering.svg)

Generated explanatory diagram. The feature is a file/terminal evidence contract;
timed tests provide the useful demonstration without manufacturing a UI capture.

# FrameRudiments 0.4.13

- The projectM extra now installs NumPy explicitly, matching PyOpenGL's array
  handler and preventing the misleading `No numpy module present` warning in
  minimal release-local projectM runtimes.
- This dependency correction does not change current render pixels or permit a
  live frozen runtime to be mutated underneath an active render.

![Generated chunked-rendering architecture diagram](docs/media/chunked-rendering.svg)

Generated explanatory diagram; dependency verification is covered by the
package-metadata test and the release pipeline rather than a UI screenshot or
video.

# FrameRudiments 0.4.12

- Render failures now retain structured exception type, module, nonempty
  message, representation, causal chain and traceback evidence. A bare
  `MemoryError()` is explicitly identified instead of becoming a blank error.
- Every render directory receives `candidate-health.json`. In-progress,
  interrupted and unverified MP4s are machine-labelled as unapproved and
  blocked from review/publication; attended review becomes eligible only after
  the existing technical QA passes.
- Setup failures before frame rendering now use the same fail-closed evidence
  path. If memory or storage exhaustion also prevents evidence output, the
  original exception remains authoritative and a missing health file stays a
  closed gate.
- Resumes archive the prior health record, preserve valid finalized chunks, and
  replace the current gate only after full decode, seam and final-output checks.
- Isolated RGBA elements now alpha-composite only their nontransparent bounds,
  avoiding needless full-frame temporary allocation while retaining exact
  pixel output.
- Regression coverage exercises blank memory errors, causal chains, setup
  failures, candidate inventory/gating, pixel equality and interrupted/resumed
  integration output.

![Generated chunked-rendering architecture diagram](docs/media/chunked-rendering.svg)

Generated explanatory diagram; the executable demonstration uses synthetic
media and no private campaign material.

# FrameRudiments 0.4.11

- Visualiser composites can now drive stage opacity, matte opacity, chroma-key
  similarity, key-edge smoothness and despill from named or recorded
  DanceRudiments on the authoritative source clock.
- Every driver stays inside an explicit 0..1 range, supports the existing
  transfer curves, smoothing and combine modes, and records native motion
  provenance plus its final evaluated value in render evidence.
- Butterchurn/projectM feedback keeps advancing when a modulated stage becomes
  faint, so fading a keyed or matted result does not reset its retained state.
- Focused regression coverage exercises every continuous composite parameter,
  rejects missing or duplicate evidence IDs and preserves the existing
  post-stage compositing order.
- The maintained PowerShell test wrapper now gives every pytest invocation a
  unique project-local base temp and removes it immediately in `finally`, so
  successful and failed runs cannot silently accumulate generated fixtures.

![Generated composite-modulation contract diagram](docs/media/composite-modulation-contract.svg)

Generated explanatory diagram; no private campaign media.

# FrameRudiments 0.4.10

- Projects longer than 30 seconds now render as finalized sequential chunks by
  default, with boundaries preferring nearby pinned structural cues.
- Resume verifies a contiguous immutable receipt prefix, replays every retained
  frame from zero to restore temporal and feedback state, and encodes only the
  missing suffix.
- The canonical audio is muxed once after stream-copy video concatenation.
  Every chunk and the final MP4 receive exact frame/CFR and full-decode checks;
  decoded seam hashes detect dropped, duplicated or altered join frames.
- Disk-space guards run before each chunk and final assembly, leaving completed
  chunks safely resumable instead of producing an unapproved truncated MP4.
- CLI controls include `--chunked`, `--single-pass`, `--chunk-seconds`,
  `--resume` and `--min-free-gib`.

![Generated chunked-rendering architecture diagram](docs/media/chunked-rendering.svg)

Generated explanatory diagram; synthetic integration tests contain no private
campaign material.

# FrameRudiments 0.4.9

- Named visualiser matte providers remain available as isolated RGBA data but
  no longer paint their black/white mask artwork into the clean composition.
- A compositor regression test compares the corrected frame with the same
  scene rendered without its provider layer, while confirming that the effect
  chain still receives the provider pixels.
- The existing retained-feedback screenshot in `docs/visualisers.md` remains
  the relevant visual evidence; this patch corrects provider visibility rather
  than changing the demonstrated visualiser output contract.

# FrameRudiments 0.4.8

- Butterchurn and projectM stages now support deterministic post-stage chroma
  keying, edge smoothing and bounded despill.
- The complete VisualStyle effect set can run on a stage's source input,
  retained feedback state, or display output. Retained-feedback treatments are
  written back through Butterchurn's pinned target framebuffer and projectM's
  pinned 4.2 texture-burn API before the next frame.
- A stage can use any named isolated compositor element as an alpha or
  luminance track matte, with inversion and independent matte/stage opacity.
- Keying and matting compose in a documented order over the image that entered
  each stage; later engines receive the already contained result while clean
  routed text remains above the final chain.
- Focused pixel tests cover hard/soft keys, combined key-plus-matte output,
  luminance/alpha multiplication and two-engine stage order.
- Pinned real-engine smoke evidence is included at
  `docs/media/visualiser-feedback-writeback.png`, with source hashes in the
  adjacent JSON receipt.

# FrameRudiments 0.4.7

- `preflight --max-frames N` composes a declared sequential prefix for expensive
  long projects instead of forcing a complete unencoded pass before rendering.
- The manifest records full versus bounded scope, frames rendered, total frames,
  sequential-state behaviour and the explicit later-frame validation limit.
- The final rendered file still receives complete decode, CFR, frame-count,
  audio and encoded-checkpoint verification; bounded preflight does not weaken
  or relabel final technical QA.
- Focused regression coverage preserves default full-preflight behaviour, exact
  prefix boundaries, final-prefix QA capture and fail-closed limits.
- Wrapped-word layout coverage now follows visual reading order across current
  Pillow text metrics instead of assuming every word remains on one row.

![Generated workload illustration for bounded preflight](docs/media/bounded-preflight.svg)

Generated explanatory diagram; not a benchmark or rendered campaign frame.

# FrameRudiments 0.4.6

- Encoding now accepts the complete named libx264 preset range: `ultrafast`,
  `superfast`, `veryfast`, `faster`, `fast`, `medium`, `slow`, `slower`,
  `veryslow` and `placebo`.
- Focused regression coverage verifies every accepted preset reaches the exact
  FFmpeg command and that unknown values still fail closed.
- Linux CI, gallery and release jobs now pin Ubuntu 24.04 so runner-image
  migrations cannot silently change the release environment mid-validation.
- Linux render dependencies use one shared installer with bounded timeouts and
  retries, preventing a stalled package mirror from hanging a release forever.
- Preset strength remains separate from composition resolution, visualiser
  mesh density, frame rate and source sampling. Existing public demonstration
  media therefore remains applicable; no new visual was generated for this
  command-validation-only change.

# FrameRudiments 0.4.5

- Word indicators can now travel between encoded word hits with a configurable
  arc and land on the next word's authoritative frame, while retaining the
  existing after-hit mode.
- projectM stages accept source-time preset timelines and perform bounded soft
  transitions on the existing feedback instance, with every switch recorded in
  render evidence.
- Lyric layers can feed the visualiser only during their final bounded pips when
  a real blank gap follows, allowing the departing line to dissolve into the
  background without contaminating immediate line-to-line changes.
- Project-format and visualiser documentation describe the new contracts;
  focused regression coverage preserves clock, preset trust, routing and
  evidence behaviour. Private campaign artwork and audio remain outside the
  distribution.

## High-detail, palette-controlled visualiser output

- Butterchurn stages accept bounded `mesh_width` and `mesh_height` values. The
  existing 64Ã—48 mesh remains the default; projects can request additional
  spatial detail without changing their encoded dimensions or frame rate.
- Any Butterchurn or projectM stage can apply `output_palette_grade` after the
  engine output and before the next stage or clean routing overlay. Two to
  sixteen ordered CSS colours define a deterministic luminance palette; alpha,
  PCM, feedback state and the source clock remain unchanged.
- The exact mesh and grade configuration is retained in plan and manifest
  evidence. Focused validation covers schema bounds, deterministic pixels,
  alpha preservation, stage order and routed overlays.

![Generated comparison of ungraded and palette-graded synthetic output](docs/media/palette-grade-comparison.png)

Generated test illustration; no private campaign media. A video is omitted
because this stateless grade adds no temporal behaviour to demonstrate.

# FrameRudiments 0.4.4

- Spectrum views accept a validated `style.grid` boolean. Set it to `false` to remove the three fixed dB guide lines while retaining calibrated bars and moving peak holds; label visibility remains independent.
- The existing default remains `true` for backward compatibility. Documentation and focused regression coverage include the no-grid, no-label presentation used by clean campaign visualisers.

# FrameRudiments 0.4.3

- Atlas fire accepts an evidence-recorded three-stop CSS palette ordered as
  shadow, body and core. An optional bounded `palette_vertical` bias can carry
  the shadow colour into visible flame tongues after burn-front placement while
  preserving the source alpha silhouette.
- Filmed and Mantaflow layouts vary deterministic jet scale, playback rate,
  phase, mirroring, angle and placement across wide surfaces, reducing obvious
  repeated strips without introducing a new source clock.
- Invalid palette shapes, colours and bounds fail closed. The focused fire
  suite, configured full suite, package checks and clean-wheel palette smoke
  test cover the reusable contract.
- [Actual synthetic still/video, API, settings and limitations](docs/natural-materials.md).

# FrameRudiments 0.4.2

- Five selectable fire routes: hash-pinned CC0 filmed flame, animated flame
  sprites through the native ParticleEmitter, a bounded 2D buoyant fluid solver,
  original GPU volume ray marching, and actual Blender/Mantaflow bake/import.
  Original noise fire is explicitly stylized; ice adds fractures and frost.
- Bounded `type: "material"` layers, source-time progress, ordinary routing,
  masks/keyframes and per-frame method/settings evidence.
- Optional `[materials]` / `[gpu]` extras, reviewed compact atlases and provenance;
  no model weights or render-time downloads. Original RGBA artwork is preserved at zero burn/freeze; completed
  burn is transparent and freezing preserves source alpha.
- Encoded QA checkpoint extraction now uses bounded 32-term batches; full
  lyric/cue ledgers retain every checkpoint without a giant select expression.
- [Actual synthetic still/video, API, settings and limitations](docs/natural-materials.md).

# FrameRudiments 0.4.1

- Native `rangoli` Bezier-petal renderer with independent scale, rotation and
  lift axes, explicit halo/stroke bounds, transparent fills and optional glow.
- Uses the existing genuine high-resolution font/vector rasterization,
  source-clock sampling, saved native recordings and technical video QA.
- Original texture-free projectM background preset composes through existing
  per-element routing, keeping petals and lyrics clean above the GPU output.
- `demo --rangoli`, regression coverage and [actual synthetic video/still with
  transcript](docs/rangoli.md). No private campaign media or downloaded models.
- Stem analysis/smoothing remain in StemLab and native playback remains in
  DanceRudiments; this release does not duplicate either engine.

# FrameRudiments 0.4.0

## Rendering and authoring

- High-quality spatial and temporal supersampling defaults, improved lyric
  typography, word-following indicators and particle effects.
- Configurable Butterchurn/projectM layer injection and final-output overlays.
- Expanded visualisation galleries, source-bound timing and regression coverage.

## Temporal-first preset descriptions

- Dense frame capture and motion measurements precede neural inference.
- PrismMoves selects a bounded set of representative frames rather than
  captioning every capture, then produces one evidence-linked description per
  preset covering supported movement, visual appearance and observed artefacts.
- Released PixelCue 0.9.1 and PrismMoves 0.2.0 are coordinated through
  analysis-releases.json, including source commits, release URLs and wheel hashes.
- Existing analysis reports can be replayed without new model inference. Sparse
  or failed captures retain explicit limits rather than invented motion claims.
- Windows setup collects matching MinGW runtime DLLs into the project-local
  projectM installation and verifies native loading without changing global PATH.

## Release integrity

- Runtime __version__ and distribution metadata both report 0.4.0.
- The source archive includes the analysis release lock, PowerShell launchers
  and Python support scripts. Downloaded models and local analysis outputs are
  excluded; native runtimes remain separate from the portable Python wheel.
- Release checks verify matching source/module versions and required archive
  contents before publication. Existing checksums, source identity, encoded
  smoke tests and GitHub/PyPI publication gates remain in place.

See README.md and docs/preset-behaviour.md for setup and evidence limits.
Optical-flow and semantic hypotheses do not establish flash safety, artistic
intent or complete coverage of the entire preset catalogue. Native rendering
continues to depend on the target GPU, driver and upstream engine behaviour.

# FrameRudiments unified effect graph, transitions and rendering adapters — implementation roadmap

**Version:** 1.43 — 13 December 2026

**New development priority:** [M16 — GPU-resident scene compositor](gpu-compositor-plan.md).
This planned work covers ordinary sprite, text, particle and camera composition
before the effect graph. Existing GPU graph nodes and standalone transition
adapters do not accelerate that complete pipeline. No M16 runtime is implemented
or selected by this plan; current frozen renders retain their runtime and owner.

M8.8 shipped in 0.4.21. The M8.9 spatial warp increment adds seven GPU warp modes
in 0.4.26 with CPU reference comparisons and a required Mesa/EGL parity gate.
The 0.4.27 increment adds native map displacement and repeat-border polar wrap.
Version 0.4.28 adds the rings, droplets and storm layer warps on GPU.
Version 0.4.29 extends the GPU warp ranges and preserves the polar seam on all borders.
Version 0.4.30 adds bounded reuse of resident targets and optional driver memory snapshots.
Version 0.4.32 adds a portable renderer qualification run for the remaining hardware checks.
Version 0.4.33 adds bounded ISF 2 metadata inspection and typed control discovery.
A proposed M9.2 patch adds a trusted-only, pinned GL Transitions shader
bridge and native progress/time bindings. M9.3 adds bounded multipass
execution; M9.4 adds restricted, reviewed-source admission. Exact-head CI
and cross-vendor acceptance remain pending.
**Owner:** FrameRudiments / DanceFlow ecosystem.
**Baseline:** `framerudiments.project.v1`, `effect_graph`, `effect_graph_controls`, existing compositor and native DanceRudiment modulation.
**Related:** [effect-graph-implementation-plan.md](effect-graph-implementation-plan.md), [effect-graph-design.md](effect-graph-design.md), [effect-graph-matte-amendment.md](effect-graph-matte-amendment.md), [effect-graph-phase-v11.md](effect-graph-phase-v11.md), [project-format.md](project-format.md), [scoped-post-effects.md](scoped-post-effects.md).

## Upgrade qualification continuation

Version 0.4.34 reconciles the newer M9–M15 source with release checks:
native cancellable-preview instrumentation, deterministic obsolete-result
qualification, sample-aligned OTIO audio, supported temporal vision sampling
and the actual three-part OpenUSD runtime version. It also repairs the OTIO
verification CLI invocation and enables Ubuntu's official FFmpeg component in
the hosted dependency installer. See [preview qualification](preview-qualification-s7.md)
and [PR #52](https://github.com/kieransimkin/FrameRudiments/pull/52).

Full platform and native-adapter CI, package admission, installed-wheel smoke,
immutable release and registry readback remain separate gates. M15.5 has shipped
finite OSC and MIDI takes. Its first local-network transport increment is
[finite GStreamer RTP/TCP capture](rtp-tcp-m15.md); see the
[M15 plan](m15-integration-plan.md#m155--live-transport-webgpuvulkan-and-control-protocols)
for remaining phases. Physical-device, third-party-plugin and cross-vendor
acceptance is not inferred from these repairs.

## Scope, principles and non-goals

Unify alpha-aware per-layer styles, independently forked filter branches, arbitrary compositing, two-or-more-input transitions, temporal effects, DanceNotion controls and optional third-party effects in **one** typed graph. The graph must retain FrameRudiments' exact-frame, source-bound DanceRudiment semantics: rendering frame N must not depend on whether N-1 was rendered first, except where a declared temporal dependency is reconstructible from explicitly identified source frames or checkpointed state.

1. Render a source once, then share its immutable image across branches. Branches may composite into subsequent graph nodes.
2. Every meaningful numeric, vector, colour and discrete parameter must have a validated control descriptor and support binding to native DanceRudiment/DanceNotion controls. Do not create a parallel clock or audio-analysis engine.
3. Support original-alpha, post-effect alpha, track-alpha and luminance mattes. Chroma-key selected colours, despill and matte combination must be separately controllable.
4. Declare pixel format, colour space, alpha association, bounds, optional depth/normals/velocity and temporal requirements per node/port.
5. The base install stays small. Expensive models, native plugin hosts, GPU backends and proprietary codecs are strictly optional.
6. No silent fallback that changes image meaning. Unsupported node/device/model/shader combinations produce explicit diagnostics and discoverable capabilities.
7. Existing projects without `effect_graph` must remain byte-for-byte stable under identical dependencies and input media.

**Not in the present milestone:** live temporal feedback, neural generation, OpenFX plugin execution, scene-linear HDR or an alternate GPU runtime. They are independently gated later deliverables.

## Baseline verified in repository

- Existing `src/framerudiments/effect_graph.py`: bounded source, copy, opacity, alpha/luminance matte, chroma key, chromatic displacement and composite nodes; strict DAG validation.
- Existing `src/framerudiments/effect_graph_modulation.py`: native `_Modulator` adapter and immutable per-frame numeric overrides.
- `src/framerudiments/compositor.py`: opt-in graph execution after legacy element and frame effects, using source `frame`, `background` and captured `layer:<id>` surfaces.
- `docs/effect-graph-implementation-plan.md`: original granular project plan and dependency gates.
- Current increment: CPU two-input `transition` node with dissolve, directional wipe and radial reveal, exact endpoints, premultiplied-safe interpolation and native `progress`/`feather`/`center.x`/`center.y` control targets. **Full-project rendering is covered by M2 tests; CI must still confirm the latest commit.**

## Proposed graph API (transition v1)

```json
{
  "effect_graph": {
    "nodes": [
      {"id":"layer:foreground","type":"source"},
      {"id":"layer:background","type":"source"},
      {"id":"mix","type":"transition", "inputs":["layer:background","layer:foreground"],
       "transition_style":"wipe", "direction":"right", "progress":0.5, "feather":0.1,
       "center":[0.5,0.5]}
    ],
    "output":"mix"
  },
  "effect_graph_controls": [
    {"id":"transition-phase","node":"mix","property":"progress",
     "motion":{"kind":"named","pattern":"bounce"},"axis":"y","range":[0,1]}
  ]
}
```

`transition_style`: `dissolve | wipe | radial`. Progress 0 returns input A verbatim; 1 returns input B verbatim. Wipes reveal B toward the given `direction` (`right | left | down | up`); radial reveal expands from normalized `center`. `feather` is normalized across the transition mask, between 0 and 1. This is an *interpolation*, not Porter–Duff source-over. Transparent RGB must not contaminate visible colours; intermediate output remains straight RGBA for the existing Pillow compositor. The current CPU reference operates in display-referred RGBA; **scene-linear interpolation is a future milestone**. Every transition is evaluated at the timestamp provided by the established native motion clock, with no implicit state.

## Required dependencies and interfaces

| Component | Requirement | Milestone | Verification |
| --- | --- | --- | --- |
| Python >=3.11, Pillow >=10 | Required existing base | All | CPU fixtures, alpha regression |
| `dancerudiments>=0.3,<0.4` | Required existing motion contract | M2–M5 | Motion provenance and exact-frame controls |
| NumPy >=1.26 | Optional existing extra; necessary for present CPU transition/chromatic reference | M3+ | Dependency error clearly reported when missing; no import needed if graph inactive |
| pytest >=8, ruff >=0.9 | Development | All | Unit, property, lint, integration jobs |
| ModernGL >=5.11,<6 | Optional existing GPU extra | M8 | GPU-vs-CPU golden images |
| React 19 / TypeScript 5 / Vite 7 / Node >=22 | Existing authoring interface | M10 | npm test, typecheck, build |
| FFmpeg/ffprobe | Optional render/evidence tooling | M11 | Bounded encode/decode smoke |
| OpenColorIO, OpenEXR | Optional production colour/AOV adapters | M12 | Reference colours, roundtrip data |
| OpenTimelineIO | Optional timeline import/export | M13 | Rational timebase, markers, source references |
| ISF / GL Transitions | Shader-format adapter, no native runtime dependency | M9 | Metadata and safe shader fixtures |
| ONNX Runtime + pinned optional models | Experimental analysis pass | M14 | Hash-pinned depth/matte/motion output |
| OpenFX, USD/Hydra, GStreamer, NDI/Spout/Syphon, Vulkan/WebGPU | Research candidates only | M15 | Capability probes and isolated opt-in tests |

All external shader/model/media sources must be pinned or versioned, constrained by project sandbox policies and included in render provenance. Optional dependencies are not imported on the legacy rendering path.

## Granular delivery stages and exit gates

### M0 — Regression baseline and repository audit (existing; revalidate)
- **M0.1** Inventory compositor, project schema, existing scoped effects, masks, supersampling and GPU effect hooks; link actual file paths.
- **M0.2** Store representative golden images for captions, alpha sprites, grouped layers, visualisers and a Kandi Boom rigged-character scene.
- **M0.3** Record existing project output hashes with no effect graph.
- **M0.4** Record CPU/optional GPU availability and versions in CI logs.
- **Exit:** legacy frame hash comparisons pass unchanged; missing GPU is explicit, not silently downgraded.

### M1 — Graph schema and validation (initial core merged; expand)
- **M1.1** Versioned serialization, explicit node/port types and stable identifiers.
- **M1.2** Enforce input counts, unknown fields, duplicate IDs, cycle paths, allocation bounds and dangling nodes.
- **M1.3** Accept source, copy, opacity, chroma, matte, composite and transition nodes.
- **M1.4** Validate every control path at project preparation, including units/ranges and discrete fields.
- **Exit:** invalid projects fail before expensive media rendering; DAG order deterministic.

### M2 — Fork/merge compositor + native control integration (initial core merged; integration gate pending)
- **M2.1** Capture isolated RGBA surfaces once; maintain immutable source image contract.
- **M2.2** Fork one source into independent filter branches; verify no input mutation or unexpected overwrite.
- **M2.3** Integrate node execution with `post_effects` and final compositing without changing legacy output.
- **M2.4** Bind native DanceRudiment controls by stable node/property address; collect evidence and source hashes.
- **M2.5** Run an actual project end-to-end with two timestamps and two modulated branches; verify supersampling.
- **Exit:** full-project CI passes, no-graph baseline stable, outputs differ as expected with native motion.

### M3 — Universal alpha, track mattes, chroma keys and opacity (initial CPU foundation merged; polish)
- **M3.1** Pre/post effect matte input and original/current alpha selection; alpha/luminance key modes.
- **M3.2** Multi-matte boolean/arithmetic combination and inversion, spread/erode/dilate, feather.
- **M3.3** Perceptual chroma key selection, soft threshold, independent despill and edge decontamination.
- **M3.4** Stable track-matte routing (provider need not be visually composited).
- **M3.5** All matte/key/opacity parameters exposed via native control descriptors.
- **Exit:** no green spill in reference keyer fixtures; CPU and GPU match within bounded tolerances.

### M4 — Transition core (current increment: CPU v1)
- **M4.1** Register exactly two RGBA inputs and one RGBA output for transition nodes.
- **M4.2** Implement premultiplied-safe dissolve with exact progress endpoints.
- **M4.3** Implement horizontal/vertical directional wipes and radial centre-out reveals, including feathering.
- **M4.4** Expose `progress`, `feather`, `center.x`, `center.y` to native motion controls; reject invalid ranges.
- **M4.5** Test transparent RGB, endpoint identity, edge direction, bounds, arbitrary frame order and fork isolation.
- **Exit:** isolated CPU transition tests green; before release, full-project native motion test and CI green.

### M5 — Expanded transition families and mattes
- **M5.1** Luma/key/matte-driven transitions; arbitrary graph port as reveal mask, separate feather/threshold.
- **M5.2** Spectral wipe, colour-band segmentation, chromatic motion echo and multi-colour transforms.
- **M5.3** Zoom/rotate/polar/kaleidoscope/liquid displacement transitions.
- **M5.4** Transition stacking/chaining, multi-stage branch outputs and per-input optional preprocessing.
- **M5.5** Beat-locked progress curves, reversed/non-monotonic progress and repeat-clock semantics.
- **Exit:** configurable two-input transition demo across masks and alpha; frame N independent of call order.

### M6 — Alpha-derived layer styles
- **M6.1** Shared alpha silhouette, signed-distance/morphological contour utilities.
- **M6.2** Drop/inner shadow, outer/inner glow, inner/outer/centred outline.
- **M6.3** Bevel/emboss/edge lighting, satin, long shadow/extrusion.
- **M6.4** Alpha-mask overlays, gradient/pattern/colour mapping and compositing blend modes.
- **M6.5** DanceRudiment-modulatable style parameters and retained bounds expansion.
- **Exit:** sprite, text, rig output and grouped layers use identical style contracts.

### M7 — Spatial, spectral and procedural effects
- **M7.1** Arbitrary colour-band selectors in RGB, HSV, OKLab with softness and remapping.
- **M7.2** Independent XY fractional displacement per band, sampling policies and selected-colour recolour.
- **M7.3** Waves, turbulence, vector-field warp, radial/polar transforms and mirror/kaleidoscope.
- **M7.4** Pixel sorting, CRT/glitch/scanline and controlled pixelation/dithering.
- **M7.5** Procedural texture/mask/control-field nodes driven by frequency/motion channels.
- **Exit:** no transparent-edge contamination; control validation and pixel-golden images.

### M8 — GPU graph execution and caching
- **M8.1** Capability registry for Pillow/NumPy/ModernGL and optional backends.
- **M8.2** Texture formats, explicit alpha association and colour-space declarations.
- **M8.3** GPU transition, matte, chromatic, bloom and blur variants.
- **M8.4** Track surface lifetime, texture pooling, shared fork inputs and bounded VRAM use.
- **M8.5** CPU/GPU parity gates, profiling and headless GPU CI evidence; clean CPU fallback when supported.
- **Exit:** documented baseline and performance deltas without regression or hidden GPU→CPU roundtrips.

### M9 — External shader adapters
- **M9.1** Bounded ISF metadata inspection, typed parameter discovery and a
  documented single-pass subset in 0.4.33. [ISF metadata guide](isf-metadata.md).
- **M9.2** GL Transitions two-source/progress adapter, coordinate and time uniform bindings.
  Implementation candidate: [GL Transitions M9.2](gl-transitions.md);
  accept only after exact-head CI and physical-device verification.
- **M9.3** Controlled multipass execution and explicitly bounded shader resources.
  Implementation candidate: [M9.3 controlled GL multipass](gl-transitions.md#m93--controlled-multiple-gl-passes-implementation-candidate); exact-head CI pending.
- **M9.4** Reject untrusted shader includes, unsupported operations and unsafe resource use.
  Implementation candidate: [M9.4 restricted shader admission](gl-transitions.md#m94--restricted-glsl-source-admission-candidate).
  A straight-line GLSL 3.30 subset, full-file pins, opt-in trust, typed host
  uniforms and bounded source complexity are enforced before GPU compilation.
  This is **not** an untrusted GPU sandbox. Exact-head and physical-device gates remain open.
- **M9.5** Golden images + provenance for pinned shader fixtures.
  Implementation candidate: [M9.5 pinned host reference goldens and actual GL receipts](gl-goldens.md).
  Require exact-head EGL comparisons and distinguish software-driver evidence from physical-adapter tests.
- **Exit:** supported imported shaders render reproducibly with mapped DanceRudiment controls.

### M10 — Authoring interface
- **M10.1** Graph node/port editor integrated with current React timeline workspace.
  Implementation candidate: [M10.1 visual authoring](authoring-workspace.md#editing-operations).
  Selectable, deterministic node/port layout, safe unary templates and inspector,
  explicit graph creation, output control and nonmutating JSON export are present.
  M10.2 extends this surface with connection editing and native semantic checks.
- **M10.2** Fork/merge/matte/transition connection authoring and semantic validation.
  Implementation candidate: [M10.2 graph connections](authoring-graph-m10-2.md).
  Atomic ordered input edits, explicit fork/merge/matte/transition templates,
  available project sources and configuration-specific RGBA8 port roles are
  present. The Python validator admits the entire graph and existing native
  control bindings before the current graph draft can preview or export;
  stale responses cannot approve a newer draft. Native pixel qualification and
  exact-head CI remain distinct from device and perceptual acceptance.
- **M10.3** Automatically generated parameter and DanceNotion control editors.
  Implementation candidate: [native generated forms](authoring-controls-m10-3.md).
  All fourteen node kinds expose shared native metadata, including dynamic
  colour/vector, palette/band, timing and chain addresses. Parameter and binding
  edits validate in Python before one undo entry; complete snapshot/selection
  fences preserve source pins, clocks and shader authority. Actual HTTP/TypeScript
  ZIP exports match independent native renders in 22 cases / 88 RGB8 comparisons.
  Browser interaction and exact-candidate platform/GPU CI remain separate gates.
- **M10.4** Transition previews and scrub-safe frame evaluation with quality/performance switch.
  Implementation candidate: [native transition previews](authoring-preview-m10-4.md).
  From/Result/To comparisons use the selected native transition or expanded chain
  stage at one integer frame; Fast/Authored changes output quality while retaining
  native clocks and temporal history. Coalesced requests and decoded-image identity
  checks fence stale output in both normal and transition views. Actual HTTP and
  TypeScript previews match 312 independent transition images plus two normal
  frames; browser paint and exact-candidate CI remain separate gates.
- **M10.5** Round-trip JSON fixture and undo/redo tests.
  Implementation candidate: [complete history and native round trips](authoring-roundtrip-m10-5.md).
  Shared immutable history/export modules preserve complete snapshots, source
  pins and clocks; history revisions fence async work even after undo/redo returns
  to an older snapshot. Equal edits preserve redo, exports avoid admitted input
  collisions, and checked-in independent fixture states qualify mixed edits,
  ZIP extraction, native reload/re-export and CLI-rendered output. Exact-candidate
  CI and browser/device acceptance remain separate gates.
- **M10.S — seekable adaptive real-time streaming preview (S0–S7 candidates).**
  [Dedicated S0–S7 implementation plan](seekable-adaptive-streaming-plan.md):
  [S0 clock/quality/telemetry contracts](preview-stream-s0-contract.md) and
  [S1 persistent monotonic frame storage](preview-frame-cache-s1.md) define
  authoritative timing, cache identities, generation-fenced quality upgrades,
  quotas and recovery. [S2 seek transport](preview-stream-s2.md) supplies the
  coalesced queue and loopback SSE. [S3 adaptive fidelity](preview-stream-s3.md),
  [S4 isolated Q5 refinement](preview-stream-s4.md) and
  [S5 dependency invalidation](preview-stream-s5.md) provide target-FPS
  hysteresis, latest-cursor seeking, monotonic upgrades and transitive temporal
  dependencies. [S6 verified seeking](preview-stateful-seek-s6.md) adds native
  bounded-history reconstruction and authored-Q5 feedback prefix replay with
  independent reset/parity checks. It retains bounded verification receipts,
  not serialized engine checkpoints. Exact-head native-engine/platform CI
  qualification remains open. [S7 measurement and profiling](preview-qualification-s7.md)
  supplies bounded session receipts, native load/seek galleries and CPU/software-EGL
  CI profiling through the existing release-validation dependency.
  M11.1–M11.2 retain the wider temporal-engine scope.
- **Exit:** editor exports a valid project that matches CLI-rendered output.

### M11 — Temporal engine, media and CI showcases
- **M11.1** Temporal dependency declarations (past/future frame indexing) and deterministic scheduling.
  Implementation candidate: [exact native scheduling](temporal-scheduling-m11-1.md).
  Immutable rational references and explicit boundary policies build bounded,
  canonical dependency plans. The production compositor executes these plans
  for native subframes, historical shutter samples and final output; shared
  sources execute once and repeated input weights are preserved. Exact source
  cycle identity corrects short-repeat history leakage. Native inspection and
  bounded signed complete-frame sampling expose the same scheduler. Independent
  rational/native fixtures compare sequential, shuffled and actual CLI-encoded
  output. Exact-candidate platform/GPU CI and device/perceptual acceptance remain
  separate gates.
- **M11.2** Feedback history with explicit delay, checkpoints and bounds; random-access reconstruction.
  Implementation candidate: [native feedback history](feedback-history-m11-2.md).
  An explicit positive encoded-frame delay and exact repeat/programme resets
  drive a bounded linear-light recurrence after native source sampling. Full
  immutable history checkpoints bind source, configuration, runtime and backend
  identity; cancellation/failure leaves prior committed state intact. Read-only
  reconstruction plans, trusted digest-pinned restore, authored-Q5 preview
  progress and reset-aware invalidation share this native owner. Independent
  sequential, shuffled, restored and CLI-encoded fixtures measure exact pixels
  and actual work saved. Opaque external-engine checkpoints, candidate GPU/
  platform CI, browser interaction and perceptual acceptance remain separate.
- **M11.3** Motion echoes, directional blur, slit-scan and time-remapping effects.
  Implementation candidate: [bounded native temporal FX](temporal-fx-m11-3.md).
  Exact frame-addressed RGB8 taps, rational source interpolation and
  repeat/programme boundaries produce native motion echoes, observed-frame
  directional exposure and slit-scan without inventing optical flow. Read-only
  plans, bounded fan-out/memory, M11.2 feedback integration and source-change
  reach are included; exact-head CI, full encoded qualification and physical-
  device/perceptual acceptance remain separate gates.
- **M11.4** Video input/output adapters with rational timebase handling.
  Implementation candidate: [exact decoded presentation-PTS import and rational
  CFR MP4 export](video-io-m11-4.md). A read-only SHA-pinned local-video index
  preserves VFR/B-frame presentation times as exact rationals and selects
  frames with explicit floor/ceil/nearest and boundary policy. A pinned RGB
  frame manifest encodes video-only H.264 with an explicit rational clock;
  every output PTS and full decoded stream are independently checked before
  atomic no-overwrite publication. Existing project clocks remain unchanged.
  Exact-head Windows/Linux FFmpeg CI, native-project source integration and
  physical-device/perceptual acceptance remain separate gates.
- **M11.5** CI-published Kandi Boom ⇄ visualiser, matte and spectral transition gallery.
  Implementation candidate: [M11.5 character and native visualiser comparisons](m11-5-character-gallery.md).
  Immutable Git-pinned real Kandi Boom screenshot captures are combined with
  actual native synthetic-spectrum renderer output in three working effect-graph
  transition paths. Each authored frame is checked against shuffled
  random-access pixels, then exported through M11.4's verified rational
  H.264 video adapter with checksummed frames, posters and source receipts.
  These upstream stills are **not live rigged animation**; synthetic
  spectrum values are **not music measurements**. True source-audio
  synchronisation, animated FBX playback, deployed Pages and perceptual
  approval remain explicit outstanding gates.
- **Exit:** sequential vs nonsequential renders agree; CI publishes inspected media and metadata.

### M12–M15 — Optional production and ecosystem integrations
- **M12 Colour + AOV:** OpenColorIO/ACES, HDR buffers, EXR depth/normals/velocity roundtrip.
  M12.1 implementation candidate: [pinned scene-linear colour and lossless float32 AOV
  interchange](colour-aov-m12.md). Opt-in OpenColorIO colour conversion,
  checksum-pinned authored R/G/B, alpha, depth, normals and velocity channels,
  strict resource checks and independently decoded ZIP OpenEXR receipts.
  Existing RGB8 compositor/production encoder remain untouched. Native CPU
  geometry integration is described below; M12.3 ACES/GPU-HDR parity remains
  separately gated. No depth or motion is invented from RGB images.
  M12.2 implementation candidate: opt-in [native CPU solid-mesh AOV capture](colour-aov-m12.md#m122--native-cpu-solid-mesh-hdr-and-geometry-aovs).
  The real torus/sphere/terrain projector supplies unclipped scene-linear GGX,
  native reciprocal-Z depth, camera-facing facet normals and explicitly sourced
  adjacent-frame motion vectors. EXR receipts preserve channel identities.
  Normal RGB8 renders remain unchanged. This is geometry AOV capture, not
  inferred optical flow. M12.3 implementation candidate adds [float32 OpenGL
  AOV capture and pinned ACEScg reference](colour-aov-m12.md#m123--gpu-float32-aovs-and-pinned-acescg-reference),
  source-matched CPU/GPU geometry comparisons, GL driver identity and actual
  EXR/image parity artifacts. Software-EGL CI and colour-space roundtrips are
  acceptance gates; independent GPU shading, physical HDR output and devices
  remain separately gated. The CI Pages site also publishes a live, entirely
  offline [shared timeline viewer](https://kieransimkin.github.io/FrameRudiments/timeline/)
  with generated synthetic audio; it is not native preview service hosting.
- **M13 Timeline:** OpenTimelineIO clip/transition import-export, precise duration and source provenance.
  Implementation candidate: [M13 exact-frame OTIO interchange](timeline-interchange-m13.md).
  Strict flat audio/video tracks, clips, gaps, standard dissolves, tagged wipes
  and source-clocked markers roundtrip with explicit 24000/1001–60000/1001
  rational output FPS, verified relative media identity and no silent sample
  quantisation. A native pinned-project audio/cue export and downloadable OTIO
  companion for the public React timeline are provided. Full nested editorial
  structures, render-graph conformance and completed native CI are separate gates.
- **M14 Computer vision:** optional ONNX segmentation/depth/flow outputs with model checksums and memory limits.
  M14.1 implementation candidate: [pinned offline CPU inference](vision-inference-m14.md).
  A strict static float32 NCHW contract accepts locally pinned, trusted ONNX
  models and exact RGB8 PNG inputs; produces typed segmentation probabilities,
  model-relative depth or previous-to-current optical flow with bounded pixels,
  a time-limited worker, SHA-256 output receipts and no network/model downloads.
  These are inferred estimates, never M12 native geometry or metric depth.
  Windows/Linux ONNX Runtime CPU qualification is required for acceptance.
  M14.2 implementation candidate: [versioned profiles and content-addressed graph sources](vision-inference-m14.md#m142--versioned-model-profiles-and-native-effect-graph-sources).
  Explicit frame-addressed `vision:<id>` sources provide segmentation alpha,
  relative-depth previews and model-flow displays to the existing effect graph.
  Cache keys include pinned models, images, profiles, runtime and implementation;
  reads independently verify the estimate bytes and provenance receipts.
  Changed shared inputs conservatively invalidate dependent preview frames.
  Prewarming can run inference before rendering, with quotas and rollback.
  No implicit model downloads, flow-as-geometry, GPU model providers or
  unsupported temporal/spatial supersampling are claimed. M14.3 will qualify
  accelerated model providers, resource budgets and device parity separately.
- **M15 Experimental adapters:** isolated OpenFX host, OpenUSD/Hydra, GStreamer/NDI/Spout/Syphon, Vulkan/WebGPU, OSC/MIDI. Each integration requires licensing review and CI capability declaration before shipping.
- **M16 GPU scene compositor:** staged GPU residency for ordinary layers,
  fractional camera/sprite transforms, masks/blends, cached rich-text surfaces,
  particles/materials and exact-clock temporal integration. See the
  [implementation stages, compatibility rules and acceptance gates](gpu-compositor-plan.md).
  This is planned development, separate from the existing effect-graph backend
  and from hardware video encoding. First establish a reproducible optimized-CPU
  baseline; qualify the opt-in compositor before changing any new-job default.
- **Exit:** no new hard runtime dependencies, pinned reproducible fixtures, explicit availability documentation.

## Test matrix and release evidence

| Test class | Cases | Gate |
| --- | --- | --- |
| Schema fuzzing | unknown kinds/fields, cycles, missing inputs, malformed types, NaN/inf, excessive bounds | Reject with actionable errors |
| Transition pixels | `p=0/1`, `p=0.5`, transparent RGB, feathered edges, reversed directions, radial centre | Exact endpoints; pixel tolerances ≤1 for 8-bit reference |
| Graph semantics | shared immutable forks, source reuse, merge order, matte and chroma across branches | Repeatable outputs and unmodified inputs |
| Controls | native named/recording motion, repeat clock, clamped ranges, smoothing, random frame order | Deterministic and provenance-tracked |
| Compatibility | without `effect_graph`, without NumPy/GPU extras, legacy post effects/routing | Unchanged baseline or explicit dependency gate |
| Integration | live `Project` → `Compositor` → RGB encoder and temporal supersampling | Entire pipeline runs without loss of alpha/mattes |
| GPU | texture transfer/parity, memory bounds, deterministic shader sampling | Baseline/golden comparison and measured resources |
| External formats | invalid/untrusted model, shader, media or file path | Explicit reject; no filesystem escape |
| Packaging | wheels, optional extras, supported Python versions, app build | Artifact installation and CI pass |

**No milestone is considered complete solely because isolated CPU tests pass.** The code branch must pass `python -m pytest tests -q` on a full checkout, Ruff, the relevant authoring checks, reproducible render-fixture comparisons, and CI review. Preserve skipped GPU/optional integration tests as clearly labelled evidence rather than counting them as a success.

## Research/integration references (further engineering verification required)

- OpenFX image-effect plugin API and transition contexts: https://openfx.readthedocs.io/
- GL Transitions shader convention and gallery: https://gl-transitions.com/
- Interactive Shader Format (ISF) metadata and multipass buffers: https://isf.video/
- OpenColorIO documentation: https://opencolorio.readthedocs.io/
- OpenImageIO and OpenEXR: https://openimageio.readthedocs.io/ ; https://openexr.com/
- FFmpeg filters and libplacebo: https://ffmpeg.org/ffmpeg-filters.html
- OpenTimelineIO: https://opentimelineio.readthedocs.io/
- ONNX Runtime execution providers: https://onnxruntime.ai/docs/execution-providers/
- OpenUSD/Hydra: https://openusd.org/
- GStreamer: https://gstreamer.freedesktop.org/

These are architectural reference points and prospective adapters. Merely citing a standard does not establish compatible runtime integration or performance.

## M2 integration hardening — implementation v13 (pending full CI confirmation)

The v13 increment adds `effect_graph_integration.py` and integration tests under
`tests/test_effect_graph_project_integration.py`.

- The compositor validates all **reachable** graph source nodes against known layer/scene/text IDs at construction time; unknown sources fail before frame rendering.
- An inactive but valid layer/text source is represented by an all-transparent RGBA image, preserving correct transitions even when only one branch has content.
- Isolated `background` is not mutated while subsequent layers are alpha-composited; it remains a reusable source separate from `frame`.
- When `scene` is a requested graph source, the scene hook is rendered in isolation and captured even without scoped post effects or visualiser routing.
- Project evidence includes the authored graph and control declarations; source-clocked modulation continues through the existing native `_Modulator`.
- Install `pip install -e ".[effect_graph,dev]"` to run the CPU effect-graph integration suite, or use the preexisting `gpu` extra. NumPy stays optional for projects that do not invoke NumPy-backed effects.

### Required local/CI verification

```bash
python -m pytest tests/test_effect_graph.py tests/test_effect_graph_modulation.py tests/test_effect_graph_transitions.py tests/test_effect_graph_integration.py -q
python -m pytest tests/test_effect_graph_project_integration.py -q
python -m pytest tests -q
```

`test_effect_graph_project_integration.py` uses a generated, hash-pinned synthetic
project and an installed TTF font. It does not require private assets, a GPU,
or FFmpeg. If no font is available it skips with a clear reason; CI must install
a font and use `FRAMERUDIMENTS_TEST_FONT` so the integration tests actually run.

The M2 acceptance gate remains open until this full suite runs on a complete
checkout. Future M3 stages add matte combination, perceptual keys, edge refinement
and the wider DanceNotion control schema. M4 extends spectral displacement beyond
RGB, M5+ add advanced transitions and temporal effects.

## M3 CPU matte/keying foundation — October 27, 2026

See [effect-graph-m3-mattes-and-keying.md](effect-graph-m3-mattes-and-keying.md) for schema,
operation ordering, parameter ranges, example project, and acceptance tests.
This increment implements multi-input mattes (multiply/min/max/add/subtract/difference/screen),
signed fractional erosion/dilation, independent matte and branch opacity,
RGB/OKLab multi-key chroma, optional edge feather/despill/decontamination,
and native DanceRudiment binding for meaningful numeric **and categorical** parameters,
including per-entry key-colour channels.
Legacy two-input alpha/luminance matte and default RGB key configurations retain
existing defaults. `tests/test_effect_graph_mattes.py` supplies reference tests.

**Do not mark all of M3 complete yet:** full parameter metadata discovery, source-alpha
selection, pre/post placement, GPU parity, 4K/8K benchmarks, editor controls and
visual regression references are still required.


### M3.2 — Alpha lineage / configurable matte placement (increment following v14)

- [x] Carry immutable source alpha across unary effects; reset lineage on multi-input merge and transition.
- [x] `alpha_source=current|original` on matte and chroma key nodes, with strict early validation.
- [x] Native categorical DanceRudiment binding for `alpha_source` and unchanged v14 defaults.
- [x] Pre/post processing matte placement through explicit graph connections and forked branches.
- [x] Pixel-level regression fixtures plus deterministic synthetic visual evidence generator.
- [ ] Full project CI matrix and actual GPU execution parity for alpha/matte/keying operations.

Implementation details: [effect-graph-m3-alpha-lineage.md](effect-graph-m3-alpha-lineage.md).


## M3.3 GPU matte/keying backend (v16 incremental patch, 27 October 2026)

Implementation: optional ModernGL node accelerator, opt-in project backend
(`cpu`/`gpu`/`auto`), 8-input alpha/luma matte shader, multi-key RGB/OKLab
shader, bounded separable morphology and Gaussian blur, alpha lineage and
despill. See [effect-graph-m3-3-gpu-mattes.md](effect-graph-m3-3-gpu-mattes.md).

The M3.3 Mesa/EGL shader parity workflow passed for commit `96e7ab3`. Independent
hardware profiling and edge-decontamination parity remain pending. Deferred:
GPU edge decontamination, radii beyond GPU limits, texture-resident graph
scheduling, advanced HDR colour management and GPU-temporal feedback.

### M4.1 — arbitrary spectral bands (new CPU increment)

The `spectral_displacement` graph node provides up to eight independent RGB,
HSV or OKLab colour-selective bands with recolouring, XY displacement, per-band
opacity, output alpha modes and animated controls. Existing RGB splitting is
unchanged. This is a CPU reference, and GPU strict mode rejects it until an
independent parity-tested shader is provided. See
[effect-graph-m4-spectral.md](effect-graph-m4-spectral.md) for the complete
schema, performance constraints and M4.2–M4.4 development gates.

The general CI of `96e7ab3` failed at Ruff before pytest because of eight
single-line statements in `effect_graph_gpu.py`. The same M4 patch fixes them;
full CI must now pass before M4.1 is considered fully integrated.


### M4.2 — GPU spectral displacement (increment following M4.1)

- [x] OpenGL 3.3 per-band sampling, RGB/HSV/OKLab selection, recolouring,
  alpha clipping, overlay/replace, independent XY offsets and global mix.
- [x] Bounded ping-pong framebuffer execution and lazy optional ModernGL use.
- [x] CPU/GPU dispatch and unsupported-resource fallback tests.
- [x] Real EGL parity and deterministic repeat tests added to the GPU CI job.
- [x] M4.1 Ruff E741 naming regression fixed without changing CPU calculation.
- [x] HD end-to-end CPU/GPU benchmark in CI; optional gated 4K and 8K runs.
- [ ] Require a green actual ModernGL/EGL parity run before marking M4.2 complete.
- [ ] Evaluate cross-vendor GPU parity and record measured 4K/8K throughput.

Details and acceptance gates: [effect-graph-m4-2-gpu-spectral.md](effect-graph-m4-2-gpu-spectral.md).
These effects still use the node-level CPU/GPU bridge, not a GPU-resident DAG.


### M5.1 — Matte/luminance/chroma-driven transition foundation (v19)

- [x] `transition_style=matte` requires 3 graph inputs: outgoing RGBA, incoming RGBA and independent matte source.
- [x] Existing 2-input dissolve/wipe/radial transition styles preserve their inputs and rendering behaviour.
- [x] Matte selection from alpha, alpha-weighted luminance or colour-key selection (RGB/OKLab).
- [x] Numeric DanceRudiment control of `progress`, `threshold`, `feather`, `mask_gamma`, key-colour RGB components, tolerance, softness and per-node opacity.
- [x] Categorical DanceRudiment control of matte mode, inversion and RGB/OKLab key-space.
- [x] Exact transition endpoints, premultiplied-alpha colour interpolation and deterministic arbitrary-timestamp rendering.
- [x] Unit tests, real-project synthetic-media tests and 12-panel deterministic evidence generator.
- [ ] Full repository CI acceptance, then GPU-native matte-transition shaders (M8.3).

Detailed schema and tests: [effect-graph-m5-1-matte-transitions.md](effect-graph-m5-1-matte-transitions.md).

**Existing CI repair:** the main CPU matrix must ignore the GPU-only
`tests/test_effect_graph_gpu_spectral.py` module, which runs in the required
reusable `effect-graph-parity` workflow. Keep the no-skips assertion for the
remaining CPU suite and require both CI jobs for acceptance.


### M5.2 — spectral colour-band transitions (v20, 29 October 2026)

- [x] `transition_style=spectral` with exactly two inputs and up to eight stable-ID colour bands.
- [x] Separate RGB/HSV/OKLab selection colours for outgoing/incoming layers, independent reveal timing, source/expanded alpha, arbitrary selection masks and bounded recolouring.
- [x] Fractional outgoing/incoming XY displacement and stateless spatial echoes (not previous-frame video feedback).
- [x] Native numeric and categorical DanceRudiment control paths for per-band parameters and transition mix, with frame-local validation.
- [x] CPU reference, deterministic visual QA generator, benchmark script and new regression tests.
- [x] CI regression test correction for the over-saturated M5.1 native-matte fixture without changing production defaults.
- [ ] Full project compositor smoke tests and full CI on the committed result.
- [ ] GPU transition shader, CPU/GPU parity across RGB/HSV/OKLab, and actual HD/4K/8K measurements. These are distinct from the already verified M4 spectral-*displacement* GPU shaders.

Details: [effect-graph-m5-2-spectral-transitions.md](effect-graph-m5-2-spectral-transitions.md).
This is a CPU-first transition increment; strict GPU rejects spectral transition nodes until a dedicated implementation is verified.


### M5.3 — Geometric transition families (v21, 30 October 2026)

- [x] Five deterministic two-source CPU styles: zoom, rotate, polar, kaleidoscope and liquid.
- [x] Validated control schema: progress, strength, zoom, rotation, twist, segments,
  frequency, amplitude, phase, centre and direction.
- [x] Native DanceRudiment numeric modulation through the existing graph adapter.
- [x] Tile-bounded alpha-correct bilinear transforms with exact endpoints and
  explicit transparent-border policy.
- [x] Fork/composite, random-access and colour-fringe regression tests; visual
  evidence generator and bounded CPU benchmarking.
- [ ] Full project-render and strict CI matrix confirmation after merge.
- [ ] Optional ModernGL GPU implementation and measured HD/4K/8K parity (M8).

Details: [effect-graph-m5-3-geometric-transitions.md](effect-graph-m5-3-geometric-transitions.md).

### M5.4 — Multi-source transition chains and independent input effects (v22)

- [x] Declarative `transition_chain` expansion into the ordinary effect DAG,
  preserving source rendering and avoiding a second execution engine.
- [x] Two to eight ordered input sources with one individually controlled
  transition stage per adjacent input; the output is reusable by other nodes.
- [x] Up to four optional unary preprocessing effects per input, with stable
  compiled node addresses for native DanceRudiment controls.
- [x] Arbitrary earlier graph outputs can serve as inputs, including nested
  chains, independently processed forks and track-matte inputs.
- [x] Full graph validation (cycles, missing inputs, IDs, limits, parameter
  ranges), deterministic random-access rendering and source immutability tests.
- [x] CPU chain-vs-explicit-DAG parity, parallel branch tests, generated-project
  integration fixtures and reproducible visual evidence tooling.
- [ ] Run full Windows/Linux CI and real-project integration in the complete
  repository after merge; optional GPU acceleration belongs to M8.

Details: [effect-graph-m5-4-transition-chains.md](effect-graph-m5-4-transition-chains.md).
M5.5 follows with beat-locked and non-monotonic progress presets.

### M5.5 — Beat-authoritative transition timing (v23 merged)

- [x] Optional, validated `timing` object on every transition, including expanded `transition_chain` stages.
- [x] Reuse existing source and continuous beat authorities (including variable BPM maps and repeated audio).
- [x] Beat-aligned start, duration, phase offset, once/loop/pingpong cycling, independent period and optional stepped progression.
- [x] Reversible/non-monotonic presets and authorable bounded keyframe curves.
- [x] Every meaningful timing scalar/enum accessible through the existing native `effect_graph_controls` interface; explicit progress control takes precedence.
- [x] Stateless exact-frame/random-access behaviour; original graph configuration stays unchanged.
- [x] Focused graph, chain and visual-fixture tests plus hash manifest; synthetic project tests added.
- [x] Baseline `de0b4bb` main CI, Windows/Linux Python matrices, visualiser acceptance and dedicated GPU parity succeeded (run `41275482304`).

Detailed contract: [effect-graph-m5-5-beat-timed-transitions.md](effect-graph-m5-5-beat-timed-transitions.md).

v22's general CI initially failed at Ruff F401 for an unused `ImageFont` import in
`integration/build_effect_graph_m5_4_visuals.py`; the v23 patch removes the
unused import. The dedicated GPU parity workflow was green on the v22 baseline.


### M6.1–M6.2 — Alpha geometry and first layer styles (v24)

- [x] Checked alpha-only crops, transparent padding, fractional morphology,
  inside/outside contour bands and subpixel placement.
- [x] Bounded pixel-centre signed Euclidean distance helper, verified against an
  independent brute-force reference; normal styles preserve soft alpha directly.
- [x] Drop shadow, inner shadow, outer glow, inner glow and outer/inner/centred
  outline using one unary `layer_style` node.
- [x] Original/current-alpha selection, effect-only branches, independent source
  fill and universal output opacity; inner effects preserve soft coverage.
- [x] Discoverable typed controls and existing native scalar/colour/enum binding
  paths, including transition-chain input preprocessing.
- [x] Synthetic render gallery and focused graph regression coverage.
- [ ] Execute the included real-project/native-clock/supersampling tests and full
  package suite on the complete checkout; pass Ruff and exact-head CI.
- [ ] GPU-native styles, CPU/GPU parity, broader blend modes, bevel/emboss and
  distance-aware resource optimisation remain later milestones.

Contract: [effect-graph-m6-alpha-layer-styles.md](effect-graph-m6-alpha-layer-styles.md).
Example: [`examples/effect-graph-m6-styles.json`](../examples/effect-graph-m6-styles.json)
(project fragment using existing source IDs, not an unpinned standalone project).
The v24 package is incremental on `de0b4bb`; it does not require replacing the
project loader, compositor, native motion definitions or GPU workflow.

## M6.3 — bevel, emboss, directional rim, satin, extrusion and long shadow (v25)

Base: `1cb7c216029ccd17cf89088fd51f77882c7ba24f` (v24).
See [the full M6.3 contract](effect-graph-m6-3-relief-and-extrusion.md).

- [x] Extend the existing `layer_style` registry; no new compositor or signal engine.
- [x] Signed-distance height/ridge normals, directional highlight/shadow colours.
- [x] Inner/outer/centred edge lighting and displaced-alpha satin.
- [x] Fractional, bounded max-coverage silhouette sweeps and depth fade/colour.
- [x] Discoverable numeric and categorical controls, original/current alpha,
  effect-only output, fill/output opacity, forks and chain preprocessing.
- [x] Independent image/graph assertions, resource guards and reproducible QA.
- [ ] Run the real native-project tests and full repository lint/test matrix on v25.
- [ ] GPU-native style execution/parity (later acceleration milestone, not delivered).

Local evidence is in the delivery's verification report: focused snapshot tests
and exact-baseline patch checks are not a substitute for full repository CI.
The distance-field area cap and sweep work limits remain explicit; do not infer
unrestricted full-frame 4K/8K support or native-mesh extrusion.

Next: **M6.4 — alpha-masked colour/gradient/pattern overlays and blend modes**.


## M6.4 — Alpha-masked overlays and blending (v26, 1 November 2026)

- [x] Colour, five gradient geometries and four procedural pattern overlays.
- [x] Live RGBA graph-source textures with repeat/mirror/clamp and alpha-safe bilinear filtering.
- [x] Stable-ID gradient stops: position, colour and opacity control; sRGB/linear-sRGB/OKLab interpolation.
- [x] Sixteen shared colour-blend functions for overlays and ordered graph composites.
- [x] Coverage-preserving combined paint and original/current alpha effect-only exports.
- [x] Native binding target validation, metadata, branch/chain reuse and row-tiled bounded kernels.
- [x] Focused numerical, alpha, graph, bounds and real visual-regression tests.
- [ ] Execute supplied real-project/native-control acceptance and full repository CI on merged v26.
- [ ] GPU-native overlay/blend variants and cross-vendor image parity (later GPU milestone).

See [M6.4 specification](effect-graph-m6-4-overlays-and-blending.md) and
`examples/effect-graph-m6-4-overlays.json`. The next planned M6.5 work consolidates
style-control/capability and bounds reporting with cross-renderer acceptance;
it must not treat these CPU kernels as GPU-resident implementations.


### M6.5 — consolidated style discovery, bounds and acceptance (v27)

- [x] Fourteen style families plus texture-pattern input-arity capabilities; no fake GPU claims.
- [x] Detached descriptors with configured/factory defaults, applicability, units, stable addresses,
  joint stop constraints and topology-safe choices, including chain preprocessing.
- [x] Per-node conservative support, actual post-opacity alpha and explicit clipping candidates.
- [x] Transactional sample reports through the existing compositor graph handoff; a public accessor
  labels the last temporal subframe without claiming shutter-wide bounds.
- [x] Extended numeric style ranges mapped through the existing native driver, with ordinary ranges unchanged.
- [x] Focused pixel/metadata regression, reproducible report exporter and real-package acceptance cases.
- [x] Correct v26 overlay test sample phases while retaining actual native motion and image assertions.
- [ ] Run new native acceptance, Ruff and complete CPU/font/FFmpeg CI on the merged increment.
- [ ] Rigged-mesh/shutter-union coverage, GPU-native styles and high-resolution hardware measurements.

See [effect-graph-m6-5-style-contract.md](effect-graph-m6-5-style-contract.md).
The static capability catalogue and sample reports do not create new effects or
change the canvas. The underlying raster primitives and source clocks are unchanged.
M6 is not release-accepted solely on the isolated snapshot tests. Next: M7 spatial
and procedural effects, reusing M4 spectral primitives rather than duplicating them.


### M7.3 — reusable spatial warps (v28)

M7.1–M7.2 reuse the existing M4 spectral selection/displacement implementation.
M7.3 introduces a normal `spatial_warp` node: wave, coherent turbulence, swirl,
radial pinch/bulge, mirror, kaleidoscope, polar wrap/unwrap and two-input RGBA-map
displacement. It reuses the established alpha-safe samplers and transports source
alpha lineage through the same coordinate map. All meaningful parameters have
validated native control paths, descriptors and topology-safe category choices.

- [x] CPU coordinate fields, row-tiled sampling and explicit border modes.
- [x] Original-alpha transport, independent forks and chain preprocessing.
- [x] Exact neutral shortcuts, source immutability and deterministic seek tests.
- [x] Executable example, actual rendered evidence and capability discovery.
- [ ] Real native Project/Compositor tests, full repository lint/tests and CI.
- [x] Initial GPU kernels and real-driver benchmarks for the M8.9 modes.

Details: [effect-graph-m7-3-spatial-warps.md](effect-graph-m7-3-spatial-warps.md).
M7.4 glitch/pixel effects and M7.5 procedural control textures remain next; this
change does not mark all of M7 complete.


### M7.4 — stylised pixel and raster effects (v29)

- [x] Unary `raster_effect` node: pixelation, segmented stable pixel sorting,
  ordered/noise dithering, pixel-integrated scanlines, CRT styling and seeded glitch bands.
- [x] Alpha-safe cell means, bilinear resampling, RGB splitting and fractional mix;
  original-alpha lineage follows spatial operations and sort permutations.
- [x] Native numeric/categorical controls, descriptors, reachable-node manifest,
  fork/chain integration, resource limits and explicit CPU/GPU policy.
- [x] Focused reference tests, real native acceptance cases, executable example,
  deterministic rendered evidence and benchmark tooling.
- [ ] Run the new native cases and complete cross-platform lint/test CI.
- [ ] GPU-native raster kernels, cross-vendor parity and GPU-resident DAG (M8).

See [M7.4 specification](effect-graph-m7-4-raster-effects.md). These are stylised
image operations, not physical CRT emulation, video-codec corruption or temporal
datamoshing. M7.5 procedural texture/control-field nodes are next.


### M7.5 — procedural textures, masks and control fields (v30)

- [x] Same-canvas `procedural_field` generator using one dimension/coverage reference.
- [x] Constant, linear/radial/angular, stripe/ring/checker, value-noise/fBm/ridged and cellular fields.
- [x] Explicit grayscale, white-RGB alpha-mask, premultiplied palette and signed-RG vector output.
- [x] Independent, gradient and curl-derived vectors with exact byte-128 neutral encoding.
- [x] Native controls, stable palette IDs, detached descriptors and reachable-node capability manifest.
- [x] Reuse existing noise, palette, matte, transition, pattern-overlay and displacement mechanisms.
- [x] New generated-alpha lineage, immutable forks, chain preprocessing and bounded row-tile execution.
- [x] Focused reference/consumer tests, real native test module and reproducible visual/benchmark tools.
- [ ] Run real-project/recorded-frequency-lane acceptance, Ruff and full cross-platform CI.
- [ ] GPU kernels, surface lifetimes/pooling, cross-vendor parity and hardware measurements (M8).

See [M7.5 specification](effect-graph-m7-5-procedural-fields.md) and
`examples/effect-graph-procedural-fields.json`. Value noise is not Perlin/simplex;
curl-derived maps are not fluid simulation. No audio analysis, hidden clock,
shader execution or scene-linear/HDR pipeline is introduced. M7 is not declared
release-accepted from isolated tests. Next: M8.1 backend capability and surface
contracts, followed by GPU graph execution and bounded resource reuse.


### M8.1 — backend, surface and resource contracts (v31)

- [x] Discover built-in Pillow/NumPy/ModernGL roles without importing ModernGL or opening a context.
- [x] Distinguish installed packages, attached/closed devices and unperformed shader qualification.
- [x] Describe the current host straight-RGBA8 ABI and R8 alpha lineage; reject unsupported formats.
- [x] Resolve controls with the same implementation as rendering, then plan actual backend choices.
- [x] Expose fallback causes, transfer payloads, fork lifetimes and shared alpha ownership.
- [x] Correct combined morphology/blur GPU texture accounting in the actual wrapper.
- [x] Add opt-in logical-payload budgets, report CLI and wrapper-allocation regression tests.
- [ ] Run the added real Project/Compositor/native cases, full CPU/font/FFmpeg suite, Ruff and exact-head CI.
- [ ] GPU-resident formats/transport, new kernels, texture pooling and hardware performance (M8.2–M8.5).

Details: [effect-graph-m8-1-backend-contracts.md](effect-graph-m8-1-backend-contracts.md).
The planner reports existing host operations under legacy GPU mode honestly; it
is not a new executor, a whole-process memory bound or proof of shader parity.


### M8.2 — explicit byte transport, alpha and colour format handling (v32)

M8.1's existing graph-port contract remains host **straight RGBA8** and
display-referred. M8.2 adds independent validated byte-payload descriptions for
RGBA8 straight/premultiplied, R8 coverage and explicitly declared linear-sRGB
float32 staging. Row layout, padding, association, colour-space assumptions and
low-alpha precision loss are explicit; no inference, new graph port or shader
colour conversion occurs.

- [x] Frozen payload/stride/format contracts and host conversion routines.
- [x] Actual ModernGL RGBA8 upload/readback validated through that contract;
      per-graph-sample physical payload counters.
- [x] Registry/plan report physical transfer format and colour/alpha policy.
- [x] CPU format/row/alpha tests and a required real EGL transfer parity gate.
- [ ] Merge-time native Project/Compositor tests, Ruff and full repository suite.
- [ ] R8 device alpha, float device surfaces, GPU-resident scheduling and
      texture reuse; separate implementation and parity gates in M8.3–M8.5.

See [effect-graph-m8-2-surface-transport.md](effect-graph-m8-2-surface-transport.md).

### M8.3 — transition, chromatic and blur/bloom GPU bridge kernels (v33)

The current executable graph remains host RGBA8 between nodes. M8.3 adds three
legacy transition styles (`dissolve`, `wipe`, `radial`), RGB-channel displacement
and a new alpha-safe `filter` family (`blur`, `bloom`) as bounded, explicitly
accounted ModernGL per-node kernels. It does not claim to implement matte,
spectral or geometric transition shaders, scene-linear bloom or persistent
GPU-resident processing.

- [x] CPU-reference blur and bloom with threshold, strength, radius, border and mix.
- [x] Native filter controls, typed descriptors and transition-chain preprocessing.
- [x] GPU shaders for common transition, RGB offset, blur and bloom; exact identity shortcuts.
- [x] Shared `GPURequirements` for texture counts, passes and transfer budgets.
- [x] Regression tests for graph dispatch, fork isolation, alpha edges and native project controls.
- [x] New real-EGL parity tests and mandatory no-skip checks in dedicated CI.
- [ ] Merge-time real EGL shader parity, native motion, full Ruff/FFmpeg CI and HD measurements.
- [ ] GPU-resident fork scheduling, persistent surfaces, pooled textures and cross-vendor runs (M8.4–M8.5).

See [M8.3 implementation specification](effect-graph-m8-3-gpu-kernels.md).

### M8.4 — first GPU-resident closed DAG island (v34)

- [x] Resident source/copy/opacity/common-transition/over-composite graph execution, immutable shared fork textures, one final readback.
- [x] Conservative budget preflight before allocations; per-frame target recycling and guaranteed cleanup.
- [x] Resolved DanceRudiment controls, zero-shader endpoint aliasing, transfer and peak-live telemetry.
- [x] Required EGL parity tests for forked output and budget failure; legacy graph fallback.
- [ ] Expand resident kernels to mattes, keys, spectral, spatial and filter nodes; mixed-graph scheduling and persistent texture pool.
- [ ] Measured VRAM and cross-vendor 4K/8K performance, full CI acceptance.

See [M8.4 GPU residency](effect-graph-m8-4-residency.md).

### M8.5 — resident filters, exact allocation planning, parity and profiling (v35)

- [x] Existing M8.3 RGB-channel displacement, Gaussian blur and bloom kernels execute inside closed GPU-resident DAGs with one source upload and one final readback.
- [x] A device-independent dry scheduler preflights the **allocated RGBA8 texture high-water mark** including multi-pass intermediates, aliased forks, ordered composites and opacity.
- [x] Strict GPU budget failures reject before upload; non-strict mode returns the whole CPU reference graph without partial per-node GPU fallback.
- [x] Hardware-independent lifetime/cleanup tests and required real-EGL parity/transfer test cases added.
- [x] HD CPU/GPU parity benchmark in CI, with opt-in 4K/8K renderer/profile JSON artifacts.
- [ ] Verify hardware CI gates and collect real measurements; add resident matte/key, spatial and mixed-graph scheduling; cross-vendor validation remains unclaimed.

See [M8.5 resident kernels and profiling](effect-graph-m8-5-resident-kernels-and-profiling.md).

### M8.6 — closed GPU-resident spectral bands and baseline CI repairs (v36)

- [x] Reuse the M4.2 GLSL selection/displacement kernels for 1–8 RGB, HSV and OKLab colour bands, independent offsets, recolour/opacity, replace/overlay and alpha policies inside closed resident DAGs.
- [x] Preserve source texture immutability across forks and original-colour selection across every band; recycle the two alternating intermediate targets, with one final readback.
- [x] Dry-run spectral pass planning and caller-budget checks before upload; zero-mix identity aliases its source.
- [x] Native band-ID control resolution, shader uniform packing, failure cleanup, parity/transfer tests and headless EGL benchmarks.
- [x] Resolve seven Ruff findings and update two stale GPU dispatch/transfer assertions observed on the v35 merged-head CI runs (`41342641164`, `41342641134`).
- [ ] Confirm full CI including real EGL shaders on the merged v36 commit; collect hardware benchmark evidence.
- [x] M8.7 GPU-resident matte/key with inherited original-alpha lineage and bounded mask processing (released in 0.4.20).

See [M8.6 spectral residency](effect-graph-m8-6-spectral-residency.md).

### M8.7 — GPU-resident matte and chroma-key alpha lineage (v37)

- [x] GPU-resident 1–8-input alpha/luma mattes; seven mask-combination modes, invert/opacity, fractional expand/erode and separable feather.
- [x] Resident RGB/OKLab multi-colour chroma key with tolerance, softness, edge expand/feather and nearest-key despill.
- [x] Original-alpha immutable RGBA texture lineage through unary effects; post-opacity reset on source, composite and transition nodes; guaranteed branch-safety under pooling.
- [x] Reuse M3.3 GLSL kernels with resident `.a` original-alpha sampling while preserving existing per-node `.r` L-image semantics.
- [x] Resident graph dry-run budgets, resource cleanup, CPU-only scheduling tests, real-EGL no-skip parity cases and HD/extended benchmarks.
- [ ] Merge-time full CI plus measured EGL parity and benchmark artifacts on the exact head; cross-vendor hardware acceptance.
- [x] M8.8 core: mixed CPU/GPU island partitioning, boundary transfer telemetry, conservative lineage/multi-exit rejection and bounded GPU edge decontamination.

See [M8.7 matte/chroma residency](effect-graph-m8-7-matte-key-residency.md).
See [M8.8 mixed GPU islands](effect-graph-m8-8-gpu-islands.md).

### M8.9 GPU spatial warps and profiling

- [x] Wave, turbulence, swirl, nonnegative radial, mirror, kaleidoscope and polar unwrap.
- [x] Warped original alpha across resident forks and per-node GPU/CPU boundaries.
- [x] Focused NVIDIA parity and HD timing, with no-skip Mesa/EGL parity in the release gate.
- [x] GPU RGBA map displacement and repeat-border polar wrap, with CPU parity and reported fallback limits.
- [x] GPU rings, droplets and storm layer warps, with deterministic phase and seeded centres, CPU parity and reported fallback limits.
- [x] Full authored wave, turbulence, map-displacement and radial ranges,
  all polar-wrap borders, and tight polar wraps and extreme ripple settings
  on drivers with the precision shader extension. Verify CPU fallback when
  the driver lacks the extension.
- [x] Bounded cross-frame reuse of resident targets, with byte-identical
  pooled and unpooled output at HD and 4K on NVIDIA and required HD Mesa/EGL CI.
- [x] Optional device-level VRAM hints where supported and separate texture-pool
  hints for drivers advertising ATI_meminfo.
- [x] Portable renderer qualification with driver identity, per-case pixel
  and resource checks, and separate GPU and CPU fallback results.
- [ ] Profile on further physical GPU vendors. Mesa/EGL software rendering
  and a simulated ATI query do not qualify as physical AMD or Intel tests.

See [the M8.9 GPU spatial warp contract and real comparison](effect-graph-m8-9-gpu-spatial.md).
See [target reuse, driver memory scope and the benchmark](effect-graph-m8-9-gpu-resources.md).

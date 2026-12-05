# Effect and transition controls

FrameRudiments 0.4.55 audits the actual rendering registries and closes the
missing native parameter routes. All drivers use the existing DanceRudiments
sampler. A StemLab Fourier band or peak is a saved, source-pinned motion axis;
named movement uses that same native source/beat contract. This adds no DSP,
second clock or replacement renderer.

![Actual ice, shatter, rangoli and wave-warp parameters driven by retained FFT, peak and native motion](media/catalogue-controls.png)

*Actual synthetic composition, 960 × 540, authored and encoded at 60 fps.
The ice, shatter and warp controls are independent; rangoli also demonstrates
rounded petal count and colour choices. Labels identify each native consumer.*

[Play the actual four-second catalogue demonstration](media/catalogue-controls.mp4)
and [the separate bounded temporal-effects demonstration](media/temporal-controls.mp4).
Both retain the exact same synthetic 48 kHz source and saved StemLab analyses;
neither runs a new model or analysis. Downloads use ordinary user-controlled
playback. These are technical demonstrations, not a benchmark of every backend
or evidence of physical weather, combustion or attended audio review.

[Play the independent five-control tear demonstration](media/tear-controls.mp4).

![Actual two-half tear movement driven by FFT, peak and native controls](media/tear-controls.png)

*The same retained inputs now control tear duration, gravity, separation, spin
and opening fraction. The native seam and its seeded identity stay fixed.*

## Discover the full inventory

```powershell
framerudiments effect-controls --output controls.json
framerudiments effect-controls --section graph --output graph-controls.json
framerudiments effect-controls --section renderers --output renderer-controls.json
```

The JSON identifies its schema/version and separates catalogue membership from
execution evidence. `effect_controls_catalogue()` is the equivalent Python API.
No optional engine, GPU context, shader, recording or media file executes during
discovery. Existing graph authoring APIs still supply the exact selected
project's node/component paths, defaults, applicability and joint constraints.

| Owner | Audit coverage and native control route |
| --- | --- |
| Registered visualisers | All 223 names, including the 60 named spectrum/spectrogram/motion effects, circular, sprite, spatial and rangoli families. `layer.modulations` targets numeric `style.*` and shared `visual.*`; validated choices now cover appearance fields on ordinary renderers too. |
| Graph | All 15 node kinds. Typed descriptors cover colour/vector components, masks/keying, displacement, compositing, 18 procedural fields, 14 styles, 10 warps, six raster effects and two filters. Existing numeric/choice bindings remain authoritative. |
| Transitions | All 12 two-source styles, layer shatter/tear and expanded transition chains. Progress, opacity, applicable geometry/matte/spectral paths, authored timing and GL host time already have native routes. Shatter adds duration, gravity, scatter and spin; tear adds duration, gravity, separation, spin and opening fraction. Both support their authored timing paths. |
| Materials | Water, rain, fog, snow, all six fire methods and ice. Method-specific admission rejects unused parameters. Ice now supports scale, turbulence, glow, progress, intensity and output opacity. |
| Visual stages | All `VISUAL_RANGES`, including grading, geometry, gradients, glow/blur, pixel effects, grain/glitch, antialiasing and spatial motion blur. Palette/gradient choices and stage padding/coordinate choices retain the existing EffectStage route. |
| Temporal | Shutter controls already existed. Echoes, directional blur and slit scan now expose all 17 appearance/tap parameters, including 14 additions beyond the existing strengths. |
| Particles | Existing bounded emitter parameters and all 13 word-indicator modulation targets; birth windows, cue/word timing and active-particle limits stay native. |
| Full-frame engines | Both Butterchurn and projectM. New `effects[].modulations` controls input injection and output palette grading; composite and input/feedback/output-stage controls already existed. Every installed preset shares this host interface; its internal code is outside that interface. |
| Composition adapters | The export explicitly identifies transition-chain expansion, graph equivalents for layer masks/transforms and rasterised text styles, caller-sampled burn/freeze utilities, and separate pinned filter/model adapters. It does not invent bindings inside an opaque plugin or change font layout. |

Renderer field discovery reads each native constructor, its inherited validators
and delegated helpers. Repeated fields are shared schema entries, not distinct
effects. Bounds involving another parameter/canvas may be `null`; the actual
constructor validates them jointly. A shared renderer can accept fields dormant
in one variant. Graph discovery additionally exposes active/applicable flags.
Custom renderer registries retain their own contracts and can return no inferred
metadata. No catalogue listing establishes that every upstream preset has run.

## Reuse independent drivers

Use the existing recording reference, exact SHA-256 and actual dimension name:

```json
{
  "target": "style.scale",
  "motion": {"kind": "recording", "file": {"path": "fft/recordings/fft.json", "sha256": "<exact SHA-256>"}},
  "axis": "band_000",
  "range": [0.5, 3],
  "curve": "linear",
  "smoothing_frames": 3
}
```

That row belongs to an ice layer's `modulations`. Add a separate peak driver
targeting `style.drive`, and a named `circle` motion targeting `style.glow`.
The same motion objects work with graph bindings (`node` + `property`) and the
temporal/full-frame targets below. A recording's dimension labels, finite
bounds, source seconds and continuous native beat stay unchanged. For bipolar
StemLab intensity axes, `-1` is silence and `+1` the normalisation reference;
`linear` preserves that mapping. `absolute` would turn negative silence up.

| Consumer | Parameters and admitted values |
| --- | --- |
| Ice `style.*` | `scale` .25–8, `turbulence` 0–2, `glow` 0–2; `drive`, `progress`, `opacity` 0–1. Changes use a detached view of the existing material. |
| Shatter graph properties | `shard_duration` .05–4 seconds, `shard_gravity` 0–40 canvas-heights/second², `shard_scatter` 0–4 canvas-extents/second, `shard_spin` 0–1440 degrees/second; existing progress/opacity. These change analytic transforms while keeping the partition stable. |
| Tear graph properties | `tear_duration` .05–4 seconds, `tear_gravity` 0–40 canvas-heights/second², `tear_separation` 0–4 canvas-extents/second, `tear_spin` 0–1440 degrees/second and `tear_open_fraction` .05–.5. The seam axis, geometry and seed stay fixed; shatter-only fields are rejected before loading motion. |
| Renderer choices | For example `style.fill` with `choices: ["#19ced2aa", "#ffb94faa"]`, `style.layout` with its native valid alternatives, or existing visual palette choices. Each appearance alternative is checked by the actual constructor before motion is loaded. Integer numeric fields round before construction; reports retain driver combination values and the final `consumed_value`. |
| Full-frame engine | `effect.input_mix` .001–1; with an authored grade, `effect.output_palette_grade.amount` 0–1 and `effect.output_palette_grade.stops.<index>.r/g/b` 0–255. Stop topology stays fixed. Grading preserves source alpha. |

Renderer choices take `choices`, without `range`, `combine` or `weight`.
Typed temporal choices require `set` and weight 1; those are the defaults.
Numeric controls retain existing set/add/multiply/min/max, transfer curves,
inversion, encoded-frame lag and causal FIR. Extended numeric intervals map
around the same native sampler; actual parameter bounds still apply. In
particular, graph time/beat paths and valid large style values are no longer
silently restricted to the sampler's old ±10000 interval. Layer-style bindings
retain their existing ±65536 adapter contract.

## Resolve temporal controls before reading pixels

Temporal targets are under `post_effects.temporal_fx.modulations`:

| Stage prefix `temporal_fx.` | Parameters |
| --- | --- |
| `motion_echoes.` | `count`, `delay_frames`, `decay`, `strength`, `shift_x`, `shift_y` |
| `directional_blur.` | `samples`, `history_frames`, `angle_degrees`, `distance_px`, `falloff`, `strength` |
| `slit_scan.` | `strips`, `history_frames`, `strength`, and `axis`/`reverse` choices |

The plan samples controls once at the target encoded frame, rounds integer
parameters, validates joint constraints, then admits its exact historical taps.
Composition uses that immutable parameter snapshot. It never resamples controls
at a historical pixel's time. Limits remain 32 history frames, 48 unique native
frames and 256 MiB of retained RGB payload. Echo `count × delay_frames` must not
exceed 32; choose compatible ranges. Controlled history contributes its full
ceiling before time-remap displacement in cache invalidation bounds. Repeat
cuts, rational remap interpolation, feedback rollback and source clocks retain
their existing owners. Legacy strength controls still clamp to 0–1.

![Actual native temporal composition of the same four-panel inputs](media/temporal-controls.png)

*Actual echo translation/decay and directional blur distance/angle, driven by
independent retained FFT, peak and native motion. Historical taps use observed
native RGB frames, with the target frame's admitted parameters.*

## Settings that remain fixed

Asset/shader/model bytes and hashes, input identities/arity, motion dimensions,
band/gradient topology, engine/preset identity, GPU/backend allocation, material
grids/resolution/seeds, simulation clocks and feedback recurrence configuration
stay fixed. Shatter grid/seed and tear seam/seed define their partitions; movement controls leave them
stable. Material speed is not an intensity control. Time-remap windows/rational
rates define source addressing; native temporal appearance controls do not
rewrite them. Timing steps still require 0 or an integer 2–64, so arbitrary
continuous bindings are not advertised for that discontinuous domain.

Layer masks and transforms can use their existing keyframes or an isolated
graph matte/spatial/opacity node. Rasterised text can use graph styles; this
does not change native font layout or promise parity with a text-specific
material. The exported composition section names these routes explicitly.

## Verification and reproduction

`tests/test_catalogue_controls.py` checks complete registry coverage, native
recording/FFT-dimension/peak/named-motion consumption, pixel changes, integer
admission, source immutability, shuffled seeks, temporal snapshots, joint budgets
and cache reach. Existing graph/style/authoring/material regressions remain in
place. Required GPU integration runs the actual Butterchurn/projectM bridges,
including input-mix changes while intermediate frames are not captured.

`scripts/render_catalogue_controls_demo.py` takes an existing verified water-demo
analysis directory, an explicitly supplied font and FFmpeg. It checks original
audio/report/recording hashes, makes a measured ownership preflight, renders
through the native Project/Compositor/render path, and requires 240 distinct
decoded frames in each four-second 60 fps video. The script saves the project,
native evidence, estimate, source reuse receipt and decode hashes beside the
outputs. Small bounded renders stay with the active caller. Source references
are local arguments, not distributed private paths or new model requests.
Add `--tear-only` to produce the independent tear-control example.

Generated illustration omitted: actual native screenshots and playable videos
show the implemented behaviour directly. No illustrative image is presented
as execution evidence.

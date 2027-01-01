# Raised-cosine two-beat fast zoom replay

Canonical starting point for every newly authored AI fast zoom: resolve
`raised-cosine-2beat-v1` with the paired
[RasterMoves native generation recipe](https://github.com/kieransimkin/RasterMoves/blob/main/docs/fast-native-full-field-recipe.md).
Discover the complete pair through
[WorkflowMoves fast AI zoom guidance](https://github.com/kieransimkin/WorkflowMoves/blob/main/workflows/framerudiments-fast-ai-zoom.md)
before setting up a new shot. Clone the resolved defaults, supply actual
project inputs, and record intentional deviations and their reason in the
project manifest with fresh bounded review. Do not silently migrate existing
authored, frozen or explicit legacy projects. New un-authored fast zooms with a
justified musical clock default to **2 beats push, zero hold, 2 beats pull**.
Use the existing clock's cumulative rounding, including variable tempo; no
extra endpoint frame is added to elapsed clock time (both endpoints sampled).
Unknown tempo retains the existing clock-time fallback. Explicit authored
clock durations and camera poses are preserved; may request named profile
explicitly to use its analytic easing with separately authored durations.
Select `legacy-fast-v1` to retain the prior four-beat/half-beat/four-beat
timing when tempo is known. No spiral or independent opacity transition.

For push length L frames, ramp r=min(L/2,max(1,round(7*fps/60))).
Integrate raised-cosine velocity for the first/last ramp and constant velocity
between: area A(t)=t/2-r*sin(pi*t/r)/(2*pi) first ramp; t-r/2 in
the middle; L-r-A(L-t) at the end. The independent analytic depth mass is
base*logdepth + 4*fps/60 times each actual panned octave's quintic smoother
progress. Base chosen so total mass equals L. Invert monotonically with
55 bisection steps. Pull evaluates the same push coordinate in exact reverse
at its own cumulative rounded frame duration. No integer sample interpolation.
Unsupported pan budget or physical coverage holds.

Use the existing unlocked detail-following proposal from real accepted field,
review motif, retain exact authored crop/lock, and generate each next actual
full child from registered accepted nominal crop. Never regenerate an
incompatible suffix from old pixels or reinterpret a held native result.
The existing squared-quintic spatial pan and field-specific registered taper
remain unchanged. Actual positive contributor world coverage must pass at
all fractional exposure samples. Fixed 216-degree shutter / three weighted
subintervals, prior gradual sharp apex return, and one explicit sharp sample
at wide start, apex, and wide end. Render real 2x internal, then downsample
once. Older inherited integrated contributions retain their real densities.

RasterMoves native model, independent structure/detail prompt and strength
ramp, native grid, learned-detail method and source lineage remain explicit
caller settings. Do not force the proof project's artistic motif, model
parameters, or absolute temporal limits onto unrelated content. A human
creative approval for the exact reference is not generic automated temporal
qualification. Keep the original diagnostic failure evidence. Freeze exact
geometry/recipes/clock, actual source and native receipts, creative review,
and source/encoder/output SHA-256 for replay. See the companion
`examples/fast-zoom-replay/raised-cosine-2beat-v1.json` for the observed
reference metadata (no source assets are distributed).

Source tests verify known BPM/FPS endpoints, no hold, fractional analytic
velocity and continuity, preserved old authored path, explicit budget failure
and full positive geometry. Reference 142 BPM/60 fps has frames0/51/51/101,
102 samples including endpoints; production size is not the preview size.

For actual large native fields use the bounded integrated display compiler
`framerudiments.bounded_integrated.prepare_bounded_integrated_display` with
explicit source SHA vector, real guard, disk and working-array budgets. It
uses stripe-wise parent matching with global Lanczos support, reduced
global INTER_AREA/inter-cubic filtering, field-local taper, and exact
backward Gaussian/cubic residual. It writes immutable uint8 raw fields
and receipts. Avoid the monolithic full-float display path for UHD.
The named approved exposure is **linear weighted RGB**, matching the
actual approved encoder; legacy explicit profiles keep their historical
squared-RGB integration. The recipe ID is recorded in the coverage proof
so these paths cannot be silently interchanged. Use the bounded provider's
actual `render_output` with genuine 2x internal frame then one Lanczos
downsample. Actual full-source registration, native/visual/temporal review
and encoded output still need separate proof, never inferred from a cache.

For native source field assembly, use `framerudiments.native_field_assembly.assemble_native_zoom_stage(plan, stage, workspace, progress, output_directory, guard=...)`. The actual compatible RasterMoves striped profile is required; the live physical guard is called for every completed spatial stripe admission, and the native candidate receipt is verified without promoting it to acceptance. The caller retains exclusive media ownership, actual geometry, visual/temporal review and per-stage resource checks. Do not use the legacy whole float32 accumulation path as an automatic fallback.

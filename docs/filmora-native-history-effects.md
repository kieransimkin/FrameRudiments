# Explicit observed-frame temporal comparisons

MotionBlur, Beam Accum, BackGround Accumulation, BackGround BurningBase and
BackGround Queue Accum have native references bound to their exact installed
descriptor digests. Each comparison requires a bounded explicitly supplied
count of actual prior RGBA plates. The source contract is current frame
`a`, then `history-1` through `history-N` from newest to oldest. No synthetic
previous frames, implicit recursive rendering or vendor interval inference
are used. The existing compositor timeline/feedback system can supply
previous native observations; the comparison itself does not schedule them.

The reusable `history_shutter` optic implements linear-light shutter over
two to nine observed plates via the existing fixed-point shutter integrator.
RGBA is integrated in premultiplied linear light, with independent
coverage weights and no hidden-colour bleed. RGB legacy results are
unchanged. Only row stripes are materialized, and mix/strength zero returns
the current frame exactly. Falloff and strength are ordinary graph controls.
The recipe is available as a two-plate native optical demonstration.

The four accumulation effects reuse the existing placement transform,
opacity and composite DAG stages. Each older plate receives a decay by
actual age/order; the reference uses the descriptor's observed accumulation
ratio, shift components interpreted as native pixels, and optional tint/glow
for the burning and queue variants. The current keyed plate is composited
over older layers. The explicit previous plates belong to the caller and
can be bound to beat-clock histories; no duration is fabricated. Vendor
recurrence, exact blending, interval units, random color/shadow and
proprietary rendering parity remain unverified.

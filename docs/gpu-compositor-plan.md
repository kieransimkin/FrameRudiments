# M16 — GPU-resident scene compositor

Status: **planned, 13 December 2026**. Owner: FrameRudiments. This extends the
[consolidated development roadmap](unified-effects-transitions-rendering-roadmap.md)
and the existing GPU graph/resource contracts. It does not change installed
runtimes, project defaults, active render processes or frozen production jobs.

The goal is to keep ordinary scene construction on the GPU, including projects
without an effect graph. Current GPU graph kernels and standalone WebGPU/Vulkan
transition batches cover narrower work. Moving only the final encoder to hardware
does not remove a CPU composition bottleneck.

```mermaid
flowchart LR
  Assets[Pinned artwork and glyph masks] --> Upload[Bounded texture cache]
  Clock[Native source clock and sample schedule] --> Scene[GPU transforms and layers]
  Upload --> Scene
  Scene --> Blend[Masks and alpha blending]
  Blend --> Samples[GPU spatial and temporal integration]
  Samples --> Graph[Existing qualified graph and feedback boundary]
  Graph --> Readback[Bounded final readback]
  Readback --> Encode[Existing encoder and final verification]
```

*Proposed data flow, not an implemented or measured GPU pipeline. Actual
screenshots, parity images and 60 fps demonstration clips are acceptance
deliverables below; generating a mock demonstration now would not prove them.*

## Compatibility and ownership

- Start with the existing optional ModernGL backend and owned-context/resource
  abstractions. Reuse shared typed texture handles and native DanceRudiments
  controls. Decide on another backend only after a measured missing capability;
  no new mandatory dependency, parallel motion engine or audio analysis engine.
- Introduce an explicit, versioned compositor selection for new jobs. CPU stays
  the reference/default until the documented adoption gate passes. Strict GPU
  mode reports unsupported operations before production; any explicitly chosen
  hybrid route records each CPU/GPU boundary and its transfer cost. No silent
  fallback or reduced-quality substitution.
- Preserve source sample/frame mapping, fractional transforms, alpha semantics,
  rich-text layout/effects, layer order, native material appearance and declared
  temporal/feedback dependencies. Keep the authored spatial/temporal quality,
  resolution and >=60 fps output clock. Playback cadence and offline render
  throughput are separate measurements.
- Preserve frozen renders. No live runtime patch, restart, duplicate render,
  backend migration, new spending or model download is part of this plan.

## Staged implementation and exit gates

| Stage | Deliverable | Required evidence before advancing |
| --- | --- | --- |
| M16.1: baseline and admission | Profile optimized CPU reference scenes; enumerate required operators and installed GPU/driver capabilities; define explicit backend selection and unsupported-feature diagnostics. | Reproducible cold/warm HD/UHD fixtures with exact source/quality pins, timings per phase, transfer/allocation counts, peak RAM/VRAM and raw frame hashes. Distinguish instrumentation overhead and competing workload. |
| M16.2: resident surfaces | Cache immutable artwork and glyph/mask textures; bounded render-target pooling, explicit ownership/fences and lifecycle cleanup. | Texture upload/cache-hit counters; zero unnecessary per-layer readbacks; deterministic eviction; context-loss, cancellation and repeated-job leak tests. Report driver budget estimates separately from measured allocations. |
| M16.3: core compositor | Fractional sprite/camera transforms, clipping, opacity, normal/add/screen/multiply blending, alpha/luminance mattes and channel grading. | CPU/GPU reference comparisons for opaque, partial-alpha and hidden-RGB pixels, offscreen bounds, subpixel motion and exact identity/transition endpoints. Document a per-operator tolerance before admission; byte-exact operations remain exact. No broad visual-similarity score may hide an alpha/clock error. |
| M16.4: text and dynamic layers | Reuse CPU-rasterized, checksum-pinned rich-text masks/surfaces on GPU; compose native particles and materials through supported adapters. | Longest-line/phone-size text and bevel/shadow parity, phrase/cue invalidation, transparent edges, particle placement and pinned fire/weather fixtures. Keep existing font outlines and motion definitions. An unsupported material is explicitly held or admitted only through a measured declared hybrid route. |
| M16.5: native sample integration | Keep spatial and temporal sample surfaces resident; integrate the existing linear-light LUT/fixed-weight calculation on the exact schedule. | All sample positions and integer rounding reproduced; overflow/precision bounds verified for selected hardware, including devices without 64-bit shader integers. No duplicate-frame interpolation, lower sample count or lost effect tail. Preserve sequential feedback and random-access reconstruction contracts. |
| M16.6: end-to-end output | Share the qualified GPU context/surfaces with existing graph stages where supported; pipeline final readback to the existing encoder. Consider optional hardware encoding separately. | Measure total composition, upload/download, synchronization, encoding and QA time. Qualify asynchronous readback without reordered/lost frames. A faster codec must independently satisfy the selected delivery quality; codec substitution is never the compositor acceptance test. |
| M16.7: qualification and adoption | Exercise the real supported CPU/GPU paths and release the opt-in compositor. | Exact-revision existing CI plus new no-skip operator/resource/encoded integration gates; physical NVIDIA qualification, explicit AMD/Intel status and separate software-EGL results. Pixel diffs, full decode, all-frame CFR, complete audio association, seam continuity and cleanup receipts. Review raw and encoded results before proposing a new-job default. |

Every stage is a separate reviewable change. Keep a machine-readable capability
matrix recording planned, implemented, qualified and released states. Missing
hardware stays unqualified; a software adapter passing CI is not a physical GPU
performance result.

## Performance acceptance

M16.1 sets the exact, pinned workload before timings are compared. Use warmed
and cold runs, distributions and full end-to-end wall time, rather than a shader
dispatch alone. The provisional target is at least **5x faster composition than
the optimized CPU reference** on the selected GPU-heavy UHD fixture at identical
quality. This is an engineering target, not a current result or a promise for
every project. Retain slower/unsupported cases in the report. Do not qualify a
speedup obtained by dropping effects, changing fonts, reducing samples or moving
from native UHD to a lower-resolution finished composition.

Record peak working memory and define headroom for the actual device before
production admission. An 8 GiB card must be tested as an 8 GiB card; do not infer
that another job's free-memory snapshot is a reservation. Preserve render storage
reservations and ordinary low-space waits independently.

## Demonstration and continuation

Publish public-safe synthetic before/after fixtures with raw-frame hashes,
readable difference images, timings and a native >=60 fps split-view clip. Include
source/driver/runtime identity and the CPU fallback/capability report. Private
song media, masters and operational identifiers stay outside source and packages.

Next action: implement **M16.1 profiling/admission and the representative fixture
matrix**, then M16.2 residency. The channel-grade LUT improvement is a separate
CPU optimization and does not count as implementing M16. No GPU compositor code
or completed-hardware claim is supplied by this document.

## Potential problems

- Graph acceleration leaves composition slow: profile the pre-graph layer/text
  path and include it in M16 benchmarks. A graph backend switch is insufficient.
- Texture transfer erases a kernel speedup: measure per-layer uploads/readbacks
  and keep immutable assets and sample surfaces resident with explicit budgets.
- GPU interpolation or alpha changes the picture: retain exact CPU references,
  per-operator numeric limits, hidden-RGB and premultiplication cases. Reject
  unsupported behaviour rather than masking it with a global similarity score.
- Temporal accumulation overflows or drifts: qualify integer precision and the
  native sample schedule before production; preserve the existing source clock.

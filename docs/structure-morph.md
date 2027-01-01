# Structure-aware morph and optical-flow frame interpolation

The `structure_morph` transition is distinct from a crossfade and the basic coverage morph. It estimates dense bidirectional motion using OpenCV DIS coarse-to-fine patch matching. A forward/backward round-trip checks correspondence, inconsistent regions receive bounded fallback blend weights; valid neighbours propagate through displacement-adaptive normalized convolution to prevent hard-edge fragments, and the full-resolution original inputs are inverse sampled in premultiplied alpha using 48-row strips. Flow estimation is capped at a 512-pixel analysis extent. For a transparent edge with no corresponding surface, the explicit coverage morph handles the shape instead of inventing vectors. True interior movement can vary independently across the scene.

```json
{"id":"morph","type":"transition","inputs":["before","after"],
 "transition_style":"structure_morph","progress":0.5}
```

Use the standard graph's authored progress/timing controls, preferably beat timing when BPM is known. Both endpoints remain exact. The advanced morph is a CPU implementation; no generative model, downloaded weights or hidden GPU dependency is used.

## Native video clip defaults

When frame interpolation is absent or `"auto"`, a sped-up or slowed-down native clip, a VFR source or a source/output frame-rate mismatch chooses `"optical-flow"`. A matched-rate 1× clip chooses `"floor"`. Explicit `"linear-blend"` and `"floor"` remain valid overrides. A selected `"optical-flow"` also works at matched rates where fractional source samples are needed. The existing rational PTS/source trim contract is unchanged. Adjacent frames are the only inputs and the current pair's prepared fields are reused; no extrapolation or frame-directory generation occurs. A detected cut uses an explicit nearest-source-frame choice instead of synthesising an unrelated intermediate. A missing runtime fails explicitly rather than silently substituting another algorithm. The previously optional model-free OpenCV runtime is a standard install dependency. Current media with explicitly declared exporter comparison modes keeps those modes.

## CI gallery

The release gallery generates a silent 800×272, 60 fps video from original synthetic landmarks moving independently. The captioned panels compare a linear crossfade to structure morph on the same inputs and normalized four-beat (120 BPM) interval. It verifies decoded frame count, measures actual midpoint landmarks and correspondence confidence, and checks connected components of both landmarks at seven intermediate positions in `evidence.json`. PR smoke tests also measure endpoint equality, independent movement, alpha, scene-cut handling, and native clip speed/rate selection. The demo page is `structure-morph/` under the published gallery root.

This is deterministic native interpolation for matching local visual structures, not a claim that all unrelated images admit a meaningful correspondence or that it reproduces a specific editor's proprietary morphology.

## Different image structures

For an explicit morph between two opaque images that have less than 20% valid
round-trip local correspondence, the default now attempts coarse structure
matching. It measures contour orientation and contrast at two spatial scales,
matches saliency mass on a bounded 12-by-12 (aspect-adjusted) grid using
spatially regularised entropic transport, and derives both warp fields from the
same transport. Edge-anchored displacement and a bounded spatial derivative
keep the motion continuous and prevent foldovers. Original endpoint images
are preserved exactly; the warped full-resolution textures follow a
coarse, content-driven handoff clock. Prominent destination contours enter
earlier and source-only structure remains intact longer; a narrow, smooth
local temporal band replaces the full-frame simultaneous fade. The fixed
midpoint-registered clock is monotone and independent of render order.

The receipt distinguishes `coarse-structure-transport` from verified dense
local flow, preserves the genuine local-flow confidence, and records transport
grid, marginal error, mean correspondence distance, and midpoint blended fraction. A structureless image
cannot supply landmarks, so it does not receive an invented transport. The
unrelated-structures CI gallery demonstrates this automatically selected path.
This is **visual structure matching**, not recognition of semantic objects or
generation of new frames. Unmatched details still blend; wholly unrelated
subjects may need explicit semantic annotations or generated intermediates.
Video retiming/frame-rate conversion never uses this artistic fallback.

## Prepared scene-to-scene morph

For a true transformation between different subjects, use an image generator
to prepare solid intermediate scene structures from both endpoint references.
The new `scene_morph_graph(source_ids, start_beat=0, duration_beats=4)` helper
authors a native transition chain of 3–8 equally sized prepared images
(including the unchanged endpoints). Optional strictly increasing normalized
positions place intermediate structures precisely. The chain uses
`scene_morph_step`, which registers each adjacent pair and deliberately
does not use the content-aware center handoff. It never generates intermediate
art at render time. `SceneMorph(images, positions)` provides the same
deterministic CPU interpolation for bounded previews with only one adjacent
pair prepared at a time. At a declared keyframe, the original pixels are
returned exactly. Low local correspondence is separately reported, so add
another generated bridge in the weak segment instead of asserting success.

For the distinct earlier effect, `structure_handoff` explicitly exposes
the content-driven local dissolve, even for images with reliable local
flow. Existing `structure_morph` automatically chooses when to use it.
Video interpolation continues to use genuine local frame correspondence.



## Edge-fitted mesh morph (default for structural scene transformation)

`edge_mesh_morph` uses exactly two endpoint images, no generated
intermediates. One shared grid has the same topology at every time. It
adapts to global/local contour density, matches coherent contour paths,
jointly snaps endpoint handles to measured edge candidates, and lets
handles search outward and share a contour where local structure is absent.
Only vertices implicated in a threatened triangle collapse are relaxed.
The minimum oriented area is checked over the entire continuous interval
using exact quadratic triangle-area extrema. The default 12-by-12
cell grid has 169 handles on a square image; aspect ratio adapts the grid.

Triangles move continuously and sample both registered original surfaces.
The default mixes their warped materials without spatial or staged reveals.
Optional `mesh_landmarks` nominates paired normalized source/target contour
points, snapped locally to real edges then fitted elastically; the report
retains actual residual and topology relaxation instead of claiming exact
alignment.

```json
{"id":"morph","type":"transition","inputs":["from","to"],
 "transition_style":"edge_mesh_morph","mesh_cells":12,
 "timing":{"start_beat":0,"duration_beats":4,"preset":"linear"}}
```

For distinct surfaces that should occlude one another, the separate
`edge_mesh_region_morph` style accepts the two original images and two
reviewed region mattes (grayscale/luminance). It registers coherent mask
boundaries with additional contour correspondences, interpolates the signed
distance to the moving contour, and selects material visibility based on
the local geometric surface support. Only a narrow spatial coverage edge is
feathered, rather than unrelated triangles switching on a timer. No automatic
mask or hidden centre reveal is invented.

```json
{"id":"morph","type":"transition","inputs":["from","to","from-matte","to-matte"],
 "transition_style":"edge_mesh_region_morph","mesh_cells":12,
 "timing":{"start_beat":0,"duration_beats":4,"preset":"linear"}}
```

This is a contour-based approximation, not a full 3D scene reconstruction.
Use `EdgeMeshMorph(a,b)` for repeated preview samples, or pass both
`source_mask` and `target_mask` with `occlusion=True` for the explicit
region treatment. `vertices(p)` gives actual interpolated control coordinates
for an overlay, and `report()` gives continuous minimum-area proof, edge-fit
distances, matched curves, movement, shared contour assignments and optional
landmark residuals. Geometry and material correspondence are distinct;
inspect the results visually. Preserve `structure_handoff` and prepared
`scene_morph_graph` as separately selectable creative effects.

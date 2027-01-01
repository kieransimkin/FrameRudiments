# Explicit audio-band geometry and pose/path comparisons

The final three installed audio visualiser descriptors (Audio Visualization
26, 29 and Audio Visualizer Color3) omit a verified geometry/count field.
Their exact GUID and descriptor digests are now recognised. The caller
chooses a named native layout and display element count explicitly instead
of guessing the Filmora shader's geometry. The existing native Biquad
audio DAG exposes real causal filter-band RMS measurements to the existing
graph-band renderer. Render geometry may interpolate these measured bands;
it is not a claim of FFT resolution. Observed intensity, opacity, frequency
limits, levels and base colour are retained, and native stroke pixels may
be explicitly authored. Vendor 3D projection, dark mode, compression,
palette roles and exact parity remain unverified. There is no fabricated
audio signal or implicit analysis fallback.

Four more descriptors use the existing path-stroke DAG:

- HumanPosGraffiti: a supplied normalized pose/stroke path, explicit base
  stroke width and observed width multiplier and colour.
- HumanPosTrail: a supplied normalized history path of a selected joint,
  explicit colour and native width. The caller selects the actual joint,
  rather than guessing the vendor left/right enum or running a pose model.
- Beam Noise: a supplied path, explicit native bounded width and observed
  colour are passed through the existing tapered stroke, with a seeded
  procedural noise matte. The observed vendor radius is too large for
  the native reference, so an explicit width is required.
- Beam Texture: a supplied same-size texture source is masked by the
  existing tapered path geometry; no texture file is inferred or fetched.

These are native graph references, not vendor shader/pose/UV/temporal
parity. An author may supply tracked local geometry from an existing
PixelCue/RasterMoves workflow; this catalogue layer does not estimate it.

## Vector path texture stamps

Vector Path Effect and Vector Path Material Effect have separate installed
GUIDs but identical observed default controls and no selected image.
The new generic path_texture_stamps optical node uses an explicit RGBA
texture plate and normalized open/closed path. It crops existing visible
alpha once and reuses the native fractional transform sampler for
arc-length-spaced stamps. Size and spacing are explicitly in pixels;
native diffusion is a perpendicular pixel displacement, not an inferred
vendor unit. Seeded size/opacity/angle variation is stable across seeks,
and path progress reveals the same fixed stamps without relocating earlier
ones. The count is bounded to 4096, closed paths do not double the first
stamp, progression from zero produces a transparent layer, and graph
opacity/composition are independent of the source texture. Use a native
composite node to overlay the result on programme video.

The installed name and GUID are checked and the descriptor is pinned.
Missing asset paths are never guessed. Size, spacing and diffusion must
be explicitly authored; the vendor life-mode and blend enums, exact
randomness and diffusion distribution, and vendor output parity are
unverified. Nondefault unresolved modes are rejected.

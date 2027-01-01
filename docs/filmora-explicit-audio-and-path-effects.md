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

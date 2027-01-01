# Native matte, blend, and reveal comparisons

Eight remaining nested Filmora descriptors have explicit, independently
implemented native graph references. Their exact installed GUID and descriptor
digest are validated before constructing a graph.

- BackGround Erode uses the new reusable raster alpha erosion node, sharing
  the existing bounded matte morphology implementation. The observed odd
  kernel size determines radius. It replaces rather than multiplies alpha,
  transports original alpha independently and does not smear hidden colour.
  Zero radius/mix is a byte-exact identity. CPU-only; radius and mix are
  ordinary animatable controls, with an `alpha_erode` optical recipe.
- BlendBase composites two explicitly supplied plates. BlendLayer has explicit
  named FrameRudiments blend mode and uses both observed percentage opacity
  controls on its top plate. Unverified Filmora blend enum values are not
  inferred. BlendBoom reuses the native alpha-safe bloom kernel with observed
  intensity.
- Char Scale requires an isolated character plate with explicit author
  confirmation, not OCR or inferred glyph locations. Its native uniform
  transform is controllable, and the observed scale of one is neutral.
- Logo Ray Scan requires an explicit named/native scan angle: the vendor
  direction enum is unknown. It sweeps a transparent triangular gradient
  across the keyed logo using the original field and screen blend nodes.
- Logo Opening Noise and Burning Paper use a deterministic native noise
  field plus the existing matte transition node; Burning Paper adds native
  ember-outline treatment on intermediate frames. Exact endpoints remain
  untouched. These use normalized comparison progress; project authors
  may bind progress to their existing beat-clock driver.

These are native reference effects, not exact proprietary visual or timing
parity. No vendor shader source, automatic segmentation, or hidden asset
dependencies are imported. Rendered alpha and authored input requirements are
validated on synthetic fixtures and the installed descriptor metadata.

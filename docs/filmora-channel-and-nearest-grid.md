# Explicit native channel and nearest-grid utilities

The final two installed VideoMerge descriptor identities, channelControl and
imageResizeNearest, are recognized by exact GUID, file and digest. Their
numeric vendor enum defaults are preserved as evidence but are not mapped to
undocumented meanings. For a comparison supply explicit native controls:

- channelControl: `{"channel":"alpha","output":"grayscale"}`, selecting red,
  green, blue, alpha or luminance; output is an opaque grayscale inspection
  plate or a white alpha matte. RGB/luminance are weighted by source alpha
  so invisible RGB cannot become visible. The extracted plate establishes its
  own alpha lineage for later styles and mattes.
- imageResizeNearest: `{"grid_width":64,"grid_height":36}`, using integer
  centre-sampled nearest reconstruction onto a fixed graph canvas. The
  intermediate grid is virtual; direct integer index composition avoids a
  second allocation even for requested grids larger than the canvas.

Both are ordinary reusable raster_effect modes, with animatable dimensions,
named channel choices, standard mix and alpha lineage behavior. The nearest
grid transports original alpha using exactly the same sample coordinates.
Zero mix retains the source byte-for-byte; the existing CPU/GPU capability
contract remains unchanged. These references do not assert the vendor
internal rectangle, channel index, resize mode, output dimensions or exact
sampling convention. Native effect DAGs retain their existing fixed-canvas
contract.

# Native depth, segmentation and bilateral-filter comparisons

Seven installed Filmora nested descriptors are recognized and hash checked:
Bilateral Filter, Orientation Aligned Bilateral, CinematicFocus, Compare Depth,
Human Segmentation GL Effect, HumanSegmentationHairEffect and SegmentPostProcess.

The native effect graph now has bilateral and orientation-aligned bilateral
filter types. The bounded CPU reference weights neighbouring colour samples
by spatial distance, RGB distance and actual alpha; it preserves source alpha
exactly and ignores invisible RGB. The oriented version estimates the
premultiplied luminance gradient and narrows the angular kernel across edges.
Existing graph filter mix, controls, alpha lineage and border semantics remain.
Radius bounds cap support at four pixels. The GPU capability contract marks
these types CPU-only, and the direct GLSL bridge explicitly rejects them
rather than silently running the Gaussian/bloom kernel. Existing blur and
bloom behavior is unchanged. Editable optical recipes are included.

The descriptor comparisons preserve installed observed numeric settings but
do not claim the vendor's kernel or enum units. CinematicFocus requires an
explicit normalized focus plane and a same-canvas grayscale depth input
named source-depth, rather than silently estimating depth from image luma;
the observed aperture sets a reference falloff. Vendor disparity and focus
area semantics remain unverified. Compare Depth uses the existing difference
composite on two supplied depth plates. Human segmentation and segment
postprocess use existing luminance matte nodes, explicit source-matte input,
and observed feather/expand/inversion controls where supported. These
comparisons do not invoke or claim to reproduce vendor detection models;
unknown postprocess selectors are rejected. Exact Filmora shader output
and WFP bindings remain unverified.

# Native projective corner pin

Use a standard `spatial_warp` effect graph node with `warp_type: corner_pin`.
Four independently animatable normalized canvas-edge pairs
(`warp_top_left`, `warp_top_right`, `warp_bottom_right`, `warp_bottom_left`)
default to the identity quadrilateral. The four corners may move offscreen
within [-3, 3]; a convex clockwise or counter-clockwise quad is supported,
while crossed, collapsed or ill-conditioned quads fail closed. Corners are
relative to the canvas, not the source pixel aspect ratio.

The effect computes a projective homography once for the resolved frame
geometry and feeds the existing tile-bounded premultiplied inverse sampler.
Original alpha follows the identical inverse map. Identity and zero mix are
byte-exact; mix and border semantics are those of the existing spatial warp
contract. The projective pole is bounded before integer sampling. The CPU
reference is available; the GPU capability contract explicitly reports that
the new warp has no native shader rather than pretending GPU support.

The installed Filmora graphic corner-pin descriptor supplies the four ordered
native pairs and exposes their observed numeric controls. File identity and
digest are checked before constructing the comparison. The geometry is native
and source-independent, while exact vendor sampling or numerical output
parity is unverified. The reusable optical recipe is `corner_pin`; it can use
ordinary graph controls, including native motion and peak inputs.

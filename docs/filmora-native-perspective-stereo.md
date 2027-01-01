# Native camera planes and two-eye presentation

FrameRudiments' existing projective corner-pin sampler now accepts a reusable
`plane_project` spatial warp. It projects a flat RGBA plate through the
existing native perspective/look-at camera matrices, applying Euler XYZ
rotation, world translation, positive plane scaling, field of view and camera
position/target before solving the same inverse homography. Default camera
20 units and 45° FOV are calibrated to an exact identity for every aspect.
The controls are ordinary frame-local graph controls; the existing native
premultiplied sampler transports visible pixels and inherited alpha together.
Coincident eye/target, near-plane crossings, degenerate quads and unsupported
large projections fail closed. GPU capabilities remain explicitly CPU-only.

Nle3DTransform's observed neutral camera and transform controls inform the
native reference, without asserting proprietary coordinate convention or
corner displacement units. AR2D_Sticker accepts an explicit sticker plate
and authored screen-plane transform; no landmark detection or inferred
face attachment is performed. Beam 3D Logo uses explicit world points
projected by the same camera before the existing tapered beam stroke. This
is screen-width beam presentation, not hidden 3D depth-buffer occlusion.

Two new optical modes, `stereo_anaglyph` and `stereo_side_by_side`, consume
two explicit RGBA eye plates. Anaglyph selects premultiplied left red and
right green/blue with union support, so transparent colour does not bleed.
Side-by-side fits or squeezes into a fixed output canvas. Both support
explicit fractional convergence, eye swap and mix; the ordinary native
transform and placement code performs sampling. No stereo depth is
invented from mono material. The installed Stereoscopic descriptor requires
a named native output mode, maps observed swap and autoscale flags, and
requires explicit pixel convergence if a nonzero undocumented vendor value
is encountered.

Each comparison validates exact installed descriptor identity/digest. The
three optical recipes expose camera plane and both stereo modes for future
gallery and project work. Actual vendor AR tracking, volume/depth occlusion,
shader effects, camera coordinate convention and playback parity are not
claimed.

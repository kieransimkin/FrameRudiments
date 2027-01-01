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

## Depth-aware 3D beam

The installed Beam 3D descriptor is distinct from Beam 3D Logo and
explicitly enables its depth texture. The generic depth_path_stroke optic
uses a supplied world-space polyline, the existing camera projection,
and an independent opaque grayscale depth source. Near and far are
required camera-distance references; byte 0 means near and 255 means far,
linear in camera Z. The projected centerline's reciprocal camera distance
is interpolated across the screen segment before comparison, including
after trimming. Nearer scene surfaces occlude the beam; the existing
antialiased path coverage, width taper and alpha ramps remain in use.
Depth bias is explicitly in camera units. Rendering is striped and
does not infer scene depth, silently accept RGB/transparent depth, or
pretend that screen-space width performs true volumetric rasterization.
A separate composite node can overlay the transparent beam on video.
Vendor depth encoding, camera convention and shader parity remain
unverified; the reference requires calibrated native inputs.

## Perspective particle lattice

FormParticleUnity exposes an installed 100 × 100 × 3 count (30,000
points). The native point_lattice optic projects the entire explicit XYZ
grid with the existing vectorized camera and rotation math, using the
existing particle disc mask and fractional transform sampler in stable
far-to-near order. XYZ extent and screen pixel diameter are explicit,
instead of guessing vendor world/material scale; color is also explicit.
The native lattice is seekable, supports pitch/yaw/roll and normal graph
composition, and creates a new transparent painted silhouette. One-point
axes are centered. Counts are bounded to 65,536 and raster work to
64 Mi point-footprint pixels, with no silent point decimation. Source
plate supplies canvas dimensions only. This is an unlit CPU reference
for the observed neutral deformation/lighting controls, not the vendor's
particle simulation, material, noise, or true volumetric shading.

## Installed text edge and volume reference components

Five distinct text/mark descriptors now resolve their GUID plus actual
local routing metadata: the three EdgeGrid routes (TextEdgeGrid,
LogoShadowEdgeGrid, TextVolumeShineEdgeGrid), the 3DTextEdgeBeam fragment
route, and VectorText3DWhiteMode's VectorPath/VectorText3D route. The
native comparison requires an explicitly pre-rendered transparent unit
plate, pixel widths, colors and, where used, extrusion distance/angle,
grid period/line width, glow or bevel depth. It uses existing outline,
long shadow, swept alpha extrusion, edge light, bevel and procedural
stripe/matte DAG nodes; no new rasterizer or shader runtime is added.
A supplied vector plate is white-filled with the observed white albedo
before native bevel and extrusion. The native grid is an authored
orthogonal field clipped to derived edge coverage, not a claim about
the vendor's internal mesh. No mesh reconstruction, texture material
rendering, 3D lighting or vendor animation parity is claimed.

## Explicit facial geometry and localized beauty components

ARFaceDeformation and ARFaceStretch bind their actual installed descriptor
identities and neutral pose settings to the native two-input displacement
warp. The caller provides a frame-aligned RG map (128 neutral, map alpha
scales displacement) and explicit X/Y pixel amplitudes. No tracking,
landmark inference, identity inference or vendor deformation engine is
implied. SenseTimeSticker uses a caller-tracked RGBA sticker plate and
native over composition, with the observed unset profile.

SensetimeBeauty and Sensetime Beauty Converter reuse this explicit map
for geometry, followed by native bilateral smoothing and SDR grade
using observed smooth/whiten/redden/contrast/saturation/sharpen settings
as native reference strengths. All geometric changes, including eye/jaw
shape, require the authored map; other learned-model controls are not
inferred. An independent destination-space skin alpha matte is required.

A new generic masked_mix optical graph node interpolates base and
processed RGBA branches by the third plate's actual alpha, using the
existing premultiplied weight blender in 96-row stripes. This avoids
thresholded transitions and double source-over alpha. Exact zero/full
weights preserve all source bytes including hidden RGB. The explicit
mix control scales selection strength. The original source outside
the skin matte is untouched by the grade, and the warp's coverage is
retained by these alpha-preserving color/filter components. Vendor
detector, profile, landmark deformation and beauty transfer-function
parity remain unverified.

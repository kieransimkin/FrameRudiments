# Native arbitrary polyline strokes and path trim

Four installed Filmora graphic-service descriptors now have editable native
stroke/trim comparison graphs: path, path_render, path_trim and shape_render.
The local descriptor path, identity and hash are revalidated; path_bind and
path_clear are inventoried as workflow stages without standalone rendered
pixels, not counted as effects.

There are no authored path vertices in the factory descriptors. Supply
explicit normalized `path_spec={"points":[[x,y],...],"closed":false}`
as part of visual_controls. The graph generates a neutral white plate and
clips it through the existing tiled optical matte renderer. The reusable
`path_trim_stroke` optical mode exposes pixel stroke width, normalized
start/end/offset and reverse. Geometry is bounded to 128 explicit vertices;
zero length and repeated closing vertices are rejected. Trim is computed
by physical pixel arc length before rasterization, not by vertex index.
Closed paths wrap at the authored start and preserve that start when reversed;
open paths clip the shifted interval. Stroke coverage uses rounded endpoint
and join distances in the existing antialiased tiled mask path. Out-of-tile
segments are culled before distance arithmetic.

The native controls can be animated, including through the effect graph's
DanceRudiments motion or peak bindings. Connect the resulting alpha plate
to our existing fill, stroke, shadow or matte effects. The comparisons are
straight-segment references, not vendor spline reconstruction; unknown
vendor path-render selectors, trim scope/direction/auto-rotation, endpoint
shape geometry and exact editor sampling remain unverified. Do not
invent authored paths or claim WFP output parity.

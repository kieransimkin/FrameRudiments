# Default continuous eased camera movement

New camera timelines without an authored interpolation choice use
`continuous_c2`: bounded, monotone quintic interpolation with matching
velocity and acceleration at genuine intermediate waypoints and rest at
the ends. Pan/centre and geometric zoom are separate time tracks; a
zoom-only key neither delays a pan nor introduces a pan stop. This is
used for native viewport, bitmap and procedural-fractal cameras; space
flight uses the same time-track interpolation for position, orientation
and geometric field of view. Named camera motion defaults to smooth
native samples unless the author explicitly chose interpolation, with
quintic easing for its gain envelope.

Existing explicit linear, smoothstep, step/cut and continuous cubic
choices retain their semantics. Explicit zoom-weighted relative pan
retains the legacy path with a quintic default easing if none is
specified. `smootherstep` is also selectable for movement that should
come fully to rest at each genuine authored waypoint. A loop with
mismatched final and initial pose still has its explicitly authored
wrap; use matching endpoint poses or ping-pong for spatial continuity.

The quintic interpolation uses ordered Bezier control values;
shared slopes are capped against both adjacent secants, so no
unrequested excursion occurs outside a key span. Swept depth planning
continues to use actual independent camera coordinates and all shutter
samples. Camera easing is not a license to declare absent source
coverage: generate and verify the necessary swept fields before render.

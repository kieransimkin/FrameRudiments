# Actual clean-camera temporal QA

`framerudiments.temporal_transition.TemporalPolicy` records the caller's exact
calibration SHA-256, clean output size, ROI margin, patch dimensions, absolute
camera-compensated motion and same-view contribution error triples, and a local
octave-boundary-excess triple. No artistically qualified limits are built in.
Calibration must use accepted comparable clean imagery, the same output size,
ROI, patch geometry, interpolation and camera sample timing. Freeze thresholds
before evaluating prospective imagery. Keep actual creative/technical acceptance
separate from pixel similarity or the temporal score alone.

`evaluate_clean_camera(indexed_poses, draw, policy, complete_camera=...)`
uses actual consecutive camera world rectangles and known scale/translation;
prior-frame reprojection requires real prior-image cubic support over the
calibrated ROI. Content translation without a corresponding camera motion is
not compensated. The actual same-view sample is rendered with the previous
depth contribution setting at the current viewport, not a fitted image
transform. Metrics are RGB absolute mean, 95th percentile complete patch mean,
and maximum complete patch mean; octave-boundary excess compares local
non-crossing neighbors, not unrelated frames. A partial prefix, insufficient
boundary neighbors, or unsupported ROI cannot claim complete temporal pass.

Use `clean_compositor_draw(compositor, policy, supersample=2)` with an actual
registered `OverscanCompositor` or compatible strict full-viewport renderer.
It samples real 2x pixels and performs one Lanczos downsample before clean-frame
metrics. The optional existing `motion_flow` or `raster_detail` environment
provides OpenCV. No generation, model downloads or runtime fallback occur.
Still separately prove every actual fractional viewport/exposure's coverage,
registered source provenance, visual new-motif continuity and actual encoded
output. The API does not relax existing geometry or force a temporal default.

## Optional direct common-world resampling attribution

Pass `resampling_attribution_sha256=<independent frozen calibration SHA-256>`
only when the real renderer and actual clean camera have been independently
validated for this diagnostic. The existing strict prior cubic support check
ensures the fixed ROI lies inside the common physical world; unsupported pan,
pull or zoom holds rather than inventing a border or changing calibration.
At the exact current pixel centers, sample previous contribution weights and
current weights directly from the same registered renderer. This equals the
original same-view structural metric. Separately compare the actual warped
previous rendered frame against the direct previous-weight sample (camera-only
resampling error, not structural change).

All original absolute warp and same-view caps remain compulsory. A measured
old local warp boundary failure can be attributed only if the direct-world
structural boundary passes and camera-only excess independently exceeds the
same failed component cap; for maximum patch, both peak patches must coincide.
All failed indices, old boundary pass/fail, direct and camera-only metrics,
and calibration identity remain in the receipt. No generic cap or automatic
fallback is introduced. Calibration must demonstrate unchanged-source moving
camera behavior and reject abrupt content patches, translations and switches.
Actual visual review, coverage, provenance and full-camera checks remain
mandatory. This option does not retroactively modify earlier held evidence.


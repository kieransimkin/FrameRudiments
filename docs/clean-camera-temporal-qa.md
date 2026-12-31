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

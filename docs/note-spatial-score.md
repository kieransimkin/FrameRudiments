# Walk-through MIDI score

The native `spatial-score` layer represents MIDI in true depth:

- **X:** continuous output seconds. Each note starts and ends at the same time as in the 2D views.
- **Y:** MIDI pitch, with a shared semitone scale across the parts.
- **Z:** track or channel plane, with a distinct colour and label for each part.

Notes are solid shaded prisms. The body ends at physical release; a darker,
thinner tail continues until pedal sustain ends. Zero-duration attacks draw a
small onset marker without creating a held note. The thin playhead frame
crosses every plane. Optional camera motion changes the view, never the source
clock or waveform. The same MIDI notes can also drive the flat arrangement,
the automatic stave/tab and other views without a separate import.

```json
{
  "id": "space", "type": "notes", "view": "spatial-score",
  "file": {"path": "notes.json", "sha256": "<NOTE_TIMELINE_SHA>"},
  "bounds": [0, 0, 1920, 1080], "tracks": [1, 2, 3, 5],
  "history_seconds": 2, "lookahead_seconds": 4,
  "spatial": {
    "group_by": "track", "time_mode": "scroll",
    "camera": "orbit", "yaw_degrees": -25, "pitch_degrees": 15,
    "orbit_degrees": 16, "orbit_seconds": 14
  }
}
```

- Use `camera: "fixed"` for a reading camera; omit the two orbit fields.
  `camera: "orbit"` sweeps smoothly around the configured yaw around fixed
  depth planes on the existing programme time. Its framing stays constant.
- Use `time_mode: "overview"` for a complete short excerpt, or `"scroll"`
  for a longer song. Whole-second ruler marks are neither beats nor quantisation.
- Use `group_by: "channel"` when the instrument separation is in channels,
  or group by original SMF track and retain its name. Select 1..16 parts.
  `track_spacing` controls the physical gap between planes.
- The default note budget is 512 per viewport (`max_visible_notes`, up to
  2048). Dense views fail with a diagnostic rather than silently drop notes.
  Use shorter windows or select tracks. Large native rasters use a real CPU
  depth buffer; set a lower `render_quality.spatial_scale` or smaller layer
  bounds if the supersampled raster exceeds the memory budget. No GPU or
  OpenUSD install is required. The project's pinned font supplies labels;
  set `labels: false` for a text-free background layer.

This uses FrameRudiments’ existing perspective and triangle raster math, with
per-pixel depth testing. It does not tilt a composited 2D image. Reading and
orbit cameras both show the same underlying performance. No fingering,
transcription or key/chord inference is introduced by this view.

See also [3D MIDI instruments](note-instruments-3d.md), which show the playing position rather than the arrangement.

## Reproduce the CI gallery

Install the normal development extras and set `FRAMERUDIMENTS_TEST_FONT` to the
explicit font on your machine. The qualifier imports the original sample MIDI,
adds synthetic audio from its note intervals, checks cached and uncached seeks
against each other and fully decodes both 60 fps clips.

```sh
python integration/qualify_spatial_score.py --output spatial-score-proof
```

[Watch the gallery](https://kieransimkin.github.io/FrameRudiments/spatial-score/).
The comparison uses an original synthetic performance, not an extracted
commercial track or a claimed transcription result.

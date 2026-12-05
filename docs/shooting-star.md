# Moving shooting stars

The native `shooting-star` layer moves a supplied, checksum-pinned transparent
sprite along a seeded trajectory. A fading head travels across the picture;
eight default after-images stay on positions it has already passed and then
fade. The head and echoes use one position function. No stationary trail is
substituted for motion.

![Actual native source-clocked shooting-star output with synthetic public sprite](media/shooting-star.png)

[Play the actual 60 fps demonstration](media/shooting-star.mp4).
The demonstration uses synthetic silent audio and a small procedural test
sprite; it contains no release artwork or lyrics. Generate it with
`python scripts/demo_shooting_star.py OUTPUT --ffmpeg PATH`.

```json
{
  "id": "meteor",
  "type": "shooting-star",
  "asset": {"path": "meteor.png", "sha256": "YOUR_ACTUAL_SHA256"},
  "width": 240,
  "anchor": [0.9, 0.5],
  "seed": 17,
  "cycle_beats": 8,
  "origin_beat": 0,
  "origin": [0.5, -0.15],
  "origin_jitter": [0.4, 0.45],
  "travel": [-0.48, 0.32],
  "head_start": 0.08,
  "head_end": 0.42,
  "echoes": 8,
  "echo_opacity": 0.18,
  "echo_fade": 0.5,
  "echo_power": 1.6
}
```

`origin` and its positive jitter are viewport fractions (x of width, y of
height). **Both** `travel` components are fractions of frame width, matching
a CSS `vw` path. One origin is seeded per cycle. The seed is recorded and
repeatable; random access, chunk boundaries and replay do not reroll it.
`origin_beat` shifts the source-beat cycle; it is not an output-time offset.
At variable tempo the current project source-beat clock remains the owner.

The sprite's forward direction is right. It is resized with preserved aspect
and rotated locally to face travel. `anchor` is a fraction of the resized
sprite, before rotation, and defines the point placed on the path. Set it near
the head of a long meteor. The full frame is never rotated. Optional
`crop_alpha` changes the sprite's local coordinates; define the anchor after
that crop. The supplied bitmap is retained rather than stretched into a
generic streak.

The head travels linearly from `head_start` to `head_end`, expressed as cycle
fractions; its opacity is a sine envelope. Echo i is sampled at (i+1)/(N+1).
It appears only after the head passes, fades for `echo_fade` cycles and may
survive into the next cycle. Echo count (0–32), fade (up to two cycles) and
rotated raster allocation (16 megapixels) are bounded. `opacity` scales both
head and echoes. Fully transparent pixels and offscreen travel are clipped to
optional frame-local `bounds`; no opaque rectangle is introduced.

Optional `start_seconds`, `end_seconds` and `cue_labels` gate the whole layer
using the original source clock. They do not restart or delay the underlying
cycle. For a one-off cue, set the cycle origin explicitly from its source beat
and bound the layer's active source interval. Repeated source passages repeat
their source-clocked trajectories. Independent occurrences need explicit
adapter choices, not an implicit second clock.

Use ordinary masks, source layers and effect-graph composition to keep the
meteor behind foreground objects and clear of lyrics. Native captions remain
editable and can use [bevel and drop shadow](rich-lyric-effects.md). Campaign
containers, sprites and timing remain adapter-owned. Frame reports record
source-clocked event positions, alpha, cycle and seed; these technical receipts
do not establish visual approval or lyric timing.

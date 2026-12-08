# Group sprite motion

Add a native `sprite-group` layer to a FrameRudiments project to give many
instances of a transparent sprite their own heading and local neighbours.

| `mode` | Default movement |
| --- | --- |
| `swarm` | Loose, restless movement around neighbours with very little heading agreement. |
| `flock` | Neighbours turn together and keep wider spacing. |
| `shoal` | Strong attraction keeps the group together, but individuals face different ways. |
| `school` | A close, aligned group keeps a common heading and reacts to a nearby predator. |

```json
{
  "id": "herring",
  "type": "sprite-group",
  "mode": "school",
  "asset": {"path": "herring.png", "sha256": "<actual 64-character SHA-256>"},
  "bounds": [0, 0, 1920, 1080],
  "width": 34,
  "count": 60,
  "seed": 13,
  "orient_to_motion": true,
  "heading_offset": 0,
  "controls": {"speed": 0.26, "avoidance": 3.2},
  "modulations": [
    {
      "target": "style.flow_x",
      "motion": {"kind": "named", "pattern": "circle", "rate": 0.25},
      "axis": "x",
      "range": [-0.65, 0.65]
    },
    {
      "target": "style.predator_speed",
      "motion": {"kind": "named", "pattern": "bounce"},
      "axis": "y",
      "range": [0.28, 0.62]
    }
  ],
  "predator": {
    "asset": {"path": "predator.png", "sha256": "<actual 64-character SHA-256>"},
    "width": 65,
    "every_beats": 4,
    "phase_beat": 0,
    "lifetime_beats": 2.75,
    "max_active": 2,
    "avoid_radius": 0.32,
    "pulse": 0.8,
    "movement": "chase"
  }
}
```

- **Appearance.** Sprites default to right-facing art and rotate about their
  centre. Set `heading_offset` to the art's counter-clockwise angle from right
  (up-facing = 90°), or turn `orient_to_motion` off to leave the art untouched.
  Width is in output pixels, with authored aspect preserved. Defaults are 36
  instances, 24 px wide, full-frame bounds, seed 0 and opacity 1. Use 1–160
  instances and 1–512 px sprite widths. `start_seconds`, `end_seconds` and
  `cue_labels` gate visibility, not the underlying simulation.
- **Motion.** `perception_radius` and `separation_radius` are fractions of the
  viewport's shorter side, as is predator `avoid_radius`. `speed` and
  `predator_speed` are shorter sides per second; `flow_x` and `flow_y` are
  accelerations (positive right/down). Also modulate `cohesion`, `alignment`,
  `separation`, `wander` and `avoidance`. Drivers use the existing
  [native Rudiment modulation](rudiment-renderers.md) sampler, including
  named patterns and pinned saved recordings. Samples use the current or latest
  prior program frame. Reported `consumed_value` reflects clamping.
- **Predators.** Omit `predator` to disable them, or omit its asset for an
  invisible repulsor. They enter at a seeded edge on `phase_beat + n × every_beats`
  on the project's continuous beat clock, including saved variable-tempo beats
  and excerpt repeats. `chase` steers toward the nearest sprite; `patrol` carries
  its heading until it reflects off a boundary. Both accelerate on each beat
  when `pulse` is nonzero. `lifetime_beats` and `max_active` bound their presence;
  the oldest is retired first when the cap is reached. Spawn cadence defaults
  to four beats; default lifetime is three beats, with at most two active.
- **Reconstruction.** The CPU solver advances at 60 Hz, independently of render
  order, and keeps a bounded set of in-memory checkpoints. A fresh worker
  seeking late in a long programme may replay from the start; it will not
  change the group's starting seed or render a different trajectory. Beat
  crossings are dispatched on the next solver tick. Modulator lag/smoothing
  are expressed in the configured sampling frames as elsewhere in the renderer.

## Render the comparison demo

Run this from a checkout with an installed development environment and FFmpeg:

```sh
PYTHONPATH=src python scripts/demo_sprite_groups.py ./group-demo --ffmpeg /path/to/ffmpeg
```

The demo uses a generated beat track and sprites, showing all four behaviours
side by side. The orange predators enter on the beat and the schooling group
also responds to a named Rudiment. It writes a reusable pinned project, a
preview still, and the encoded video.

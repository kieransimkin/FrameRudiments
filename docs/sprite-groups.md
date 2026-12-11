# Group sprite motion

Add a native `sprite-group` layer to a FrameRudiments project to give many
instances of a transparent sprite their own heading and local neighbours.
This page covers the original four modes and the control system. See the
[behaviour mixer](sprite-behaviours.md) for all 32 modes, mixable algorithms,
and a generator for new combinations. The [musical timing guide](sprite-music.md)
covers swung beat envelopes, StemLab spectral bands, onset holds, and real-song examples.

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
  named patterns and pinned saved recordings. Samples use the simulation's source time. Reported `consumed_value` reflects clamping.
- **Predators.** Omit `predator` to disable them, or omit its asset for an
  invisible repulsor. They enter at a seeded edge on `phase_beat + n × every_beats`
  on the project's continuous beat clock, including saved variable-tempo beats
  and excerpt repeats. `chase` steers toward the nearest sprite; `patrol` carries
  its heading until it reflects off a boundary. Both accelerate on each beat
  when `pulse` is nonzero. `lifetime_beats` and `max_active` bound their presence;
  the oldest is retired first by default when the cap is reached. Spawn cadence defaults
  to four beats; default lifetime is three beats, with at most two active.
- **Reconstruction.** The CPU solver advances at 60 Hz, independently of render
  order, and keeps a bounded set of in-memory checkpoints. A fresh worker
  seeking late in a long programme may replay from the start; it will not
  change the group's starting seed or render a different trajectory. Beat
  crossings are dispatched on the next solver tick. Modulator lag and smoothing
  use 60 Hz simulation ticks.

## Render the comparison demo

Run this from a checkout with an installed development environment and FFmpeg:

```sh
PYTHONPATH=src python scripts/demo_sprite_groups.py ./group-demo --ffmpeg /path/to/ffmpeg
```

The demo uses a generated beat track and sprites, showing all four behaviours
side by side. The orange predators enter on the beat and the schooling group
also responds to a named Rudiment. It writes a reusable pinned project, a
preview still, and the encoded video.

## Match the music and direct individual sprites

The layer has two control banks: **group** `controls` / `modulations` and
**predator** properties / `predator.modulations`. Both support an
`individuals` list of `{"index": 0, "controls": {}, "modulations": []}` entries
(`predator.individuals` selects a live predator slot, 0–7). Each individual
inherits the group's current values, then applies its own authored overrides
and its own drivers. Group `count` and predator scheduling controls belong to
the bank, not a single participant. If count drops, high-numbered group slots
retire; if it rises, those slots are recreated with their current birth controls.
The compositor viewport, seed, slot indices and pinned asset inventory are
fixed. To switch artwork with music, supply up to seven pinned `variants` and
bind `asset_index` (0 is the base asset, if supplied).

Numeric controls use the existing `range`, transfer curve, combination,
weight, lag and smoothing. For a boolean or enum, replace `range` with
`choices`, for example `["patrol", "chase", "orbit"]`. Bindings are
sampled causally on the simulation's exact 60 Hz source-time grid before
integration; lag and smoothing count those ticks rather than encoded or
shutter samples. Named and table sources use the project beat clock; a named
pattern can select continuous or excerpt-local phase with `repeat_clock`.

- Use `motion.kind: "match"` with the pinned StemLab candidates file,
  `source_index`, `match_index`, and an optional `source_offset_seconds`:
  that source's saved fit origin and phase drive the selected axis.
  The control falls back outside the match window. Non-overlapping saved matches
  can drive one property in sequence; smoothing never samples across the
  inactive edge. Use `allow_outside_match` only if you intend extrapolation.
- Use `motion.kind: "recording"` with a pinned StemLab peak recording and its
  actual `axis` name, usually `"peak"`. For normalized envelopes use
  `curve: "linear"` and `range: [0, 1]` (quiet is -1, peak is +1).
  Choose the recording's `outside: "neutral"` explicitly for unused source
  regions; otherwise an out-of-range recording is an error. Neither mode
  redetects tempo or generates new matches during rendering.

### Control targets

| Scope / category | Bindable keys (prepend `style.` or `predator.`) |
| --- | --- |
| Both: appearance | `width`, `opacity`, `scale_x`, `scale_y`, `anchor_x`, `anchor_y`, `heading_offset`, `rotation`, `spin`, `orient_to_motion`, `visible`, `red`, `green`, `blue`, `asset_index` |
| Both: explicit motion | `position_x`, `position_y`, `position_weight`, `velocity_x`, `velocity_y`, `velocity_weight`, `flow_x`, `flow_y`, `speed`. Position is a fraction of the viewport; velocity is in short sides per second. A weight of zero leaves the solver in charge. |
| Group / group individual | `mode`, `enabled`, `perception_radius`, `separation_radius`, `cohesion`, `alignment`, `separation`, `wander`, `wander_rate`, `wander_variation`, `edge_margin`, `edge_force`, `speed_variation`, `min_speed_ratio`, `max_speed_ratio`, `speed_response`. Group-only: `count`. |
| Group birth and response | `birth_x`, `birth_y`, `birth_spread`, `birth_heading`, `heading_spread`; `response` (`flee`, `attract`, `ignore`), `avoidance`, `reaction_radius`, `reaction_power`, `reaction_lookahead`, `reaction_speed`, `reaction_cohesion`. `style.predator_speed` remains a fallback for existing projects. |
| Predator birth | `spawn_edge` (`random`, `left`, `right`, `top`, `bottom`, `point`), `spawn_x`, `spawn_y`, `spawn_spread`, `spawn_heading`, `heading_spread`, `lifetime_beats`. Birth settings are sampled when each slot is created. Along an edge, only the coordinate along that edge applies. |
| Predator steering and threat | `movement` (`chase`, `patrol`, `orbit`), `chase_target` (`nearest`, `centroid`), `turn_strength`, `lookahead`, `orbit_x`, `orbit_y`, `orbit_radius`, `orbit_direction`, `avoid_radius`, `threat`. A hidden predator still exerts its configured threat. |
| Predator pulse | `pulse`, `pulse_every_beats`, `pulse_phase`, `pulse_decay`, `pulse_clock` (`beat` or `birth`). |
| Predator bank: scheduling | `spawn_enabled`, `spawn_mode`, `every_beats`, `phase_beat`, `max_active`, `spawn_count`, `overflow` (`replace-oldest` or `skip-new`), `trigger_level`, `trigger_threshold`, `trigger_hysteresis`, `cooldown_beats`. |

Spin is integrated in degrees per second. A mode change supplies a different
flocking preset for controls you haven't overridden and doesn't reset the
population. Predator creation supports `beat` (regular grid), `signal` (rising
crossing), `cue` (timed cue only), `beat-gated` (grid while signal is high), and `beat-or-signal`
(either, coalesced if both land on one tick). Cooldown and hysteresis suppress
repeat firing. If cadence changes during a song, the scheduler accumulates
phase rather than regenerating all past spawn events. Lifetime is sampled at
birth; an expired sprite cannot reappear because a later driver increases it.

Example: this predator bank will spawn on a beat only while the chosen peak
envelope is high, change movement with a separate native Rudiment, and make
one slot visually larger:

```json
{
  "spawn_mode": "beat-gated",
  "every_beats": 2,
  "trigger_threshold": 0.72,
  "cooldown_beats": 1,
  "spawn_count": 2,
  "modulations": [
    {"target": "predator.trigger_level", "axis": "peak", "range": [0, 1],
     "motion": {"kind": "recording", "file": {"path": "peak.json", "sha256": "<actual SHA-256>"}}},
    {"target": "predator.movement", "axis": "x", "choices": ["patrol", "chase", "orbit"],
     "motion": {"kind": "named", "pattern": "circle", "rate": 0.25}}
  ],
  "individuals": [
    {"index": 1, "controls": {"width": 48, "pulse": 0.9, "threat": 1.5}}
  ]
}
```

Group members and predators can also [play beat-synced sprite sheets](sprite-animation.md), with slot offsets bindable to motions or timed cues.

# Chained particle effects

Use an optional `program` on the ordinary `emitter` layer to compose particle
bursts, paths and follow-on spray, sparks or glows. Each parent emits at an
authored event **from its own position**, optionally adding some of its velocity
to the child's velocity. With no program, the existing emitter behaves as before.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/particle-programs/)
builds eight standalone 60 fps examples. Each includes a downloadable project,
its pinned assets, a poster, the video, and a native frame-event ledger.

| Example | Building blocks |
| --- | --- |
| Fireworks | Animated comet, true path trail, apex-triggered rings and willow branches, nested glitter. Bursts land on beats 2, 4 and 6. |
| Fountains | Layered ballistic jets, floor contact, inherited velocity, fine secondary spray and expanding rings. |
| Spells | Contracting orbit, beat-looped rune sheet, target-path cast, end-of-life bloom. |
| Breaking waves | Animated crest sheet, thrown droplets, impact spray and foam. A stylised composite, not shallow-water or fluid simulation. |
| Bubble pops | Beat-looped bubbles move independently and become splashes and rings at expiry. |
| Glitter lyrics | Points derived from the ink mask of original demo words. Seeded particles fly to those points and hold the resulting letters. |
| Portals | Independently rotating rings and inward sparks with path trails. |
| Vortex smoke | Expanding, rising puffs and embers turning around a shared centre. |

## Small example

This is a complete layer for a 480 × 270 project. In this synthetic example the
fixed-time ascent lasts half a second. Set `align_event: "apex"` to derive
the anticipation from the trajectory rather than entering it by hand. Beat times are always resolved on the enclosing
project clock, including a nonuniform StemLab beat map.

```json
{
  "id": "comet",
  "type": "emitter",
  "kind": "particles",
  "bounds": [0, 0, 480, 270],
  "style": { "seed": 41, "fade_in": 0 },
  "program": {
    "root": "comet",
    "schedule": { "beats": [2, 4, 6], "align_event": "apex" },
    "nodes": {
      "comet": {
        "style": {
          "burst_count": 1, "emitter_x": 0.5, "emitter_y": 0.8,
          "direction": -90, "speed": 0.8, "speed_variance": 0,
          "spread": 0, "gravity": 1.6, "drag": 0, "turbulence": 0,
          "lifetime": 0.51, "size": 3
        },
        "trail": { "seconds": 0.22, "samples": 10 },
        "children": [{ "event": "apex", "node": "spark", "inherit_velocity": 0.15 }]
      },
      "spark": {
        "style": {
          "burst_count": 48, "spread": 360, "speed": 0.35,
          "lifetime": 0.9, "shape": "soft", "size": 2.2, "blend": "add",
          "colour": "#ffda9d", "secondary_colour": "#ff7285"
        },
        "trail": { "seconds": 0.24, "samples": 8 }
      }
    }
  }
}
```

### Scheduling, paths and events

- Choose one schedule: explicit `beats`, an accented/swung `grid`, continuous
  `rate` (particles per second), a pinned cue file via `cue_labels`, or native
  `signal` crossings. Time-based schedules default to the original `source`
  beat, or can follow the stitched `continuous` beat across repeated excerpts.
  Continuous `rate` uses seconds and cannot be combined with other schedules.
- A `grid` supports `every_beats`, integer `subdivision`, `phase_beats`,
  `swing` and cyclic `accents`. For example, `every_beats: 1, subdivision: 2,
  swing: 0.2, accents: [1, 0.5, 0, 0.25]` creates swung eighths whose active
  cells scale each root burst; zero omits a slot. Beat interpolation always uses the project clock.
- To put a **visible event** on a marked beat, choose `align_event: "apex"` or
  `"death"` on a timed schedule and supply the corresponding root child link.
  The engine solves the lead from that root's native style sampled at the
  target. Apex alignment needs upward ballistic motion, downward gravity, and
  zero spread, velocity variance and turbulence; it supports drag. Death
  alignment uses the root lifetime and cannot be interrupted by an impact plane.
  Without alignment you can still specify a fixed `lead_seconds`. Anticipation
  that would launch outside the excerpt does not create a root.
- For off-grid cues or peaks, `quantize` optionally snaps to the nearest,
  previous or next beat cell using subdivision, phase and swing. A snap is
  accepted only within `window_beats`, never across an excerpt boundary.
  Multiple hits that snap to the same cell produce one trigger per schedule.
- A `signal` consumes native `motion` plus an `axis`, `threshold`, lower
  `release`, and `cooldown_beats`. It can take a saved StemLab peak, a spectral
  band, a named Rudiment or a beat envelope. A sustained value does not
  retrigger until rearmed. By default an axis already high at the start
  does not fabricate a crossing; use `fire_at_start: true` to include that
  first hit explicitly. `sample_hz` controls the fixed search rate, 10–120 Hz,
  independent of render FPS. No new audio analysis runs during rendering.
- Node style uses the [ordinary numeric and colour controls](particle-smoke.md).
  A node's style overrides the corresponding layer-level values. Each node can
  also declare its own `modulations` with numeric `style.*` targets using
  native beat inputs, recorded peaks or spectrum, and Rudiments. Style and
  motion inputs are sampled on the active frame grid at birth, then held for
  that particle's lifetime, except that an event-aligned root uses target-time
  style to calculate and preserve its anticipation. Continuous schedules support native rate modulation
  with a seeded 120 Hz event lattice. Timed bursts use the root's `burst_count`.
- Birth regions are `point`, `ring`, `disc`, `box` or `line`. Use radius
  and optionally `radius_y`; positions are expressed in normalized viewport
  coordinates. For a horizontal line set `radius_y: 0`. A ring or disc with
  only `radius` stays circular on rectangular canvases.
- Motion is `ballistic` by default. `orbit` and `vortex` rotate about
  `centre: [x,y]` at signed `turns` per second; signed `contraction` controls
  exponential pull inward or expansion, with optional ballistic drift. A
  `target` path eases to ordered `points: [[x,y], ...]` by the `arrival`
  fraction of lifetime and holds its point. Assign one point per particle to fill
  glyphs or a shape.
- A child link uses `birth`, `apex`, `impact` or `death`. For ballistic
  `apex`, the unperturbed vertical trajectory must change from rising to falling
  during its lifetime; keep turbulence off when the visible apex must be exact.
  A ballistic `impact_y` detects downward crossing of a horizontal plane,
  terminates the parent and triggers `impact` in place of natural `death`.
  The optional `inherit_velocity` scales the parent's velocity at that point.
- `trail.seconds`, `samples`, `opacity` and `width` control tapered samples
  along the **actual past path**, not copies stretched in the initial direction.
  A node can use its own pinned `particle_sprite` or
  [beat-looped grid](sprite-animation.md) with independent slot offsets.

### Control already-flying particles

Use `live_modulations` on each node when changes must affect existing particles,
not just new births. Supported targets include `style.path_x`,
`style.path_y`, `style.path_rotation`, `style.path_scale`, `style.opacity`,
`style.size`, `style.hue`, `style.brightness`, `style.saturation`,
`style.rotation`, `style.spin`, `style.softness`, `style.stretch`, the two
pulse controls, `style.trail_width`, `style.trail_opacity`, and
`style.sprite_frame_offset`. These use the same native source axis, transfer
range, combine operator and causal smoothing as birth controls.

```json
"live_modulations": [
  {
    "target": "style.path_x",
    "axis": "x",
    "range": [-0.04, 0.04],
    "motion": {"kind": "named", "pattern": "circle", "rate": 0.5}
  },
  {
    "target": "style.trail_opacity",
    "axis": "pulse",
    "range": [0.1, 0.85],
    "motion": {"kind": "beat-envelope", "hold": 0.05, "release": 0.2}
  }
]
```

Historical trail points use the live pose at their own frame. Children emit
from where the parent is drawn at the event; inherited velocity takes the
path tangent without treating a pose step as a physical impulse. Live pose
is not a physical force. For nodes with a floor contact plane, and for
beat-aligned apices, live vertical pose/rotation/scaling are rejected so
paint cannot drift away from the timed physical event.

Graphs are acyclic, with at most 16 nodes, five levels and bounded histories,
event descendants and live sprites. They rebuild the same seeded analytic paths
on cold seek; retained root trees only accelerate replay. Frame reports count
root births, child trigger occurrences, active particles and selected atlas
cells. `beat_targets` lists the exact target/launch times separately from observed
child triggers; `live_modulations` records which nodes and values drove a frame.
The gallery changes tempo mid-scene, verifies observed alignment and uses native
pixel comparisons to prove each of the eight live-control examples. New code
does not modify existing layer types, audio, or cue files.

To build all eight examples from the repository:

```bash
python scripts/demo_particle_programs.py ./particle-programs-build \
    --pages ./particle-programs-site --jobs 2
```

The gallery uses generated graphics and a variable-tempo authored click track, not song-audio
inference. With a portable project unpacked into its own directory, render its
`project.json` with the regular FrameRudiments render command.

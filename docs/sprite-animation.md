# Beat-synced sprite sheets

Use the same source-pinned project clock you use for motions, cues and subtitles.
The renderer selects one image cell per sprite, before the existing rotation,
tint, glow, masking, or trail. Variable tempo (including imported StemLab beat
grids) changes how quickly the loop advances; video FPS does not set the loop duration.

[Watch the CI gallery](https://kieransimkin.github.io/FrameRudiments/sprite-animations/).
The gallery switches an audible click from 100 to 150 BPM while showing four
fixed offsets, a moving group with predators, and cue-driven particle bursts.
It uses generated artwork and a synthetic click for a known timing reference.
The [music gallery](https://kieransimkin.github.io/FrameRudiments/sprite-music/)
uses bundled StemLab songs.

## Configuration

For an ordinary sprite, point its existing pinned `asset` at an RGBA grid.
Cells must be equally sized with a consistent anchor inside each cell; trim or
pad your artwork on export, not per frame. Explicit frame ordering uses zero-based
row-major cell indices, starting in the top-left. Repeating a cell in `frames`
holds it for additional subdivisions.

```json
{
  "columns": 4, "rows": 2,
  "frames": [0, 1, 2, 3, 3, 2, 1, 0],
  "cycle_beats": 2,
  "clock": "continuous",
  "phase_beats": 0,
  "frame_offset": 0,
  "offset_step": 1,
  "offset_jitter": 0,
  "offsets": {"0": 3, "7": -2}
}
```

Set the object above as `sprite_animation` in the appropriate location below.
Grid dimensions default to 1×1; omit `frames` to traverse every cell.
A one-beat cycle is the default. On an excerpt repeat, `continuous` keeps
time advancing; `source` restarts the phase at the excerpt's original beat.
Positive `phase_beats` or `frame_offset` advance the sequence. Each slot’s
fallback offset is `offset_step * slot` plus optional signed seeded
`offset_jitter`. Explicit `offsets` replace that fallback. Group-wide,
individual, cue-driven and modulated `animation_frame_offset` adds to it.

| Render path | Configuration |
| --- | --- |
| Ordinary `sprite` and lyric art | `sprite_animation` on the layer or `lyric_art.placement`. Do not use it with legacy `atlas` or `crop_alpha`. |
| Swarm/flock/shoal/school and other group behaviours | `sprite_animation` on the layer and independently inside `predator`; variants in each bank share that bank's layout. `individuals[].controls.animation_frame_offset` and `predator.individuals[].controls.animation_frame_offset` accept signed frame offsets. Timed cue controls and modulation targets `style.animation_frame_offset` and `predator.animation_frame_offset` also work. Offsets never change steering, facing, or birth rules. |
| Native emitter | `particle_sprite` plus `sprite_animation` on the layer. For a pinned `particle_atlas` manifest instead, omit dimensions; its existing cell count is authoritative. Legacy age-based atlas playback is unchanged without the new option. |
| Word indicator and its particles | `word_indicator.sprite` and `word_indicator.sprite_animation`; configure `word_indicator.particles.sprite` and its own `sprite_animation` for independent particle art. |
| Note impacts | `impacts.particle_sprite` (or `impacts.particle_atlas`) and `impacts.sprite_animation` on a `notes` layer using the `note-impacts` view. |
| Sprite Rudiment visualisers | `style.sprite_animation`. The built-in themes are 8×8; for custom art use the existing `sprite_asset`, `sprite_columns` and `sprite_rows`. Omit grid dimensions in the animation object. Explicit `frames` chooses the exact cell sequence instead of legacy row/stride selection; `sprite_animation_phase` adds a frame offset in this mode. |
| Shooting stars | `sprite_animation` on the layer; use shared cell registration instead of `crop_alpha`. Echoes sample the original passing beat, not the current head cell. |
| Atlas-backed fire | `style.sprite_animation` with a looping `footage`, `sprites`, or `mantaflow` source; the manifest owns dimensions. The clock drives animation without retiming the plume or the birth rate. |
| GPU snow point sprites | `style.particle_sprite` plus `style.sprite_animation` on a `material` with `kind: "snow"`. The native shader samples a separate cell per flake while retaining depth, spin, and motion. |

Group and predator slots are independently numbered from zero. Offsets on
particle emitters can target a burst ordinal (`"1"`) or a particular
`"birth:ordinal"` (`"180:1"`). For continuous or cue emitters the birth
is the output frame on the active native sampling grid, and cue particle
ordinals use the emitter's stable cue-burst numbering (first cue starts at
512); for note impacts it is the note's stable interval index. For word
indicator particles the slot is the ordinal within each trigger, and birth is
the active sampling-grid frame. If you change FPS or temporal sample count, use
ordinal offsets rather than frame-addressed overrides unless you update the
authored birth keys. Visualisers use their sample traversal stamp order; snow
uses its stable simulation slot; atlas fire uses jet indices or particle
births, depending on the method.

This is opt-in. Procedural rain, fog, fluid and volumetric fire do not stamp
image sprites. Scene hooks can use `framerudiments.sprite_animation.SpriteSheet`
directly with the provided frame context. For direct calls to animated
`FireRenderer.render` or `WeatherRenderer.render`, pass the appropriate
musical beat as `beat=` (also accepted by `FireRenderer.burn`); the compositor provides it automatically.

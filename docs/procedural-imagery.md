# Procedural imagery: fractals and cellular automata

A `procedural_field` effect graph node generates pixels from its canvas
reference and resolved controls. The existing Julia, Mandelbrot/Multibrot,
Tricorn, Burning Ship, Celtic, Buffalo and Newton presets are unchanged.
The older `cellular` selector still means cellular (Voronoi-style distance)
noise, **not** a cellular automaton.

[Procedural imagery gallery](https://kieransimkin.github.io/FrameRudiments/procedural-imagery/)
(available when a release containing this feature deploys to Pages).

## New fractals

| Field type | Construction |
| --- | --- |
| `perpendicular_ship` | Power of the orbit with an absolute real component and negated imaginary component. |
| `celtic_mandelbar` | Conjugate before the power and fold the resulting real component. |
| `heart` | Fold the imaginary component before the power. |
| `sierpinski_triangle` | Recursively retain the three corner triangles. |
| `sierpinski_carpet` | Recursively cut the centre tile of a 3×3 grid. |
| `cantor_dust` | Take the Cartesian product of two finite ternary Cantor sets. |

The first three use the usual escape-time settings from the
[fractal library](fractal-library.md). The last three are finite geometric
masks controlled by `field_fractal_depth` (1–12, default 6), zoom, centre,
rotation and orbit controls. They work as alpha mattes or palette surfaces.
Depth describes recursion, not an escape iteration limit. Use a lower depth
when fine holes would be smaller than a pixel at delivery resolution.

## Cellular automata

| Field type | Dimensions | Controls and rules |
| --- | ---: | --- |
| `ca_elementary` | 1 | Set `field_ca_elementary_rule` to any Wolfram rule 0–255. The image is a scrolling space–time diagram, newest generation at the bottom. |
| `ca_life` | 2 | Conway B3/S23. |
| `ca_highlife` | 2 | HighLife B36/S23. |
| `ca_seeds` | 2 | Seeds B2/S; live cells do not survive. |
| `ca_brians_brain` | 2 | Off, firing and refractory; two firing neighbours trigger a new cell. |
| `ca_cyclic` | 2 | Advance to the next of 3–16 states if at least `field_ca_threshold` neighbours are in that state. |
| `ca_life_3d` | 3 | Binary volumetric B5/S45. |
| `ca_crystal_3d` | 3 | A second volumetric preset, B4/S345. |

Shape and simulation are separate from render resolution. Set
`field_ca_width`, `field_ca_height` and, for 3D, `field_ca_depth`. For 1D,
height is the number of history rows. Without explicit `field_scale`, the
lattice fills the canvas; otherwise the scale is its footprint in pixels.
Cells use nearest-neighbour sampling. A 3D lattice has neighbours across
all three axes and can be shown as an oblique depth-shaded projection,
a density projection, or a Z slice (`field_ca_view`: `oblique`,
`density`, `slice`; `field_ca_slice`: 0–1). These are flat frames for
compositing, not exported meshes or a perspective 3D camera.

Use `field_seed` and `field_ca_seed_mode` (`single`, `random`, `cluster`
or `auto`). Auto is a single centre cell in 1D, and a seeded central
cluster in 2D/3D. Density applies only to seeded random/cluster grids.
Boundaries can be `fixed` or `wrap`; 2D/3D can use a full `moore`
neighbourhood or an `orthogonal` one. On the five binary life-like
presets, use `field_ca_birth_mask` and `field_ca_survival_mask` to
override their rule: bit *n* allows a count of *n*. For example, B3/S23
is 8 and 12. The special value -1 keeps the chosen preset's rule.
Counts beyond the selected neighbourhood are rejected.

### Timing and example

`field_ca_generation` is an integer snapshot in 0–512. Author it directly
for a still, or bind it through `effect_graph_controls` to native
DanceRudiments motion. A rising range advances the lattice; when the motion
returns to its start the same generation returns byte for byte. There is no
frame-history dependency, invented BPM or shift to the song, lyric or cue
clock. Changing a seed or rule chooses a different simulation, rather than
mutating earlier frames. Each render is subject to the existing pixel/work
budget and the additional 524,288-cell limit.

Insert these fields into the project's `effect_graph` and
`effect_graph_controls`:

```json
{
  "effect_graph": {
    "nodes": [
      {"id": "frame", "type": "source"},
      {"id": "cells", "type": "procedural_field", "inputs": ["frame"],
       "field_type": "ca_life_3d", "field_output": "color",
       "field_ca_width": 48, "field_ca_height": 32, "field_ca_depth": 20,
       "field_ca_generation": 8, "field_ca_view": "oblique", "field_seed": 7}
    ],
    "output": "cells"
  },
  "effect_graph_controls": [
    {"id": "generation", "node": "cells", "property": "field_ca_generation",
     "motion": {"kind": "named", "pattern": "akwf_round_saw"},
     "axis": "x", "range": [0, 36]}
  ]
}
```

To reproduce the silent CI previews with the effect-graph NumPy extra,
a font and FFmpeg:

```sh
python integration/build_procedural_imagery_gallery.py \
  --output procedural-imagery --font /path/to/font.ttf
```

## Drawn fractals and additional automata

The gallery also compares a fern, a dragon, a snowflake and a cross:

| Field type | Construction |
| --- | --- |
| `barnsley_fern` | Four weighted affine transforms, with a seeded point sequence. Depth 1–8 controls how many points are drawn. |
| `dragon_curve` | Heighway paper-folding curve, depth 1–12. |
| `koch_snowflake` | A filled polygon built from three outward recursive Koch edges, depth 1–7. |
| `vicsek` | Keep the five cross-shaped subcells of each 3×3 cell, depth 1–12. |

The fern, curve and snowflake draw into a bounded logical mask
(`field_fractal_raster_size`, 128–1024 pixels square). The fern and curve
also expose `field_fractal_stroke` (1–8 mask pixels); `field_seed` changes
the fern's sample sequence without changing its maps. Those three masks
are sampled bilinearly, so zooming past the logical mask can reveal its
finite resolution. The Vicsek field is evaluated directly at output
sample positions. All four use the same camera, palette and matte controls.

| Field type | Dimensions | Update rule |
| --- | ---: | --- |
| `ca_totalistic` | 1 | Three-state, radius-one. `field_ca_totalistic_rule` is a base-3 code in 0–2186. Digit *s* sets the next state when the three input cells sum to *s*. |
| `ca_reversible` | 1 | Apply the chosen elementary rule to the current row, then XOR with the previous row. The row before the seed is zero, and reversing from a pair recovers the prior row exactly. |
| `ca_wireworld` | 2 | Empty, head, tail and conductor. Conductor becomes a head with one or two neighbouring heads. Built-in rectangular circuits use `field_seed` to place initial pulses. |
| `ca_excitable` | 2 | Greenberg–Hastings-style waves: neighbouring excited cells trigger a pulse; states then run through a refractory period. |
| `ca_excitable_3d` | 3 | The same transition operates through the depth axis, not separate 2D slices. |
| `ca_generations_3d` | 3 | B5/S45 by default with configurable refractory states. Seed cells start live; only state 1 contributes to neighbour counts. Overrides use the existing birth and survival masks. |

The excitable modes use `field_ca_states` and `field_ca_threshold`;
the maximum valid threshold is the selected neighbourhood size (up to
26 in 3D). The 3D views preserve refractory-state shading. Wireworld
uses the circuit seed instead of the random/cluster seeding controls.

Background: [Barnsley and Demko, *Iterated function systems and the global construction of fractals*](https://doi.org/10.1098/rspa.1985.0057);
[Wolfram, implementation of totalistic cellular automata](https://www.wolframscience.com/nks/notes-3-2--implementation-of-totalistic-cellular-automata/).

## Folded curves, recursive trees and moving automata

| Field type | Construction |
| --- | --- |
| `levy_c` | Replace each segment with two perpendicular segments, producing the Lévy C curve (depth 1–12). |
| `hilbert_curve` | A continuous path through every cell of a square lattice, with no diagonal jumps (depth 1–8). |
| `pythagoras_tree` | Recursively branch two child squares over a right triangle, using `field_fractal_branch_angle` (20–70°, default 45°; depth 1–11). |
| `h_tree` | Repeat an H-shaped branching network from its four outer tips (depth 1–7). |

All four use the bounded logical mask and can feed the same palette or
alpha-matte pipelines. The three stroked curves/networks use
`field_fractal_stroke`; the Pythagoras tree renders filled squares and
can animate its branch angle independently of camera zoom or rotation.

| Field type | Dimensions | Update rule |
| --- | ---: | --- |
| `ca_radius_two` | 1 | Configurable five-cell rule. Bit *n* of `field_ca_radius_two_rule` (0–4294967295) is the output for five-bit neighbourhood *n*, leftmost cell the most-significant input bit. The default is odd parity. |
| `ca_margolus` | 2 | Alternating 2×2 partitions. Turn blocks with one or three live cells clockwise. Conserves population and reverses with the opposite turn in reverse partition order. Requires even width and height. |
| `ca_immigration` | 2 | Two species using Life B3/S23 occupancy. A birth takes the local majority of live neighbours; a survivor keeps its species. |
| `ca_langton_ant` | 2 | One agent turns, flips the current cell and moves. Its starting heading is `field_seed % 4`; a simulation step off a fixed boundary ends the walk. `field_ca_ant_speed` (1–128, default 32) gives the ant steps per selected generation. |
| `ca_immigration_3d` | 3 | Two-species occupancy in an actual 3D lattice, default B5/S45, with the same majority rule. |
| `ca_parity_3d` | 3 | Odd parity of live neighbours; try one seed cell and the orthogonal stencil for a volumetric XOR pattern. |

Immigration supports custom birth and survival masks; even-count ties go
to species 1. Margolus uses its own 2×2 blocks rather than a Moore or
orthogonal neighbour stencil. With fixed boundaries its shifted partition
leaves the outer rim untouched. Langton's ant is an agent-based lattice
variant, not a synchronous neighbour stencil. It honours fixed or wrapped
boundaries but has its own single-agent initialization.

Background: [Margolus, *Physics-like models of computation*](https://doi.org/10.1016/0167-2789(84)90252-5).

## Orbit densities, polygon lattices and transport

| Field type | Construction |
| --- | --- |
| `buddhabrot` | Deterministic sampling of escaping Mandelbrot orbits; every retained visit contributes to a logarithmically toned histogram. |
| `anti_buddhabrot` | Instead accumulates samples that did not escape before the finite iteration cap. These are not a proof of membership in the Mandelbrot set. |
| `sierpinski_pentagon` | Five recursive corner copies of a regular pentagon, scale (3 − √5)/2. |
| `hexaflake` | Six outer hexagons and one centre copy at one-third scale, recursively. |

All four use the existing logical raster, camera and palette controls.
For orbit density, `field_seed` selects the sample sequence and
`field_fractal_depth` (1–8) jointly increases the number of samples and
the orbit cap. Tone mapping normalizes the positive histogram to its
99.5th percentile; a mask is not a quantitative plot of escape speed.
For the polygon lattices, depth is the recursion level (1–6).

| Field type | Dimensions | Update rule |
| --- | ---: | --- |
| `ca_traffic` | 1 | A Nagel–Schreckenberg-style lane. Cars accelerate, keep clear of the car ahead, may brake, then move simultaneously. The history is shaded by speed. `field_ca_traffic_limit` is 1–12 cells per step and `field_ca_traffic_braking` is a probability. Use random seeding with wrap for stop-and-go waves; fixed boundaries allow cars to leave the right edge. |
| `ca_toom` | 2 | Toom's north–east–centre majority rule; a deliberately asymmetric stencil. |
| `ca_forest_fire` | 2 | Empty, tree and burning states. Trees ignite from neighbours or lightning, burning trees clear, and empty cells can regrow. |
| `ca_forest_fire_3d` | 3 | The same rule spreads between depth planes as well as within them. |
| `ca_majority_3d` | 3 | A strict majority of a voxel and its selected neighbours. Use the initial seed density to control whether a cluster tends to erode or coalesce. |

Forest-fire variants start with one ignited seeded tree when a tree is
available. `field_ca_fire_growth` and `field_ca_fire_lightning` are
independent probabilities per cell and generation. Like traffic braking,
they use a fresh deterministic random stream from the authored seed on
every seek; they do not affect existing deterministic modes. These are
visual simulation presets, not calibrated models of traffic or wildfires.

Background: [Nagel and Schreckenberg, *A cellular automaton model for freeway traffic*](https://doi.org/10.1051/jp1:1992277);
[Drossel and Schwabl, *Self-organized critical forest-fire model*](https://doi.org/10.1103/PhysRevLett.69.1629).

## Voxel fractals and reaction fields

These fractal modes evaluate actual 3D volumes. The compositor then
samples an oblique depth-shaded view, density projection or Z slice
(`field_volume_view`; `field_volume_slice` selects 0–1).

| Field type | Construction and controls |
| --- | --- |
| `menger_sponge` | Recursively remove any subcube with two or three middle ternary coordinates; `field_volume_detail` 1–6. |
| `sierpinski_tetrahedron` | Recursively keep the four corners of a tetrahedron using barycentric membership; `field_volume_detail` 1–6. |
| `mandelbulb` | Bounded spherical-power iteration at the 3D sample positions; `field_volume_power` 2–8 and `field_volume_iterations` 4–64. |
| `quaternion_julia` | Quaternion quadratic escape field, sampled on a 3D section of its 4D domain. Set `field_volume_julia_section` for the fixed real coordinate, `field_julia_c` for the real and i terms of the constant, and `field_volume_julia_j` / `field_volume_julia_k` for its other terms. |

`field_volume_size` sets the cube's logical resolution (16–96 cells per
axis), not the final render size. Use the existing fractal pan, zoom and
rotation to position the finished projection in the frame; they do not
rotate a virtual 3D camera. Changing the Z slice on the same volume is
cheap. Animating the quaternion section changes the volume itself.

| Field type | Dimensions | Update rule |
| --- | ---: | --- |
| `ca_larger_than_life` | 2 | Count a square neighbourhood excluding the cell itself. `field_ca_radius` 2–6 and inclusive birth and survival intervals are configurable. Defaults: radius 2, B7–8/S5–9. |
| `ca_brians_brain_3d` | 3 | Off, firing and refractory cells. Exactly two firing neighbours activate an off cell, including neighbours on adjacent slices. |
| `ca_reaction_diffusion` | 2 | Gray–Scott-style continuous concentrations updated on a discrete lattice; palette input comes from the second concentration. |
| `ca_reaction_diffusion_3d` | 3 | The same reaction with a six-neighbour diffusion stencil that includes adjacent slices. |

Reaction–diffusion is a continuous-state lattice, not a binary automaton.
Use `field_ca_feed`, `field_ca_kill` and the two diffusion coefficients
`field_ca_diffusion_u` / `field_ca_diffusion_v`. Set `field_ca_reaction_spots` to seed a repeatable set of discs or spheres instead of the usual lattice seed. Fixed edges use an
external reservoir of (1,0); wrap tiles across each axis. Simulation
steps are bounded, repeatable on seek and independent of audio timing.
The gallery uses synthetic seeds and is not a scientific calibration.
See [Pearson, *Complex Patterns in a Simple System*](https://doi.org/10.1126/science.261.5118.189).

## Folded volumes and a movable voxel camera

| Field type | Construction |
| --- | --- |
| `mandelbox` | Reflect coordinates through box walls, apply the spherical fold, scale, and add the initial position. `field_volume_box_scale` accepts positive or negative signed scale with magnitude 1.1–3.5. When animating it, keep the whole binding range on one side of zero. |
| `julia_bulb` | Use the same spherical-power transform as the bulb with a constant instead of the initial position. The x and y components are `field_julia_c` and the z component is `field_volume_julia_j`. |
| `cantor_dust_3d` | Keep eight recursive corner cubes, rejecting a sample whenever any ternary coordinate lies in the middle band. |
| `vicsek_sponge` | Keep eight corner cubes plus the central cube at each subdivision. |

The new `field_volume_azimuth` and `field_volume_elevation` controls rotate
the actual volume before rendering on **all** 3D fractals and cellular
modes. That is separate from `field_fractal_rotation`, which turns the
finished image in its plane. Zero azimuth/elevation use the original
lattice directly. A nonzero rotation uses inverse nearest-neighbour
sampling, a padded bounding lattice and a 4,194,304-cell projection cap;
reduce logical grid resolution if the rotated view exceeds that cap.
Slice and density now operate in the rotated view, and the new
`surface` view uses the closest occupied voxel and the local depth
gradient for lighting. This is orthographic voxel rendering, not a mesh
export or a perspective camera.

| Field type | Dimensions | Update rule |
| --- | ---: | --- |
| `ca_reaction_diffusion_1d` | 1 | Run the two-concentration stencil on a line and retain a scrolling history. The newest state occupies the bottom row. |
| `ca_margolus_3d` | 3 | Alternate two 2×2×2 block partitions and cycle the plane of rotation. Odd-population blocks are turned 90°. Counts are conserved and reverse-order inverse turns undo the steps. All three lattice dimensions must be even. |
| `ca_cyclic_3d` | 3 | Each voxel advances to its next state only when its neighbourhood contains enough voxels in that state. Use the existing state count, threshold and neighbourhood controls. |

Rotation and lighting do not participate in any lattice update, change
the audio clock or require frames to be rendered in order.

## Authored seeds, growth, and additional fractals

Set `field_ca_initial` to a sparse list of exact, zero-based cells. Use
`[x,state]`, `[x,y,state]`, or `[x,y,z,state]` according to lattice
dimension. Coordinates start at the left, top and first depth plane.
Unspecified cells are zero. Omit the property for the original seeded
patterns; an explicit empty list starts from zero everywhere. Entries
must be unique, in-bounds integers, with at most 4,096 cells.

For example, this is a Conway glider inside a 48×32 lattice:

```json
{
  "id": "glider",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "ca_life",
  "field_ca_width": 48,
  "field_ca_height": 32,
  "field_ca_generation": 24,
  "field_ca_initial": [[9,8,1],[10,9,1],[8,10,1],[9,10,1],[10,10,1]]
}
```

States follow the selected mode: binary uses 0 or 1; ternary and
two-species modes use 0–2; Wireworld uses 0–3 (empty, head, tail, wire);
reaction–diffusion uses binary concentration seeds. The exact initial
grid overrides generated cells, not future random events, trail motion
or subsequent generation controls. It is a static authored property:
modulate `field_ca_generation`, not the cell array.

| New fractal | Construction |
| --- | --- |
| `halley` | Root basins for the same polynomial family as Newton, using Halley's second-derivative correction. Shares the `field_newton_*` camera, degree, relaxation and iteration controls. |
| `cross_sponge` | Recurse into the central cube and six face-middle cubes. It differs from the Vicsek corner sponge, which keeps the corners instead of the face arms. |
| `sierpinski_octahedron` | Recurse into six half-scale octahedra at the vertices of the parent. The rotating volume camera and slice, surface and density views are available. |

| New automaton | Update |
| --- | --- |
| `ca_reversible_ternary` | Apply the 3-state totalistic rule, then subtract the preceding row modulo 3. The row before the authored seed is zero. |
| `ca_day_night` | Day & Night, B3678/S34678 with the full 2D Moore neighbourhood. |
| `ca_life_without_death` | Default 2D birth on 3 and no death; custom birth and survival masks are accepted. |
| `ca_growth_3d` | Default volumetric birth on 4 and no death, in the selected 3D neighbourhood; custom masks are accepted. |

The gallery uses exact authored cells for the glider, ternary seed and
2D growth example. It also shows randomly seeded Day & Night and a
3D growth example with a named neighbourhood and explicit birth mask.

## Beat choreography

Add `field_choreography` to any `procedural_field` node. It uses the
project's existing beat grid, including variable-tempo sections and the
original first-beat offset. Nothing is retimed: the source audio, lyrics,
cues and frame clock are unchanged. `clock: "continuous"` (default) keeps
counting across excerpt repeats; `"source"` resets with the repeated audio.

### Animate a fractal orbit and other properties

This fragment completes a Julia orbit every four beats and pushes the camera
in at the start of every beat. Each track has its own period and origin in
beats. `keyframes` are strictly increasing `[phase, value]` pairs spanning
0 to 1. The final key describes the approach to the boundary; the next cycle
begins at phase 0. Use matching endpoint values for a seamless scalar loop,
or `[-1, 1]` for a full turn on a normalized periodic phase/rotation control.

```json
{
  "id": "orbit",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "julia",
  "field_output": "color",
  "field_julia_orbit_radius": 0.24,
  "field_choreography": {
    "clock": "continuous",
    "tracks": [
      {"property": "field_julia_phase", "period_beats": 4,
       "origin_beat": 0, "keyframes": [[0, -1], [1, 1]]},
      {"property": "field_julia_zoom", "period_beats": 1,
       "keyframes": [[0, 1.22], [0.7, 0.94], [1, 1.22]]}
    ]
  }
}
```

Tracks accept up to 32 numeric controls per effect, including opacity, palette
channels, camera coordinates, render parameters and applicable rule settings.
Choose `interpolation: "linear"` (default) or `"step"`. Integer properties
round as with existing graph bindings. Continue to use
`effect_graph_controls` for any independent named DanceRudiment, recorded
axis, peak envelope or frequency-band mapping, including categorical controls
with `choices`. If both target the same property, a motion's `set` replaces
the tracked value (or blends by `weight`); `add`, `multiply`, `min` and
`max` operate on the tracked value. Direct explicit overrides take priority.
All values must still satisfy the field's normal constraints after modulation.

### Advance and inject into an automaton

This Life field starts empty. It takes one generation per eighth-note
subdivision (half a beat), starts over every four beats and receives an
authored glider at beat 0. It can also place a second glider when a pinned
StemLab peak lane crosses a threshold. Replace the example path and checksum
with the actual recording's pin, and `kick_peak` with an axis it exports.

```json
{
  "id": "cells",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "ca_life",
  "field_output": "color",
  "field_ca_initial": [],
  "field_choreography": {
    "automaton": {
      "origin_beat": 0, "step_beats": 0.5, "steps": 8, "mode": "loop",
      "inputs": [
        {"beats": [0], "cells": [[9,8,1], [10,9,1], [8,10,1], [9,10,1], [10,10,1]]},
        {
          "signal": {
            "motion": {"kind": "analysis", "axes": ["kick_peak"], "interpolate": false,
              "file": {"path": "peaks.json",
                       "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}},
            "axis": "level", "threshold": 0.65, "release": -0.4, "cooldown_beats": 0.5
          },
          "cells": [[21,19,1], [22,20,1], [20,21,1], [21,21,1], [22,21,1]]
        }
      ]
    }
  }
}
```

To trigger from DanceRudiments instead, use a motion such as
`{"kind":"named","pattern":"circle","rate":0.5}` with axis `"x"`.
A `beat-envelope` and the `"pulse"` axis are useful for regular subdivisions,
accents and swing. Signals use the particle system's rising-edge scheduler:
`threshold` and lower `release` operate on a normalized −1…1 axis,
`cooldown_beats` suppresses retriggers, `sample_hz` sets scan resolution
(10–120, default 120), and `fire_at_start` controls an initially high signal.
Sampling is offline, not a new beat detector or audio analysis pass.

- `loop` displays generations 0 through `steps - 1`, then returns to its
  original seed. `hold` displays through generation `steps` and stays there.
  The clock owns generation when enabled. Without it, the existing manual
  generation or native generation bindings remain unchanged.
- A hit lands on the first generation boundary at or after the hit; it is
  visible on that boundary and affects subsequent generations. Each beat is
  absolute on the selected clock, not an instruction to stamp again on
  every lattice loop. Use a repeating signal or list more beats for that.
  Inputs before the origin or after a held lattice's final boundary are
  ignored. With a loop, an input landing on a reset belongs to the new cycle.
- `cells` are `[x,state]`, `[x,y,state]` or `[x,y,z,state]`.
  A state of 0 clears a cell; reaction–diffusion instead sets the corresponding
  pair of concentrations. If stamps share a cell and a tick, the later hit
  wins; a tie uses the later listed input. Existing caps still apply, with up
  to 16 input bindings and 4,096 authored cells per node. Motion scanning and
  expanded writes are also bounded across the graph.
- Each frame replays the necessary generations from the seed and its event
  schedule, so reverse-order seeks and independent render chunks agree.
  Modulating a rule or seed selects the simulation using that frame's
  resolved settings; it does not log historical rule edits. Use input stamps
  when the change must persist through later generations of the same cycle.

The gallery's **Beat-locked choreography and timed inputs** clip has an
original synthetic click score, a checksum-pinned synthetic bass peak lane
and a named native motion. The other examples remain silent. This is a
render and synchronization fixture, not evidence of beat extraction accuracy
on a song.

### Swing, recurring accents and section changes

- On a property track, `swing: 0.3333333333` moves the middle keyframe
  from halfway to two-thirds into the traversal (a 2:1 feel). The start and
  end stay on the same beat. `interpolation: "smoothstep"` eases between keys;
  `playback: "ping_pong"` reverses direction every other traversal. In that
  mode the return trip takes another full `period_beats`.
- Track `accents: [1, 0.5, 0, 0.75]` applies a different strength to each
  traversal, measured from the first key's value. A zero accent holds that
  first value for the whole traversal. Use matching strengths across a
  ping-pong turn if you want a completely smooth direction change.
- On an automaton, `swing` delays odd generation boundaries within each
  loop or held sequence. A value of one third with `step_beats: 0.5` puts
  odd generations at two-thirds of the beat. Even boundaries and loop starts
  stay put. Timed inputs quantize to these same swung boundaries.
- `restart` can list absolute `beats`, patterns under `cue_labels`, or both.
  Each match rephases every track and resets the automaton to its seed.
  After a restart, each track or automaton's `origin_beat` is an offset from
  that cue. An input already waiting for a generation in the old section
  cannot spill into the new one.
- Automaton inputs can also use `grid` (the particle beat-grid format:
  `every_beats`, `subdivision`, `phase_beats`, `swing`, `accents`) or
  `cue_labels`. Zero grid accents skip a cell stamp; positive accents enable
  the same authored stamp. Cue label patterns are case-insensitive and accept
  wildcards, such as `"chorus*"`. Both use the project's pinned cue and beat
  sources. `offset_beats` shifts a hit by up to 32 beats either way before
  snapping, for a deliberate pickup or a delayed response.

This score resets at a timed `Drop` cue, starts a fresh seed on that cue,
then injects another cell at each enabled subdivision. Input grid positions
remain on the selected song clock even when the local lattice resets.

```json
{
  "clock": "source",
  "restart": {"cue_labels": ["drop*"]},
  "automaton": {
    "step_beats": 0.5,
    "swing": 0.3333333333,
    "steps": 8,
    "inputs": [
      {"cue_labels": ["drop*"], "cells": [[10, 8, 1], [11, 8, 1], [12, 8, 1]]},
      {"grid": {"every_beats": 1, "subdivision": 2,
                "swing": 0.3333333333, "accents": [0, 1, 0, 0]},
       "cells": [[18, 10, 1]]}
    ]
  }
}
```

Cue decisions use source timestamps before frame rounding. The change is
visible on the first rendered frame at or after the cue. A source-clocked cue
repeats with the audio excerpt; on the continuous clock each occurrence gets
its own position on the unwrapped song grid. The gallery's **Swung
subdivisions, accents and cue restarts** clip demonstrates these differences
with a synthetic audible 2:1 swing and a section reset.

### Give each song section its own look

A field's `sections` can change numeric properties and switch selectors
such as `field_type`, `field_ca_view` or `field_invert` without replacing the
node. For example, blend the palette, camera zoom and contrast into a drop,
switch the fractal formula once the fade is halfway in, then restore the
underlying verse settings.

```json
{
  "field_choreography": {
    "clock": "source",
    "sections": [
      {
        "cue_labels": ["chorus*", "drop*"],
        "until_cue_labels": ["verse*", "breakdown*"],
        "fade_in_beats": 0.5,
        "fade_out_beats": 1,
        "switch_at": 0.5,
        "values": {
          "field_type": "mandelbrot",
          "field_fractal_zoom": 1.4,
          "field_contrast": 1.7
        }
      },
      {
        "beats": [16, 17], "priority": 2,
        "values": {"field_invert": true, "opacity": 0.85}
      }
    ]
  }
}
```

- Each row is active on `[start, end)`. Write `beats: [start, end]` or
  select starting cues with `cue_labels` and end with either
  `duration_beats` or the next `until_cue_labels` match. If no ending cue is
  present, the cue window ends with the current excerpt. Cue-based windows
  are clipped to their occurrence's excerpt. Optional `offset_beats` moves
  their start earlier or later (±32 beats).
- Fades affect **parameters**, not completed images or the audio. Use
  `easing: "smoothstep"` (default) or `"linear"`. If fades overlap, the
  lower of the two fade weights applies. Discrete values switch on while
  the weight reaches `switch_at`, then switch back below it.
- Higher-priority windows blend last. For equal priority, later authored
  rows win. A new hit in the same cue row supersedes its previous window.
  Named palette channels use addresses such as `field_palette.mint.color.r`
  and can fade like any other numeric control.
- Precedence is authored values, beat tracks, section windows, optional
  Performance Score states, native DanceRudiments bindings, then active
  recorded controls. Outside a window, beat tracks and other live
  modulation continue normally.
- Section changes don't restart an automaton's generation clock. Use
  `restart` when a fresh seed is intentional. Rule and family changes still
  replay the selected snapshot with the current settings, not a historical
  log of rule changes; a clocked lattice cannot change dimensionality.

There can be up to 24 section rows per field, 32 properties per row and
4,096 expanded windows across the graph. Like the other choreography
features, section values can be resolved directly for a seek, without
running the preceding video frames. The gallery's **Section changes** clip
uses a deeper click to mark the cue while a Julia palette fades, a root
basin cuts to another formula, and a crystal switches from surface to slice.

### Change the rules without clearing the simulation

Use `field_choreography.automaton.rule_changes` when a cue should change
**how existing cells evolve**, rather than select a newly replayed preset.
For instance, let Life evolve normally, hold whatever pattern actually
exists at the chorus, then resume Conway's rules at the bridge:

```json
{
  "automaton": {
    "step_beats": 0.25, "steps": 64, "mode": "hold",
    "rule_changes": [
      {"cue_labels": ["chorus*"],
       "values": {"field_ca_birth_mask": 0, "field_ca_survival_mask": 511}},
      {"cue_labels": ["bridge*"],
       "values": {"field_ca_birth_mask": null, "field_ca_survival_mask": null}}
    ]
  }
}
```

This example assumes a 2D Moore neighborhood. The survival mask allows
any of its nine possible counts; the birth mask disallows all births.
`null` releases an override back to the node's ordinary rule value, not
back to its starting cells. The same facility can change a Wolfram rule
number, spawn or burn probabilities, or Gray–Scott feed and diffusion rates
while the simulation is in progress.

- A rule change uses the same triggers as cell inputs: explicit `beats`,
  `cue_labels`, a beat `grid`, or a native `signal` from saved peaks,
  spectral analysis or DanceRudiments. `offset_beats` schedules a lead or
  delay. Triggers snap to the next generation boundary, including swing.
- The cells already visible at generation *n* are kept. The new rule
  governs *n* → *n+1*, after any cell stamps at generation *n*. Later
  hits take precedence for a property on the same generation; exact
  ties follow authoring order. Each rule edit holds until another edit
  changes it or the lattice resets.
- Cue restarts and lattice loops reset both the seed and rule overrides.
  A held sequence retains its last snapshot. Dropping an edit into the
  last held generation cannot change that snapshot, because there is no
  next generation.
- The field manifest lists `timed_rule_settings` for each automaton.
  Supported controls cover elementary, reversible, totalistic and
  radius-two rules; Life-like masks and Larger-than-Life ranges;
  excitable/cyclic thresholds; forest growth and lightning; traffic
  braking; and Gray–Scott rates. Boundary and neighborhood changes are
  available where the algorithm supports them. Dimensions, seed, number
  of states and the algorithm family are not rule edits; they would
  change the interpretation of existing cells.
- The renderer replays the same seed, randomness, cell stamps and rule
  schedule when you seek. Direct motion or section changes to a *base*
  rule still choose the base for that frame's simulation; use timed edits
  when the prior generations must retain their prior rules. Up to 24 rule
  bindings per field and 32,768 expanded rule writes per graph are allowed.

The gallery shows a Rule 90 history taking on Rule 110, a Life pattern
holding and resuming, and a 3D reaction field changing its kinetics, all
on the same audible cue. It uses synthetic audio and does not modify the
song clock or time-stretch the soundtrack.

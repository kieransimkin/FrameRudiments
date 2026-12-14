# Compositable fractal library

For the six additional fractal families and 1D–3D cellular automata, see
[Procedural imagery](procedural-imagery.md).

FrameRudiments 0.4.18 provides seven deterministic fractal families through the
existing `procedural_field` effect-graph node. They are ordinary generated RGBA
surfaces, so the same graph can use them as visible layers, mattes, transition
masks, textures or vector-potential inputs. They own no clock or random state.

![Actual FrameRudiments output from all seven fractal families](media/fractal-library.png)

Actual compositor output from Julia, Mandelbrot/Multibrot, Tricorn, Burning
Ship, Celtic, Buffalo and Newton configurations. The shared five-stop palette
and all inputs are synthetic; no private media or model-generated art is used.

[Play the silent two-second seven-family native-motion demonstration](media/fractal-library-motion.mp4)
([transcript and accessibility description](media/fractal-library-motion-transcript.md)).
All panels use FrameRudiments compositors and released DanceRudiments named
motions. The first and next-loop frames are byte-identical.

## Families

| `field_type` | Equation/character | Specific controls |
| --- | --- | --- |
| `julia` | `z <- z^p + c`; moving constant | Existing `field_julia_*` controls |
| `mandelbrot` | `z <- z^p + c`; includes Multibrot powers 2–8 | `field_fractal_*` |
| `tricorn` | Conjugated escape-time orbit | `field_fractal_*` |
| `burning_ship` | Absolute real/imaginary orbit before the power | `field_fractal_*` |
| `celtic` | Absolute powered real component | `field_fractal_*` |
| `buffalo` | Absolute powered real and imaginary components | `field_fractal_*` |
| `newton` | Root basins for `z^degree = phase` | `field_newton_*` |

All families share `field_output`, coverage, contrast/bias/gamma/invert,
multi-point `field_palette`, colour space and interpolation controls. Julia's
0.4.17 properties and public `julia_escape_field()` API remain unchanged.

## Escape-time configuration

```json
{
  "id": "fractal",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "burning_ship",
  "field_output": "color",
  "field_scale": [320, 320],
  "field_fractal_center": [-0.05, -0.08],
  "field_fractal_orbit_radius": 0.12,
  "field_fractal_iterations": 112,
  "field_fractal_power": 2,
  "field_palette": [
    {"id": "ink", "position": 0.0, "color": "#030712"},
    {"id": "violet", "position": 0.28, "color": "#6d28d9"},
    {"id": "cyan", "position": 0.57, "color": "#06b6d4"},
    {"id": "amber", "position": 0.81, "color": "#f59e0b"},
    {"id": "paper", "position": 1.0, "color": "#fff7ed"}
  ],
  "field_color_space": "oklab",
  "field_interpolation": "smoothstep"
}
```

The complete runnable example is
[`examples/effect-graph-fractal-library.json`](../examples/effect-graph-fractal-library.json).
Use `field_newton_degree` (3–8), `field_newton_tolerance` and
`field_newton_relaxation` for the Newton family. Public callers can request raw
normalized scalar fields with `escape_time_field()` and
`newton_fractal_field()` without allocating an image.

## Native DanceRudiments modulation

DanceRudiments recordings store finite components in the fixed `[-1,1]` range.
FrameRudiments revalidates sampled values and maps them into the authored target
range. It does not silently clip or independently wrap a recorded motion.

The `phase` and `rotation` properties below give that fixed range a precise
periodic meaning: `radians = pi * normalized_value`, with `+1` canonicalized to
`-1`. Consequently `-1` and `+1` are byte-identical endpoints of one complete
`2*pi` turn.

| Family | Periodic controls | Other useful motion controls |
| --- | --- | --- |
| Julia | `field_julia_phase`, `field_julia_rotation` | constant x/y, orbit radius, zoom, iterations, radius, power |
| Escape-time library | `field_fractal_phase`, `field_fractal_rotation` | centre x/y, orbit radius, zoom, iterations, radius, power |
| Newton | `field_newton_phase`, `field_newton_rotation` | centre x/y, zoom, iterations, degree, tolerance, relaxation |

Discrete integer controls round after DanceRudiments mapping. The authored
`field_type` is also a discrete effect-graph control, allowing family changes at
sample boundaries when a project intentionally targets it.

## Execution contract

Rendering is deterministic, tiled CPU work. Escape-time work is budgeted per
iteration; Newton work is charged twice per iteration for function and
derivative convergence. Gradient/curl vector outputs add their usual scalar
evaluations. Strict GPU mode rejects this CPU node; `auto` records the existing
whole-node fallback. This release makes no GPU or real-time performance claim.

## Reproduce the media

```powershell
python integration\build_fractal_library_visuals.py out\fractal-library `
  --font C:\Windows\Fonts\arial.ttf `
  --ffmpeg C:\path\to\ffmpeg.exe
```

The builder retains `evidence.json` with project and media hashes, version,
family inventory, endpoint equality and the exact FFmpeg command. The preview
uses 15 fps to keep documentation generation bounded; production delivery
retains the owning project's frame rate.

## Orbit traps

An orbit trap colours or masks a pixel by how close its successive complex
values come to a shape. It adds interior detail to familiar fractals rather
than substituting a new recurrence. The same controls work with Julia,
Mandelbrot and the other planar escape families, and with Newton and Halley.
They do not currently apply to voxel, recursive-mask or Buddhabrot renderers.
The compositor tracks a single closest distance per pixel, plus the hit
index only when needed. It does not store the full orbit.

| Control | What it does |
| --- | --- |
| `field_trap_shape` | `none` (default), `point`, `line`, `cross`, `circle`, `box`, `diamond`, `segment`, or `spiral`. Box and diamond are outlines. |
| `field_trap_center` | A two-component centre in complex coordinates; animate components through `field_trap_center.x` and `.y`. |
| `field_trap_rotation` | One full turn across −1…1, with matching endpoints. Point and circle are rotation-invariant. |
| `field_trap_radius` | Circle/box/diamond size, segment half-length, or radial pitch of a spiral. The spiral uses a wrapped radial distance, not the exact nearest Euclidean point on the curve. |
| `field_trap_width` | Falloff length in complex coordinates. Narrow values draw fine threads; broad values preserve more orbit detail. |
| `field_trap_detail` | `distance` for a smooth falloff, `bands` for contours, or `hit_time` to favour earlier visits. `field_trap_bands` sets contour frequency per falloff width. |
| `field_trap_region` | `all`, `resolved`, or `unresolved`. “Resolved” means escaped for an escape-time field and converged to a root for a root basin. |
| `field_trap_combine` | `mix` interpolates with the normal fractal; `max` keeps the stronger contribution; `add` adds highlights and clips to 1. All use `field_trap_mix` (0…1). |

The first observation is made **after** the first recurrence; the common
zero seed in Mandelbrot does not flood a trap at the origin. Terminating
escapes and converged root samples are included; invalid poles are not.
Equal minima keep their earliest hit. Trap intensity then passes through
the ordinary field palette, alpha, vector and grading paths. A disabled
trap or a mix of zero takes the original render path.

For a Julia ring that breathes once every two beats, insert a node such as:

```json
{
  "id": "orbits",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "julia",
  "field_output": "color",
  "field_scale": [60, 60],
  "field_julia_c": [-0.76, 0.16],
  "field_trap_shape": "circle",
  "field_trap_center": [0.22, 0.1],
  "field_trap_detail": "bands",
  "field_trap_bands": 2,
  "field_trap_width": 0.21,
  "field_choreography": {
    "tracks": [
      {
        "property": "field_trap_radius",
        "period_beats": 2,
        "interpolation": "smoothstep",
        "keyframes": [[0, 0.28], [0.5, 0.7], [1, 0.28]]
      }
    ]
  }
}
```

Use the usual `effect_graph_controls` to drive trap properties with native
DanceRudiments or pinned analysis. Categorical shape/region lookups accept
`choices` and can also cut on cues. The project beat grid remains the only
timing reference. Trap work is charged per recurrence to the existing
deterministic field budget; lower the iteration count, preview resolution,
or complexity of the trap when using very large vector fields or UHD output.

The gallery's *Eight musical orbit traps* example shows all shapes with
synthetic clicks at 120 BPM. For the general technique, see the
[Ultra Fractal orbit-trap documentation](https://www.ultrafractal.com/help/coloring/standard/orbittraps.html);
FrameRudiments uses its own scalar implementation.

## Rational and memory-bearing planar maps

These eight presets extend the planar renderer. Each formula has a
**parameter plane** (the pixel supplies a parameter) and a **Julia plane**
(the pixel supplies the initial value of the orbit).

| Formula | Parameter preset | Julia preset | What makes it different |
|---|---|---|---|
| Magnet I | `magnet_i` | `magnet_i_julia` | A squared rational map. It distinguishes escape from arrival at the fixed point near 1. |
| Magnet II | `magnet_ii` | `magnet_ii_julia` | A higher-order rational map with different basin boundaries and poles. |
| Phoenix | `phoenix` | `phoenix_julia` | Adds a contribution from the previous iterate, `z[n+1] = z[n]^power + c + p*z[n-1]`. |
| Spider | `spider` | `spider_julia` | Updates the coefficient as well as the orbit: `z' = z^power + c`, then `c' = memory*c + z'`. |

All eight use the shared `field_fractal_*` camera, iteration limit and
escape radius. For the Julia variants, `field_map_constant` is the constant
(or Spider's *initial* coefficient) and `field_fractal_center` pans the
view separately. The phase and orbit radius pan a parameter plane or orbit
the coefficient in a Julia plane. Each frame resolves these settings on
the song's existing clock. Orbit traps, palettes, alpha mattes and vector
output are supported on all eight. A trap's `resolved` region includes
Magnet escape, a terminating pole, or a detected arrival near 1; a pole
itself supplies no finite sample for the trap.

- **Magnet:** `field_magnet_color: "split"` uses the lower half of the
  palette for escapes/poles and the upper half for arrivals near 1. Use
  `"escape"` or `"convergence"` to isolate either region.
  `field_magnet_tolerance` controls nearness to 1. The code distinguishes
  true numerical poles from the removable cancellation at `c=0,z=1`.
  These are finite-iteration classifications, not mathematical proofs that
  an orbit must escape or converge. The Magnet maps have fixed exponents.
- **Phoenix:** `field_phoenix_feedback` is the real/imaginary pair for
  `p`. Animate `.x` or `.y` separately. A zero pair removes memory;
  with matching viewport and coefficient the Phoenix Julia recurrence
  then gives the ordinary Julia result. The stored previous value starts
  at zero for each pixel and never carries between video frames.
- **Spider:** `field_spider_memory` controls how much coefficient carries
  into the next iteration. The classic settings are exponent 2 and memory
  0.5. In the parameter view, both initial `z` and `c` come from the
  pixel; in the Julia-style variant only initial `z` does.

For example, use Phoenix memory and a segment trap to keep the fine
branches visible while the coefficient slowly shifts:

```json
{
  "id": "phoenix",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "phoenix_julia",
  "field_output": "color",
  "field_scale": [87, 87],
  "field_map_constant": [0.56667, 0],
  "field_phoenix_feedback": [-0.5, 0],
  "field_fractal_rotation": 0.5,
  "field_trap_shape": "segment",
  "field_trap_center": [0.31, -0.21],
  "field_trap_radius": 0.38,
  "field_trap_mix": 0.55,
  "field_choreography": {
    "tracks": [
      {"property": "field_map_constant.x", "period_beats": 2,
       "interpolation": "smoothstep", "keyframes": [[0, 0.505], [0.5, 0.585], [1, 0.505]]}
    ]
  }
}
```

The *Eight rational and memory-bearing fractal views* gallery clip compares
both planes, driven by a synthetic click score. Reference formulas:
[Fractint's Magnet and Spider code](https://user.xmission.com/~legalize/fractals/fractint-xref/6864.html)
and [Ultra Fractal's Phoenix reference](https://www.ultrafractal.com/formulas/reference/Standard/Standard_PhoenixMandel.html).
FrameRudiments uses its own tiled implementation and colour mapping.

## Folded bulbs, quaternion parameters and 3D lattices

The volume renderer now has six additional fields:

| Field | What it generates |
| --- | --- |
| `quaternion_mandelbrot` | A 3D section of the quaternion parameter set for `q ← q² + c`. The sampled axes vary real, *i* and *j*; `field_volume_julia_section` holds the parameter's *k* component fixed. This is distinct from the existing `quaternion_julia`, which slices the starting orbit values. |
| `burning_bulb` | A folded Mandelbulb. Each iteration takes the absolute value of all three spatial components before the usual spherical power, giving sharper ridges and asymmetric structures. |
| `burning_julia_bulb` | The same fold with a fixed orbit constant. `field_julia_c` supplies the first two components (the default here is `[-0.68, 0.12]`) and `field_volume_julia_j` supplies the third. |
| `gyroid_lattice` | A voxel band around the gyroid's periodic nodal approximation, with winding channels. |
| `schwarz_p_lattice` | A primitive Schwarz surface approximation with square-aligned passages. |
| `schwarz_d_lattice` | A diamond Schwarz surface approximation, with a distinct network of angled passages. |

The folded bulbs use `field_volume_power` and `field_volume_iterations`.
The three lattices are **finite bands of periodic nodal surfaces**, not
escape-time fractals. Set `field_volume_lattice_frequency` to control the
number of repeats across the cube, `field_volume_lattice_thickness` for the
width of the band, and `field_volume_lattice_phase` to move it. Optional
`field_volume_lattice_octaves` (1–4) and `field_volume_lattice_gain` add
smaller harmonics, departing deliberately from the base minimal-surface
approximation. The phase is a normalized turn with joining −1 and 1 endpoints.

### Sweep a plane or a thick slab

Use `field_volume_view: "slice"` for a volume, or `field_ca_view: "slice"`
for a 3D cellular automaton. Set `field_volume_slice` or `field_ca_slice` to
place the section along the viewing direction (0 to 1). Yaw and pitch use
`field_volume_azimuth` and `field_volume_elevation`.

- `field_volume_section_mode: "nearest"` is the existing discrete
  slice and remains the default.
- `"linear"` samples a trilinear plane. Small depth changes no longer have
  to jump a full voxel. `field_volume_section_roll` banks the plane.
- `"slab_mean"` blends several planes for a soft, translucent-looking
  result. `"slab_max"` keeps the strongest value on each sampled line, so
  sparse cells remain visible. `field_volume_slab_thickness` gives the
  fraction of padded view depth to sample; `field_volume_slab_samples`
  controls the number of samples (1–17). A zero-thickness or one-sample
  slab reduces to a linear plane. Samples beyond the volume contribute zero.

For a tilted Gyroid section that moves in and out every two beats:

```json
{
  "id": "lattice",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "gyroid_lattice",
  "field_output": "color",
  "field_volume_view": "slice",
  "field_volume_section_mode": "slab_mean",
  "field_volume_azimuth": 32,
  "field_volume_elevation": 19,
  "field_volume_slab_thickness": 0.18,
  "field_choreography": {
    "tracks": [
      {"property": "field_volume_slice", "period_beats": 2,
       "interpolation": "smoothstep", "keyframes": [[0, 0.24], [0.5, 0.71], [1, 0.24]]}
    ]
  }
}
```

These remain orthographic scalar renders, not exported meshes or perspective
shots. Density, oblique and lit-surface modes are unchanged. Animated
sections, lattice parameters and view angles reuse the ordinary beat, cue and
DanceRudiments mappings. Section work is admitted before volume allocation.

References: [Daniel White's Mandelbulb account](https://www.skytopia.com/project/fractal/mandelbulb),
[quaternion parameter and Julia sets](https://www.sciencedirect.com/science/article/pii/S0898122107001447),
and [Gandy et al. on nodal approximations](https://doi.org/10.1016/S0009-2614(00)01418-4).

## Camera flights: pan and zoom

Camera keys can also use absolute `center: [x, y]` coordinates, measured
from the source's top left (0–1). Set `center`, `zoom`, or both; in
absolute-centre mode the two tracks interpolate independently. Use
`center` instead of, not alongside, legacy relative `pan`. RasterMoves
can use this path to [plan the required tiles at each
depth](rastermoves-zoom.md#plan-depth-coverage-from-a-keyframed-camera).


A fractal's camera samples new formula coordinates, rather than enlarging a
previous frame. It works on planar, root-basin, geometric and projected 3D
fields. Pan does not change the Julia constant, a root-basin formula or where
an orbit trap sits in the formula plane. The same camera timeline and native
bindings also work **after any rendered effect** using a
[`viewport_camera` graph node](project-format.md#camera-on-any-rendered-output).

```json
{
  "id": "flight",
  "type": "procedural_field",
  "inputs": ["frame"],
  "field_type": "mandelbrot",
  "field_scale": [65, 65],
  "field_fractal_iterations": 132,
  "field_camera_timeline": {
    "clock": "beat",
    "mode": "hold",
    "keyframes": [
      {"at": 0, "pan": [0, 0], "zoom": 1, "easing": "ease_in"},
      {"at": 2, "pan": [-0.08, 0.12], "zoom": 2.6},
      {"at": 5, "pan": [-0.242, 0.135], "zoom": 24},
      {"at": 8, "pan": [-0.243644, 0.131826], "zoom": 150}
    ]
  }
}
```

- **Time:** `beat` follows the continuous song grid across repeats;
  `source_beat` and `source_seconds` follow the repeating source;
  `output_seconds` uses elapsed output time. No resampling or audio offset
  is introduced. `hold` stops on the final key, `loop` starts the path
  again, and `ping_pong` retraces it. Before the first key the pose holds.
- **Paths:** zoom interpolates geometrically, so 1× to 100× is 10× at the
  linear midpoint. `pan_path: "zoom_weighted"` (default) slows movement
  through formula coordinates as the view magnifies; `"linear"` moves
  in straight coordinate time. Easing can be set globally or per outgoing
  segment: `linear`, `smoothstep`, `ease_in`, `ease_out`, or `step`.
  Between 2 and 256 keys are supported. A missing channel inherits its
  previous value; a channel absent from every key is not driven.
- **Static or musical control:** `field_camera_pan.x/y` are world offsets
  from the existing family centre. `field_camera_zoom` multiplies the
  family zoom. `field_camera_anchor.x/y` chooses the on-screen point in
  field units that zoom holds still; 0 is the field centre.
  `field_camera_drift.x/y` adds a visible nudge of the same size at any
  magnification. All are ordinary graph control targets. Use
  `combine: "multiply"` for a peak-driven zoom accent, or `"add"`
  for native drift. Beat tracks, cue sections, Performance Score and
  finite takes can also control the camera.
- **Limits:** zoom is 1/64× to 1,048,576× at ordinary floating-point
  precision. This is not arbitrary-precision deep-zoom perturbation.
  A 3D field uses the camera on its projected image coordinates; its
  voxel azimuth and elevation remain separate.

Here are two independent graph bindings. Use a real checksum and axis name
from the project's saved peak recording. The analysis `value` axis below
carries the shaped transient rather than the raw recording level.

```json
[
  {
    "node": "flight", "property": "field_camera_drift.y", "axis": "x",
    "motion": {"kind": "named", "pattern": "sway"},
    "range": [-0.05, 0.05], "combine": "add"
  },
  {
    "node": "flight", "property": "field_camera_zoom", "axis": "value",
    "motion": {"kind": "analysis", "axes": ["kick_peak"], "response": "pulse",
               "release_seconds": 0.18,
               "file": {"path": "peaks.json",
                        "sha256": "0000000000000000000000000000000000000000000000000000000000000000"}},
    "range": [1, 1.25], "combine": "multiply"
  }
]
```

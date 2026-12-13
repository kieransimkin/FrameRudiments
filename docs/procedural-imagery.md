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

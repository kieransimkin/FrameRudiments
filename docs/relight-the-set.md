# Relight the Set

Use real camera depth and surface normals to light the geometry in a scene.
Unlike [Club Lens](club-lens.md), which layers a light sweep on a flat image,
the light in this effect responds differently to a facet facing the lamp and a
facet facing away, even if they had identical colours in the original render.
The same lamp can favour near surfaces, far surfaces, or a softly lit rim.

## Example

This is one `layers` entry for a project that already has saved StemLab peaks
and a pinned cue file. Replace the example pin and axis name with the project's.

```json
{
  "id": "set",
  "type": "sonic-visualiser",
  "mode": "relight-the-set",
  "bounds": [0, 0, 384, 216],
  "peaks": [
    {
      "name": "Snare",
      "file": {"path": "analysis.json", "sha256": "<sha256>"},
      "axis": "snare_peak"
    }
  ],
  "relight": {
    "native": {"style": {"geometry": "torus"}},
    "depth_range": [2.7, 4.7],
    "protected": [[0.39, 0.20, 0.61, 0.31]],
    "lights": {
      "near": {"band": "mid", "direction": [-1, 0.2, 0.7], "colour": "#ff905e"},
      "far": {"band": "low", "colour": "#2acbff"},
      "rim": {"peak_lane": "Snare", "band": null, "decay_seconds": 0.18}
    }
  },
  "stage_track": {
    "cues": {
      "Drop": {"transition_seconds": 0.45, "state": {"sweep": 52, "rim": 1.6}}
    }
  }
}
```

Supply the ordinary [Sonic visualiser spectrum and peaks](sonic-visualisers.md)
arguments for saved bands/peaks. A spectral band is silent until a spectrum is
supplied. A `peak_lane` must be a configured track name; it can be an isolated
StemLab stem when its timing and source provenance are supplied. The CI recipe
uses frequency-filtered master bands and peaks, not isolated stems.

- The deep/near weights ease across `depth_range` in camera units.
  The rim weight rises towards grazing surfaces and still depends on the lamp
  direction. Directions are camera-space XYZ vectors (X right, Y up, Z towards
  the viewer). They are normalized; zero is rejected.
- For each lamp, `base` (0–2) sets the light even in silence; `gain` (0–4)
  scales the contribution from `band` (low, mid, high, or null) and
  `peak_lane`. The strongest current peak envelope wins, with
  `decay_seconds` (0.001–3) and the layer's ordinary peak lifetime.
- `stage_track` uses source-time cues, smooth transitions, `near`,
  `far`, `rim` lamp multipliers, and `sweep` to rotate lamp directions
  about camera Y in degrees. It does not accumulate history when rendering.
- Protected normalized rectangles or a pinned grayscale `protect_mask` PNG
  matching the bounds preserve the pre-relight beauty exactly where white.
  Grey is partial protection. Apply titles as later compositor layers if they
  should be drawn separately. The matte does not affect later effects.
- Set `reactive: false` to keep cue sweeps and base lamps but disable musical
  response. To compare with entirely unlit added lamps, set all lamp bases to
  zero as well. The underlying beauty pass already contains the normal scene
  lighting.

## Scene inputs

Choose exactly one mode:

* **Native:** `native.style` reuses the procedural solid renderer's geometry,
  camera and material settings (torus, sphere or terrain) and its actual
  depth-tested raster. This is the pre-fog/pre-glow beauty; both effects must
  remain off within the layer. The mesh is still by default; `native.animate:
  true` evaluates beauty, depth and normals together on elapsed **source**
  time. Timing repeats restart with the same geometry.
* **Pinned EXR still:** replace `native` with `"aov": {"path": "set.exr",
  "sha256": "<sha256>"}`. Use the FrameRudiments
  [AOV schema](colour-aov-m12.md) with Linear-sRGB beauty, optional straight
  alpha, Z and N.X/Y/Z. The input must be exactly the layer's size, with
  camera-space normals and nonnegative depth; depth zero means no surface.
  Existing native-solid and OpenUSD AOV exports use this layout. Relighting
  does not infer cameras or normals from arbitrary videos, alter the input
  beauty, simulate new cast shadows, or import an animated EXR sequence.

Install `framerudiments[materials]` for the native effect or
`framerudiments[colour_aov]` for EXR input. Added light is computed in
scene-linear RGB and clipped only for the display conversion.

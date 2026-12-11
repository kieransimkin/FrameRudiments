# Music-driven rain, fog, snow and fire

FrameRudiments 0.4.51 extends the [wave bindings](water-and-rain.md#wave-modulation)
to rain, fog, snow and fire. Version 1.1.0 adds the seventh fire method,
[`alcohol`](alcohol-fire.md), on the same contract. Up to 32 independent `modulations`
can combine saved StemLab FFT dimensions, peak recordings and native
DanceRudiments motions on the same effect.

![Actual FFT, peak and native-motion rain, fog, snow and fire](media/material-modulation.png)

[Play the actual four-second 60 fps demonstration](media/material-modulation.mp4).
[Text description and panel mapping](media/material-modulation-transcript.md).
Each panel combines all three drivers. The original pulsed 110 Hz and 1800 Hz
test signal uses previously exported, source-hash-verified StemLab analysis.
The video has 240 distinct decoded frames. No artist audio or new model run is
involved. These actual images demonstrate the feature; a generated illustration
would add no implementation evidence.

The fire panel uses the bundled CC0 University of Marburg gas-burner atlas.
Its [source and conversion provenance](../src/framerudiments/fire_assets/marburg/atlas.json)
retains the original 60000/1001 footage rate and explicit 60 fps atlas resample.

## Bind the controls

```json
{
  "id": "rain", "type": "material", "kind": "rain",
  "bounds": [0, 0, 960, 540],
  "modulations": [
    {"id": "bass", "motion": {"kind": "recording", "file": {
       "path": "fft/recordings/fft.json", "sha256": "<actual SHA-256>"}},
     "axis": "band_000", "target": "style.density", "range": [0.08, 0.95],
     "curve": "linear", "smoothing_frames": 3},
    {"id": "peak", "motion": {"kind": "recording", "file": {
       "path": "peaks/recordings/peaks.json", "sha256": "<actual SHA-256>"}},
     "axis": "peak", "target": "style.shutter_seconds", "range": [0.001, 0.025],
     "curve": "linear", "smoothing_frames": 3},
    {"id": "sway", "motion": {"kind": "named", "pattern": "circle", "rate": 0.125},
     "axis": "x", "target": "style.wind", "range": [-12, 12], "smoothing_frames": 3}
  ]
}
```

Use each original dimension name (`band_000`, `peak`, etc.). FFT/peak envelopes
map zero amplitude to -1 and their normalization reference to +1. Use `linear`
to map quiet to the low control value; `absolute` would turn quiet samples up.
Entirely silent axes are neutral zero (the midpoint); omit them when choosing
an intensity driver. Preserve normalization, gain, source hashes, frequency
boundaries and finite bounds. No analysis or beat detection runs during rendering.

## Continuous targets

Every target has the `style.` prefix. All share the existing curves, weight,
combination (`set`, `add`, `multiply`, `min`, `max`), lag and past-frame FIR
smoothing. Relative combinations start from authored renderer defaults and
sampled layer envelopes. Final values must be finite and within their range.

| Kind / method | Renderer targets and ranges |
| --- | --- |
| Rain (`streaks`) | `density` 0–1, `shutter_seconds` 0.001–1/30, `fall_speed` 1–60, `wind` -20–20 |
| Fog | `density` 0–1, `blur` 0–20 CSS pixels, `contrast` 0–4 |
| Snow | `density` 0–1, `particle_size` 0.25–4, `blur` 0–20 CSS pixels, `contrast` 0–4 |
| All fire methods | `flame_height` 0.05–1.5, `glow` 0–2 |
| Fire `footage`, `sprites`, `mantaflow` | Also `warmth` 0–1 |
| Fire `stylized`, `alcohol` | Also `scale` 0.25–8, `turbulence` 0–2 |
| Fire with a fixed three-colour palette, except `alcohol` | Also `palette_vertical` 0–1 |
| All five modulated material kinds, including water | `drive`, `progress`, `opacity` 0–1 each |

`progress` scales material visibility; `opacity` scales the resulting layer
alpha. Fire's authored `style.opacity` remains its material alpha, multiplied
by the layer `opacity`. A binding to `style.opacity` changes that layer factor,
consistent with the wave contract. Fire/fog/snow `drive` multiplies visible
intensity alongside `progress`. Rain and water keep their existing native drive
equations. Ice is unchanged.

Fog density scales alpha. Snow density selects a stable prefix of allocated
particles; particle size scales their published static size attributes, retaining
the shader's point-size cap. Both default to one. The original shader, depth,
wind, inputs, simulated particle count and drive-window history stay intact.
Modulated `drive` does not replace the weather simulation's drive windows.

Fire uses a detached view of continuous appearance settings. Footage and
Mantaflow change flame placement/height using the pinned atlas; stylized fire
changes its existing density field. Sprites, fluid and volume use a bounded,
front-anchored height transform relative to the authored height reference.
Alcohol changes filament height and drift above its fixed authored curve.
Native particle/fluid/volume/atlas clocks and source history stay fixed. These
appearance controls do not alter baked combustion or inject fuel/heat.

Structural settings such as seed, count, grid, simulation Hz, resolution,
viewport, DPR, time offset, fire speed, assets, palettes, colours and vectors
cannot be modulated. Unsupported method-specific targets fail before recording
I/O or GPU allocation. There is no silent backend substitution.

## Clocks, standalone API and evidence

Recordings use original source seconds through excerpts and repeats, retaining
their native finite bounds. Procedural motions keep the source/continuous
repeat-clock choice. Effects render at the same source time; modulation does
not warp audio or add a clock. Rain controls change the exposure-aware field
evaluated at that time; smooth the driver for gradual speed/wind field changes.

Backward seeking and a fresh compositor reproduce the same result. Baseline
settings and simulation history remain unchanged. `rudiment-analysis.jsonl`
retains effective controls and native driver provenance, including cache hits.
`intensity_drive` names layer intensity; weather's existing `drive` still
describes the separate simulated drive-window state. Manifests retain hashes,
GPU identity and cleanup evidence.

Standalone renderers accept the renderer targets as numeric `controls`:

```python
from framerudiments import WeatherRenderer, FireRenderer

snow = WeatherRenderer((960, 540), "snow")
fire = FireRenderer((960, 540), "volume")
try:
    snow_rgba = snow.render(1.25, controls={"density": 0.5, "particle_size": 1.6})
    fire_rgba = fire.render(1.25, controls={"flame_height": 0.8, "glow": 1.2})
finally:
    snow.close()
    fire.close()
```

A project layer supplies native driver sampling and layer controls. Independent
GPU contexts coexist, including volume fire with weather and water.

Reproduce this demo after creating the source-pinned water example:

```sh
python scripts/render_material_modulation_demo.py new-material-demo \
  --analysis-demo previous-water-demo --font /path/to/licensed-font.ttf \
  --ffmpeg /path/to/ffmpeg
```

The helper checks exact audio/recording pins, measures before encoding and
retains active-caller ownership below fifteen minutes. Required native CI
covers continuous controls, all fire methods, original-time excerpts/repeats,
backward seeking, cache parity, coexistence, cleanup and encoded 60 fps frame
reports. Cadence and inspected stills remain separate from attended motion or
listening review and cross-driver pixel equivalence.

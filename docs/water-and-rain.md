# Water, waves and rain

Native `water` and `rain` material layers share FrameRudiments' source clock,
layer caches, masks, animation, effects graph, quality sampling and encoder.
Choose an explicit ocean method and combine it with the existing
[flowing fog](weather.md). No model, network or render-time download is needed.
Install `framerudiments[gpu]`; an actual OpenGL 3.3 context is required. An
unavailable GPU is an error, never a substitute image or CPU appearance.

![Actual native Gerstner, FFT, rain and combined-weather gallery](media/water-weather.png)

[Play the actual four-second, 60 fps synthetic demonstration](media/water-weather.mp4).
Its oscillator and drive envelope are authored test inputs, not analysis of a
song. The gallery and native 4K still are renderer output. Generated concept
art would add no implementation evidence here.

## Research and method selection

| Technique | Useful properties | Cost and limits | Implemented route |
| --- | --- | --- | --- |
| Directional Gerstner waves | Horizontal displacement sharpens crests; directions and phase remain controllable. | A finite set of periodic components; no breaking-wave or shore interaction. | `method: "gerstner"`, ten seeded wave components. Integer spatial modes tile and are filtered below the field Nyquist limit; summed steepness is bounded. |
| Wind spectrum and FFT | Conjugate spectral evolution creates a less regular mixture of deep-water swells. | Periodic patch and bounded grid; increased resolution alone does not create spray or shore physics. | `method: "fft"`, seeded Phillips spectrum and deep-water dispersion; NumPy inverse FFT produces displacement, normals and instantaneous compression whitecaps. |
| Shallow-water / full fluid simulation | Useful for wakes, collisions, shoreline flow and overturning water. | Requires boundary geometry, state reconstruction and substantially different simulation costs. | Research alternative; not claimed by these layers. Bake and pin footage or geometry through an independently qualified route if needed. |
| Fine normals and reflected light | Small wave detail and angle-dependent reflection make moving geometry readable. | A still 2D backplate is not an HDR environment or scene geometry. | Native displaced mesh, normal field, water-IOR Schlick reflectance, bounded GGX highlight, authored water tint and distance extinction. Optional pinned LDR backplate reflection is explicitly approximate. |
| Exposure-aware rain at multiple depths | Streak length, wind, light and depth matter as well as particle count. | These are procedural streaks without measured droplet oscillations, scene depth or physical splash interaction. | Three deterministic depth strata, wind shear, shutter length and local illumination; combine with authored occlusion masks and existing fog. |

Primary sources: [Finch, GPU Gems water models](https://developer.nvidia.com/gpugems/gpugems/part-i-natural-effects/chapter-1-effective-water-simulation-physical-models),
[Tessendorf's ocean course notes](https://jtessen.people.clemson.edu/reports/papers_files/coursenotes2002.pdf),
[Kryachko, displacement and normal detail](https://developer.nvidia.com/gpugems/gpugems2/part-ii-shading-lighting-and-shadows/chapter-18-using-vertex-texture-displacement),
[Garg and Nayar, rain appearance](https://cave.cs.columbia.edu/Statics/publications/pdfs/Garg_TOG06.pdf),
[Hillaire, volumetric rendering](https://sebh.github.io/publications/), and
[Blender's ocean/baking route](https://docs.blender.org/manual/en/latest/modeling/modifiers/physics/ocean.html).
Research checked 5 December 2026. The implementation uses original code for
these mathematical techniques; it does not redistribute the publications,
their example code, imagery or rain database. Realism remains a perceptual
review, separate from passing technical checks.

## Ordinary project layers

```json
{
  "id": "ocean", "type": "material", "kind": "water", "method": "fft",
  "bounds": [0, 0, 3840, 2160],
  "style": {"seed": 17, "grid": 128, "patch_size": 64,
            "amplitude": 0.8, "wind_speed": 12, "wind_direction": 20,
            "choppiness": 0.65, "horizon": 0.42, "camera_height": 3},
  "drive": {"keys": [{"time": 0, "value": 0.35},
                       {"time": 2, "value": 1, "ease": "smoothstep"},
                       {"time": 4, "value": 0.45}]}
}
```

Add a `kind: "rain"` layer above the scene with the same full-frame bounds
and `style: {"seed": 17, "density": 0.65, "shutter_seconds": 0.0083333333,
"fall_speed": 18, "wind": 2, "light_position": [0.3, 0.75]}`. Both default
to normal alpha-over. Apply atmosphere to background/subject branches and
keep readable lyrics above them using the existing routing and graph.
Use ordinary gates and distinct layer combinations for scene changes.

`progress` controls visible alpha. The separate `drive` number or keyframe
envelope controls water displacement/foam and rain density at **original source
seconds**. It changes intensity without rebasing time, changing wave frequency
or integrating a second clock. Obtain musical cues and control samples from
saved StemLab evidence or explicitly authored cues; these renderers do not
detect beats, infer lyrical events or approve timing.

`asset` optionally accepts a normal hash-pinned backplate on a water layer.
Its original surface colour and fine texture can be retained with
`reference_detail`, while the animated native normals refract the registered
detail. `transmission` controls visible translucency; foam and grazing
reflections retain stronger coverage. These are registered 2D optical
approximations, not measured HDRI or reconstructed underwater geometry.
It is verified and retained as an input. Rain rejects this asset. Existing
fire `repeat` and `backend_settings` do not apply to water/rain.

| Setting | Bound / interpretation |
| --- | --- |
| Native canvas | Each side 2–7680; at most 16,777,216 pixels and the actual GPU texture limit. 3840×2160 allocates and shades that exact framebuffer. |
| `grid`, `patch_size` | Field grid 32/64/128/256; periodic patch 16–1024 metres. Field sampling and projected mesh resolution are distinct from output pixels. |
| `amplitude`, `choppiness` | 0–4 m wave scale (expected RMS for FFT); 0–0.95 horizontal chop. The Gerstner total steepness is bounded to avoid looping crests. |
| `wind_speed`, `wind_direction` | 0.1–60 m/s and −360–360 degrees; affect the spectrum or directional wave selection. These are authoring inputs, not weather measurements. |
| `camera_height`, `horizon` | 0.5–30 m; horizon 0.1–0.8 from top of local layer bounds. Match a plate and author an occlusion matte for land. |
| `roughness`, `fog_density` | 0.04–1; 0–0.1 inverse metres. Whitecaps are instantaneous compression, without foam advection/history. |
| Colour / light | `water_colour`, `sky_colour`, `sun_colour`: three 0–1 linear RGB values, or an HTML sRGB colour decoded to linear values with the same gamma approximation as the backplate; `sun_direction`: nonzero vector in −1..1. Output is tone-mapped LDR RGBA. |
| Translucency / detail | `transmission` 0–1 (default 0.55), `reference_detail` 0–1 (default 0.85 when a backplate exists), `refraction` 0–0.05 UV (default 0.006). Preserve the plate's colour/texture deliberately and review a side-by-side comparison. The layer uses straight RGBA; it does not infer submerged objects. |
| Rain | `density` 0–1; `count` 1–8192 (default 3072); shutter 0.001–1/30 s; `fall_speed` 1–60 authored units/s (18 traverses the near field in one second); horizontal `wind` −20–20; normalized `light_position` in 0..1. Streaks are an optical approximation, not falling-body measurements. |
| `seed`, source time | Uint32; direct source sampling 0–86400 s, including fractional quality samples. Random seeks and repeat requests reconstruct the same field on the same runtime. |

Use source-timed intensity changes to serve the scene, not to stretch water
motion into an invented fixed beat grid. Ordinary native temporal sampling
provides distinct subframe states for motion blur. A 60 fps file is not a
real-time throughput claim; measure the selected scene and quality settings.

## Native API, evidence and qualification

```python
from framerudiments import HydroWeatherRenderer

water = HydroWeatherRenderer((3840, 2160), "water", method="fft", seed=17)
try:
    rgba = water.render(1.25, drive=0.8)
finally:
    water.close()
```

![Actual native 3840×2160 FFT water surface; transparent sky](media/water-weather-4k.png)

The renderer retains actual GPU identity, native dimensions, field settings,
shader/source pins, method, input hashes and cleanup. Allocation is checked
before creating large textures; partial construction and repeated close are
covered. Multiple independently owned contexts coexist in the compositor.
The regression suite checks seeded math, conjugate symmetry, original/fractional
time, drive, back-seek, native 4K changes, cache/reference parity and a decoded
30-frame/60fps encode with thirty distinct frames. Native CI is required;
missing GPU/decode dependencies are failures, not skips or synthetic success.

Reproduce the four-second gallery with `scripts/render_hydro_weather_demo.py
OUTPUT --font FONT.ttf --ffmpeg FFMPEG`. Its bounded preflight records cost
before encoding and keeps a sub-15-minute job in the active caller. Inspect
the final encoded motion at normal speed. Cross-driver pixels, measured
real-world weather and artist acceptance remain separate evidence.

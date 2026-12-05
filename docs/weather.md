# Flowing fog and depth snow

For FFT, peak and DanceRudiments bindings to density, particle size, appearance
and layer intensity, see [material modulation](material-modulation.md).

FrameRudiments 0.4.41 adds GPU `fog` and `snow` material layers, ported from
the [Santa Flies Tonight EPK](https://kieransimkin.co.uk/santa-flies-tonight/).
The original five-octave fog shader, three snow masks, perspective, depth,
wind, inertial drift, pointer response and drive envelope are retained.

![Actual FrameRudiments fog and snow over a plain dark background](media/weather.png)

[Play the actual four-second, 60 fps demonstration](media/weather.mp4).
It uses a synthetic oscillator and an authored drive window: the wind picks up
after one second and eases toward the end. There is no inferred musical timing,
artist audio, text or artwork in this demonstration. Playback is user-controlled.
The picture is renderer output; an AI-generated illustration would not help
establish the behaviour being demonstrated.

## Compose the layers

Install `framerudiments[gpu]` and provide an actual OpenGL 3.3 context. Missing
GPU support fails explicitly. Neither layer substitutes smoke sprites or a
different noise effect.

```json
{
  "id": "fog", "type": "material", "kind": "fog",
  "bounds": [0, 0, 960, 540], "opacity": 0.8, "blend_mode": "screen",
  "style": {
    "seed": 7, "viewport": [960, 540], "dpr": 1,
    "drive_windows": [[1, 3.6, 0.8, 0.4]]
  }
}
```

Place a second layer above it with `id: "snow"`, `kind: "snow"`, the same
bounds/style and `opacity: 0.52`. Weather layers default to `screen` blending;
existing fire/ice layers retain ordinary alpha-over. Screen blending is applied
to the current backdrop after independent layer-cache retrieval, so it works
with the cache enabled or disabled. Ordinary masks, routing and post effects
remain available. Allocate full-frame bounds when the weather fills the picture.

The source page uses fog/snow opacity 0.8/0.52 at desktop width and 0.68/0.48
at CSS widths at most 800 pixels. Choose these explicitly in the scene adapter.
Fog defaults to the original `blur: 1.1` CSS pixels and `contrast: 1.06`;
snow defaults to zero blur and unit contrast. Both preserve the original
WebGL drawing buffer's premultiplied-alpha interpretation before compositing.

For a standalone RGBA surface:

```python
from framerudiments import WeatherRenderer

weather = WeatherRenderer((960, 540), "snow", seed=7, viewport=[960, 540])
try:
    rgba = weather.render(1.25)
finally:
    weather.close()
```

## Source time, seed and settings

`render(seconds)` and layer gates use the existing original source clock.
For a separately edited clip whose audio now begins at zero, set
`style.time_offset_seconds` to its documented original source start. The offset
affects weather only; it does not rebase lyrics, cues or the audio clock.
Keep song-specific choreography and source mappings in the release adapter.

| Style field | Contract |
| --- | --- |
| `seed` | Private uint32 LCG, default 7; no global random state. |
| `viewport` | Reference CSS width/height, each 16–7680; defaults to output dimensions. Preserve its aspect ratio when adapting the picture. |
| `dpr` | Native canvas scale, 0.5–2, default 1; multiplies CSS point size and blur. A smaller canvas reduces detail. |
| `count` | 1–820 particles; default `clamp(round(width*height/2300), 320, 820)`, matching the source page. Use the same count for fog and snow to retain one wind sequence. |
| `time_offset_seconds` | Nonnegative original source offset; sampled time including offset must be at most 600 seconds. |
| `drive_windows` | Up to 64 ordered disjoint `[start, end, rise_seconds, fall_seconds]` rows, bounded to 600 seconds. Cubic ramps and the original 0.55 s smoothing drive stronger horizontal flow/descent. No automatic beat detection. |
| `inputs` | Up to 10000 strictly increasing `[source_time, normalized_x, normalized_y]` rows; coordinates −1..1. Replays the original pointer-speed/direction response without opening an input device. |
| `blur`, `contrast` | Blur 0–20 CSS pixels and contrast 0–4, including the source defaults above. |

The simulation advances at fixed 60 Hz with at most eight bounded checkpoints.
Seeking restores and replays state. Particle positions/velocities are advanced
from the original equations; the published resize-time size/alpha/seed/shape/
warmth GPU attributes intentionally stay static after respawn. Shader time is
sampled at the requested source time. Native and output canvases are separately
bounded to sixteen megapixels in 0.4.43+. The native canvas must also fit the
actual GPU's maximum texture dimension, checked before texture allocation.
Several owned GPU contexts may coexist and close
independently. No render-time downloads, models, network or live inputs occur.

## Native 4K weather

![Actual native 3840 by 2160 fog and snow, synthetic scene](media/weather-4k.png)

*Actual 4K shader frame at 1.25 seconds, with a 1920×1080 logical viewport,
DPR 2 and 820 particles. This is a native still, not an enlarged video or a
completed full-song render. The existing user-controlled 60 fps demonstration
above shows the same source-clocked weather mechanism at 960×540.*

For 3840×2160 output, preserve a 1920×1080 logical scene and set `dpr: 2`.
The shader framebuffer is then 3840×2160 itself; its output is not enlarged from
a preview. Particle count, perspective, wind, source time and cue windows stay
on the same logical scene. This also preserves relative crystal size and fog blur.
The default DPR 1 and existing smaller renders retain their original pixels.

```json
{"id":"snow","type":"material","kind":"snow",
 "bounds":[0,0,3840,2160],"opacity":0.52,"blend_mode":"screen",
 "style":{"seed":7,"viewport":[1920,1080],"dpr":2,"count":820}}
```

Use the same style on the fog layer. Output and native buffers retain separate
sixteen-megapixel guards; the renderer fails explicitly when a native texture
would exceed the selected device's limit. Evidence records both limits and the
actual canvas. Larger resolution costs more memory and time; calibrate the exact
composition before choosing its render owner.

Generate an actual 4K, 60 fps synthetic demonstration with the maintained helper:

```sh
python scripts/render_weather_demo.py /new/weather-4k \
  --font /path/to/licensed-font.ttf --ffmpeg /path/to/ffmpeg \
  --width 3840 --height 2160 --reference-width 1920 --reference-height 1080 --dpr 2
```

## Fidelity and verification

![Actual browser shaders compared with native output and amplified pixel differences](media/weather-browser-native.png)

*Fixed 320×180 reference at 1.25 seconds, seed 7 and 64 particles: original
compiled EPK WebGL shaders on the left, desktop OpenGL port in the middle,
absolute RGB difference multiplied by eight on the right. Both are composited
over the same plain background using the source opacity/filter/blend settings.*

The original JavaScript reference tests cover autonomous wind, a recorded
pointer take, drive ramps, respawns and 135 seconds of replay. They check exact
RNG state, static attributes and numerical wind/particle parity. The browser
comparison above uses the actual compiled original shader source and identical
supplied wind/particle buffers. On the qualified NVIDIA host, screen-composited
snow differs by at most 1/255 per RGB channel; 99.83% of fog channel values are
within 3/255, with an 8/255 maximum. These are one-frame host measurements,
not a cross-driver guarantee. See the [public-safe receipt](media/weather-evidence.json).

The shader equations are unchanged apart from the WebGL-to-GLSL-330 interface.
The live page uses unseeded random values and animation-frame deltas. An offline
seeded 60 Hz replay therefore preserves the mechanism and appearance without
claiming the exact particles of an earlier live browser session. GPU precision,
point rasterisation and browser/Pillow Gaussian rounding may differ. Layer
opacity is preserved; this port does not add the page's separate border, sparks,
outro tint or other scene choreography.

Required native CI exercises both real shaders, alpha, motion, backward seeks,
independent cleanup, cache/no-cache pixel parity and an encoded 60 fps clip with
distinct frames and an explicit original-source offset. Technical verification
does not imply artist approval of a new video or attended listening.

Reproduce the public demonstration:

```sh
python scripts/render_weather_demo.py /new/weather-demo \
  --font /path/to/licensed-font.ttf --ffmpeg /path/to/ffmpeg
```

The helper measures a short preflight and records active-process ownership
before encoding. Full-length jobs and estimates above 15 minutes use the
documented scheduler route. The generic demonstration needs no illustration
or third-party media; source mechanics are credited to the public EPK above.

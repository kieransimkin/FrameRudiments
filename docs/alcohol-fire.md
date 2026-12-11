# Blue alcohol flames on a curved surface

`FireRenderer(..., method="alcohol")` draws sparse translucent blue wisps
above an authored fuel surface. Broad roots narrow rapidly into fine wisps.
It avoids the dense white/orange body band of
the original stylized treatment and the repeated photographic jets of an atlas.
It is useful for a dark object carrying a small blue flame.

![Actual native output: unchanged stylized fire, corrected blue palette, and blue wisps above a curved surface](media/alcohol-fire.png)

[Play the actual four-second 60 fps comparison](media/alcohol-fire.mp4).
The demonstration uses synthetic geometry and a 220 Hz tone. From left to
right: unchanged stylized fire; the same alpha with an explicit blue palette;
the alcohol method above a curved dark dome. The dome is only a geometry
fixture. It is not generated campaign artwork or evidence of a physical burn.

The art-direction reference was the faint blue-purple flame above the upper
edge in [Steve Owens' pudding demonstration at 2:00](https://www.youtube.com/watch?v=0zc2XvERR9A&t=120s).
[Good Food's lighting demonstration](https://www.youtube.com/watch?v=FLMxk4B7p5M)
is another primary video reference. Neither recording is copied into the
software or demonstration. This renderer is a deterministic optical treatment,
not a chemical combustion solver or a promise of photorealism.

## Standalone API

```python
from framerudiments import FireRenderer

fire = FireRenderer(
    (800, 500), "alcohol", seed=21, resolution=.75, glow=0,
    flame_height=.9, turbulence=.85,
    surface_curve=[[0, .84], [.3, .54], [.5, .48], [.7, .54], [1, .84]],
)
try:
    rgba = fire.render(source_seconds)
finally:
    fire.close()
```

The default curve is flat at y=0.92. Supply 2–33 finite normalized `[x,y]`
pairs in increasing x order, starting at x=0 and ending at x=1. Image y runs
downwards. Piecewise linear interpolation defines the surface; add more points
for a smoother silhouette. `front=0.96` uses the authored position. Other front
values translate it by `front - 0.96` in normalized tile height.

The alpha mask is reapplied after premultiplied output resampling, so glow and
filtering do not spill below the curve. Keep the effect tile large enough for
flame headroom. Existing inverted alpha layer masks can add object occlusion;
the renderer does not infer an object's surface from its image.

## Native material layer

```json
{
  "id": "blue-flame", "type": "material", "kind": "fire", "method": "alcohol",
  "bounds": [1000, 180, 1800, 680], "start_seconds": 12, "end_seconds": 16,
  "style": {
    "seed": 21, "resolution": 0.75, "glow": 0, "flame_height": 0.9,
    "surface_curve": [[0, 0.84], [0.3, 0.54], [0.5, 0.48], [0.7, 0.54], [1, 0.84]]
  }
}
```

Sampling uses original source seconds, including excerpts and repeats; there
is no wall clock, mutable simulation history or atlas download. `speed=0`
holds the field. At speed 1, independent approximately 5/8 Hz brightness
components and faster upward drift produce uneven flicker rather than a slow
breathing loop. Speed scales this source-time motion. The existing output limit
is four megapixels and the working
field limit is one megapixel. The native catalogue exposes `flame_height`,
`glow`, `scale`, `turbulence`, `drive`, `progress` and `opacity` controls;
`surface_curve`, seed, speed, resolution and palette remain fixed. Use measured
music drivers only when the flame should respond to music.

The default ramp is dark blue, blue and pale blue; `palette` accepts three CSS
colours. `glow` defaults to zero for this method. `palette_vertical`, atlases,
sprite animation and simulation backend settings are rejected. All earlier
fire defaults retain their appearance.

## Procedural palette correction

Earlier versions accepted `palette` for `stylized`, `fluid_2d` and `volume`
but skipped the base colour mapping. These methods now apply an explicit
palette at full strength while retaining alpha. `palette_vertical` can add
the existing shadow-colour tip bias. Atlas methods retain their existing
`warmth` blend semantics. This correction is opt-in: omitting `palette`
preserves previous output.

Reproduce the demonstration with `scripts/render_alcohol_fire_demo.py`.
It measures a native preflight before the bounded active-session encode.
The retained [decode and timing evidence](media/alcohol-fire-evidence.json)
distinguishes the encoded cadence from artistic review. Still artwork adds no
implementation evidence beyond the actual native output shown here.

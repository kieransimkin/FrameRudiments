# Fractional motion and shooting-star reveals

0.4.56 retains subpixel position, translation, scale, rotation and anchors
through native image sampling. It also integrates narrow rain streaks across
their pixel footprint, avoiding disappearing samples at small output sizes.

![Actual native camera, rain and grouped entrance comparison](media/subpixel-meteor.png)

[Play the four-second 60fps native demonstration](media/subpixel-meteor.mp4).
Both cameras use the same native DanceRudiments control. The other panels show
real GPU rain and one synthetic graphic/text group arriving with a star and
fading away. The oscillator is test audio; no artist recording is included.

## Shared transforms

```python
from framerudiments import place_rgba, transform_rgba

place_rgba(canvas, sprite, (120.125, 81.375), scale=1.003,
           anchor=(sprite.width / 2, sprite.height / 2))
camera = transform_rgba(world, scale=1.0155, offset=(.12, -.08))
```

The native sampler uses associated alpha, bilinear reconstruction, transparent
borders and Lanczos prefiltering for minification. Integer identity placements
retain a direct-copy fast path. Pixel allocation and clipping bounds are
integral; the transform matrix and painted geometry remain fractional.
`sample_rgba_tile` exposes the bounded sampled tile and its allocation origin;
`affine_rgba` accepts an inverse affine matrix for adapters needing that API.

| Path | Fractional values retained |
| --- | --- |
| `VisualStyle` camera/grade transform | Scale, anisotropic scale, translation and rotation in one inverse affine; `transform_sampling: "subpixel"` is the default. `legacy` retains the earlier resize/round/paste treatment. |
| Declarative sprites and lyric-art sprites | Authored width and centre; effective motion scale/position/rotation; alpha bounds checked after sampling. |
| Sprite visualisers and trails | Floating effective dimensions, anchors, offsets, motion-control values and same-pose echo placement; caches keep their actual geometry keys. |
| Emitters and word followers | Fractional particle placement, growth, trail offsets, follower size and glyph position. |
| Shooting stars and shards | One affine for native trajectory position, scale, anchor and rotation; analytic source-clock reconstruction is unchanged. |
| Layer animation and row displacement | Fractional keyframe translations, rotation, `scale`, `scale_x`, `scale_y` and row offsets. |
| Native lyric-art, score pages and flame footage | Fractional choreography centres, fitted score placement and continuously controlled flame height/jet geometry. |
| Effect-graph warps / GPU materials | Existing floating sampling coordinates; rain now integrates the thin-streak footprint rather than testing only fragment centres. |

This applies after named/table/matched DanceRudiments, recordings, keyframes,
FFT/peak bindings and other supported controls. A floating driver is not proof
of smooth output: avoid rounding it at the consuming operation.

Select `interpolate: true` for continuous named/table paths. Recording controls
can now explicitly interpolate adjacent native samples on their own clock;
the final sample is held without extrapolation. Rate and phase overrides remain
invalid for recordings. Deliberate held controls, note events and atlas cells
remain discrete. Morphology kernels, raster dimensions and intentional
pixelation are raster operations, not an implicit quantisation of placement.
External providers retain their own source cadence and sampling contracts.

## Reveal a whole carrier and editable lettering together

Precompose the generated carrier and native font layer into one graph branch,
then transition from a transparent surface to that branch:

```json
{"id":"arrive","type":"transition","inputs":["blank","caption-group"],
 "transition_style":"shooting_star","direction":"right","star_angle":8,
 "star_trail":0.28,"star_width":0.12,"star_brightness":0.9,
 "star_colour":"#89ffd0","star_light_mask":"bounds","feather":0.055,
 "timing":{"clock":"source","start_beat":4,"duration_beats":1,"preset":"smoothstep"}}
```

The head and tapering trail descend at the selected angle (1–80 degrees).
Direction can be left or right. `star_light_mask: "paint"` is the default and
preserves incoming transparent exteriors and counters. `bounds` allows a local
glint and halo within padded incoming bounds. Endpoints are exact copies.
`star_angle`, `star_trail`, `star_width` and `star_brightness` are discoverable
and controllable through the native graph. The implementation is bounded CPU;
`auto` can fall back to it, while strict GPU mode reports it as unsupported.

A `dissolve` from this completed group to the transparent surface gives a simple
fade-out. Keep both layers on the same reveal/clear clock and leave readable
hold time. The editable font source and generated carrier remain independent
authoring inputs; precomposition does not bake permanent lyric artwork.

## Qualification and compatibility

Focused tests track actual painted centroids at fractional steps, scale,
associated-alpha borders, layer keyframes, recording-clock interpolation,
native transition endpoints and backward-seek reconstruction. The required GPU
workflow runs [the single-drop qualification](../integration/qualify_subpixel_rain.py)
at 480×270, 960×540 and 3840×2160, checking coherent movement and stable coverage.
It cannot pass by skipping GPU execution.

Reproduce the actual demo with
`python scripts/render_subpixel_meteor_demo.py --output demo --font FONT.ttf`.
Inspect consecutive decoded frames and normal-speed playback. Passing technical
checks does not establish artist timing approval, perceptual realism or live
4K60 throughput. Existing frozen jobs and older immutable runtimes are unchanged.

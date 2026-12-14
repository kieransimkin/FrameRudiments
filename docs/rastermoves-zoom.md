# Continue a raster zoom after the last source pixel

Enable `rastermoves_zoom` on a `viewport_camera` or `bitmap_camera` node.
The current camera, keyframes and DanceRudiments/peak bindings are unchanged.
**RasterMoves is not initialized at or below native 1:1.** Frames on this
side of the cutoff are byte-identical to the ordinary camera. The switch
is measured at the output pixel sampling scale, not an arbitrary point
on the timeline.

- A **viewport camera** uses the actual supplied RGBA surface. Any graph
  output can feed it, including raster effects or a composited layer.
  Native here means that surface's available pixels; it cannot retrieve
  detail already discarded by the compositor. The cutoff is zoom 1.
- A **bitmap camera** uses all available native Deep Zoom tiles first.
  The cutoff is `max(width/output_width, height/output_height)`, using
  source and destination dimensions at the current sample. For the
  Roman Orion image at 1080 × 1080, that is 53.56×.

After the cutoff, an intersecting tile region is generated, with halo
context plus weighted overlap to reduce seams. If the flight goes
deeper, earlier generated tiles become input to another real model
pass. Levels are built on demand; there is no precomputed full-canvas
enlargement. The camera fades to each new level in premultiplied RGBA.
An in-memory tile cache reuses exact crops while panning, zooming and
seeking. Changing a raster surface invalidates its cached content.
This is an offline-render feature, not guaranteed real-time playback.
Generated details are **not recovered source pixels or scientific
observations**. Dynamic sources or diffusion may introduce temporal
changes even with fixed seeds.

## Install and choose a renderer

Install the optional FrameRudiments dependency (`.[raster_detail]`) and
the relevant backends in the same Python environment, for example
`rastermoves[onnx]` or `rastermoves[torch,refine]`. Inspect its native model
catalogue with `rastermoves models`, `rastermoves info MODEL`, and
`rastermoves refiners`. Select and prefetch the weights you want; this
integration defaults to `offline: true`, and does not download model
weights in the native part of a flight.

```json
{
  "id": "zoom",
  "type": "viewport_camera",
  "inputs": ["generated-layer"],
  "field_camera_timeline": {
    "clock": "output_seconds",
    "keyframes": [
      {"at": 0, "zoom": 0.8},
      {"at": 3, "zoom": 1},
      {"at": 8, "zoom": 24, "pan": [0.18, -0.07]}
    ]
  },
  "rastermoves_zoom": {
    "session": {
      "model": "4x-SPANkendata",
      "backend": "onnx",
      "device": "cpu",
      "precision": "fp32",
      "offline": true,
      "strict_checksums": true
    },
    "upscale": {"tile": 256, "overlap": 32, "tile_pad": 16, "alpha": "lanczos"},
    "tile_size": 256,
    "context_pad": 16,
    "seam_blend": 8,
    "lod_blend": 0.4,
    "cache_tiles": 128
  }
}
```

## Controls

The three nested objects correspond to RasterMoves' single-image
inference interfaces. RasterMoves itself validates its native values
and owns model loading, catalogue selection, tiling, upscale and diffusion.
An unrecognized option is rejected rather than ignored.

| Group | Supported controls |
| --- | --- |
| `session` | `model` (registry ID or supported OpenModelDB model URL), `model_file`, `native_scale`, `cache_dir`, `model_dirs` (JSON manifest folders), `backend`, `device`, `precision`, `offline`, `strict_checksums`, `extra_arches`, `external_plugins` |
| `upscale` | `tile`, `overlap`, `tile_pad`, `force_tiling`, `alpha`, `max_output_mp`, `record_report` and any one of `scale`, `width`, `height`, `long_edge` |
| `refinement` | `refiner`, `cache_dir`, `offline`, `strict_checksums`, `external_plugins`, `device`, `precision`, `offload`, `scheduler`, `vae_tiling`, `protect_mask` |
| `refinement.options` | `strength`, `steps`, `guidance`, `control_scale`, `seed`, `prompt`, `negative_prompt`, `tile`, `overlap`, `blend`, `color_match`, `mask_feather`, `max_output_mp` |

For example:

```json
"refinement": {
  "refiner": "sdxl-tile",
  "device": "cuda:0",
  "precision": "fp16",
  "offload": "model",
  "scheduler": "euler",
  "vae_tiling": true,
  "protect_mask": "protect-original.png",
  "options": {
    "seed": 42, "strength": 0.18, "steps": 28, "guidance": 5,
    "control_scale": 0.8, "blend": 0.6, "tile": 512, "overlap": 64,
    "color_match": true, "mask_feather": 2,
    "prompt": "fine engraved lines", "negative_prompt": "invented lettering"
  }
}
```

A protection mask is in **original source coordinates**, is opaque and
the same size as the input source; white protects. The current tile's
mask is sampled at the model output size and passed to RasterMoves.
Use optional `model_sha256` and `mask_sha256` fields on
`rastermoves_zoom` to pin explicitly supplied files. Asset paths are
absolute or project-relative. Native Python plugin entry points require
both `external_plugins: true` and an explicit runtime opt-in:
`FRAMERUDIMENTS_TRUST_RASTERMOVES_PLUGINS=1`.

Fixed model selection and options apply through the flight. Sizing is
per requested crop: the model's result must contain at least 2× each
input dimension, and is normalized onto the next dyadic grid. Without
a sizing override, the requested output scale is 2×; a model with a
higher native scale still runs at its native scale. A 1× model requires
the optional generation/refinement stage. RasterMoves' GUI controls
for browsing/downloading and CLI batch, tracing, output format and
comparison actions are not per-tile inference controls.

`tile_size` is the graph's even tile size, `context_pad` is parent-pixel
inference context, `seam_blend` is child-pixel overlap, and `lod_blend`
is the fraction of an octave to crossfade. These differ from native
RasterMoves internal tiling controls. `cache_tiles` is retained in RAM;
there is no additional limit on the size of the source image.
`residency: "sequential"` (default with a refiner) avoids keeping the
upscaler and diffusion loaded simultaneously; `"resident"` reuses both
sessions when there is enough memory. Use `EffectGraph.rastermoves_reports()`
to inspect model provenance and the count of generated and retained tiles.

A viewport with RasterMoves detail uses a transparent source boundary
after native 1:1. The prior border modes are still available on the native
part and on cameras without generated detail. The graph is a host
effect; RasterMoves can independently use CPU, CUDA or an appropriate
backend/device. Strict GPU effect-graph mode is not supported.
Finite coordinate precision applies: there is no authored pass count,
but at extreme ratios rebase the camera on a deeper crop rather than
asking for sub-pixel positions beyond the floating-point grid.

## Reproduce the study

Save the `rastermoves_zoom` object as `zoom.json` and run:

```sh
python integration/render_rastermoves_zoom_study.py --config zoom.json \
  --font /path/to/font.ttf --output raster-zoom.mp4
```

The comparison has an ordinary camera at left and the RasterMoves
camera at right. Both columns use the same pose and raster. The evidence
sidecar records matching pixels through 1:1 and native model identity
for the generated part. The public gallery CI tests this path with a
deterministic fixture and does not install model weights.

# Christmas Tat: continuous zoom into a knot

The approved coverage-opacity cut: 1080 × 1080 at 60 fps, 795 frames
(13.25 seconds), no audio. The camera stays on the same point through all
16 depth images. Layer opacity equals frame area covered; the full-frame
cover stays opaque.

## Run the project

Install FrameRudiments with the effect_graph extra and put FFmpeg with
libx264 on PATH. Extract the supplied six **lossless depth ZIPs** into one
local folder. The repository does not bundle the artwork, PNGs, weights
or video and does not fetch them. Use the original delivered
Christmas-Tat-Knot-full60 PNGs, not a JPG contact sheet.

From the repository root:

```sh
python examples/christmas-tat-zoom/render.py --assets path/to/extracted-depths --output Christmas-Tat-Knot-Zoom.mp4
```

project.json defines the camera, playback and encoding. asset-manifest.json
gives the world rectangle and the PNG and decoded RGB hashes for every
layer. The runner rejects substituted, missing or changed assets. It calls
the same FrameRudiments RasterCoverage compositor as the locked camera,
without needing RasterMoves or model weights at render time.

## Building the depth set

depth-generation-reference.json records the exact prompts and strengths
used for the approved assets. The full artwork was resized to 768 × 768
before the 2× pass to 1536 × 1536. Every later depth started from an exact
half-size crop of its unblended parent. The reference uses the pinned
RasterMoves SPAN 4× ONNX model at 2× output, a 512 × 512 SD-Turbo structure
pass (five nominal steps), then a tiled detail pass (800 px tiles, 64 px
overlap, two nominal steps). The fine-detail pass injects a residual just
above the parent sampling limit. Structure peaks at 60% at 32×, then
holds at 55% from 64×. Detail stays at 50%. Per-depth receipts in the asset
packs record model revision and input identities.

The FrameRudiments native generative path uses the same separation of
structure and detail with the chosen RasterMoves refiner. Use the approved
PNGs to reproduce this exact cut rather than expecting identical pixels
from a different refiner or installation. Different FFmpeg/libx264 builds
may also produce different compressed bytes.

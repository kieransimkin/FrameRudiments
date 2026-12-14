# Christmas Tat: continuous Snails zoom and pan

This example uses the FrameRudiments camera timeline to revisit the Snails
close-up, pull back while travelling across the cover, and push in on the
spark at the top of the large T. Unlike the fixed-depth pan example, there
is no constant-zoom part of the traverse. The camera keeps moving through
the single instant at which the zoom reverses.

| Time | Camera |
| --- | --- |
| 5.55 s | Original Snails tile, 32× |
| 8.90 s | Middle of the crossing, 8× |
| 12.25 s | Upper-right spark, 32× |

At each 32× endpoint, the view covers 1/32 of the original artwork in each
dimension (64 × 64 source pixels on the 2048 × 2048 cover). The displayed
texture there comes from a 1536 × 1536 prompt-conditioned tile, not an
enlargement of those 64 pixels.

## Run

Check all 799 poses without downloading artwork or weights:

```sh
python examples/christmas-tat-continuous-pan/render.py --verify-timeline
```

### Generate the lossless Snails layers from the original cover

Give the generator your original square cover file, not a crop. The reference
is the 2048×2048 Christmas Tat album cover (JPEG SHA-256
`863739ad41a20e0ec2ddcd391c79fbf8904d5b9eb0c453aa1b110b8da78963ee`).
The project does not distribute artwork or model weights.

Use RasterMoves at commit `72a813c` with ONNX Runtime, CPU PyTorch, Diffusers,
Transformers, Accelerate, Safetensors, SciPy and scikit-image. The reference
run used CPU PyTorch `2.15.0+cpu`, Transformers `4.57.6`, and six CPU
threads. The generator records the exact runtime versions in each receipt.
In the environment where FrameRudiments is installed, the reference
model dependencies can be installed with:

```sh
python -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0+cpu"
python -m pip install "rastermoves @ git+https://github.com/kieransimkin/RasterMoves.git@72a813c" onnxruntime diffusers "transformers==4.57.6" accelerate safetensors scipy scikit-image
```

Obtain the [SPAN ONNX weights](https://github.com/terrainer/AI-Upscaling-Models/tree/main/4xSPANkendata)
(file `4xSPANkendata_fp32.onnx`) and the [SD-Turbo Diffusers snapshot](https://huggingface.co/stabilityai/sd-turbo/tree/b261bac6fd2cf515557d5d0707481eafa0485ec2).
Download the listed FP16 Safetensors, configs and tokenizer files in
[`model-hashes.json`](model-hashes.json), preserving their paths.
The script verifies both model filesets and runs offline. Review model
licenses before redistributing weights or derived assets.

```sh
python examples/christmas-tat-continuous-pan/generate_depths.py --source cover.jpg --span-file models/4xSPANkendata_fp32.onnx --sd-dir models/sd-turbo --output-dir snails-assets
```

This writes 11 distinct 1536×1536 PNGs: one shared whole-cover parent and
five independent crop/upscale steps on each branch. The left and right
targets diverge from the whole cover and are separately prompt-conditioned
from 2× through 32×. Every new window crops half the width and height of
its own parent. The generator saves a receipt and SHA-256 for each PNG;
repeat the command to check and resume a partially completed run. Use
`--plan-only` for world bounds without models, or `--through 2` for a
three-tile 1×/2× preview without a full-resolution manifest.

### Render the camera flight

Use the generated `snails-assets/manifest.json` or extract the prepared
Snails depth bundles into one folder, preserving their `left/` and `right/`
directories. With FFmpeg installed:

```sh
python examples/christmas-tat-continuous-pan/render.py --assets path/to/manifest.json --output snails-flight.mp4
```

For the full-quality transit, pass `--underlay path/to/continuous-pan-1080p60.mp4`
with the matching RasterMoves base pass (same timeline, resolution and
frame count). Without it the program falls back to the lossless full-frame
asset behind the prompted layers. The two 32× endpoints do not use the
underlay: their respective prompt tiles fill the frame at full opacity.

The left-hand chain reuses the original Snails depth passes. The right-hand
chain retargets the same full-frame parent and applies `snails` to the
structure passes at 2× through 32×, with the 50% detail pass enabled at
32×. The two chains use overlapping coverage during the pan, not one
full-resolution strip between them. This example deliberately consumes
the prompt results made by `generate_depths.py`; rendering the camera flight
does not reload the diffusion model.


### Smoother playback

Use the same assets with `render_smooth.py` instead of `render.py` for
the smoothed cut. The geometric route and the 32× / 8× / 32× landmarks stay
the same. The program retimes the crossing by distance moved on screen,
eases into and out of it, and integrates three camera samples across each
frame's short shutter. Tile fades also ease rather than changing slope at
full coverage. Both fully framed 32× endpoints are sampled without blur.

```sh
python examples/christmas-tat-continuous-pan/render_smooth.py --assets path/to/manifest.json --underlay path/to/continuous-pan-1080p60.mp4 --output snails-smooth.mp4
```

The optional underlay is still the **original** 1080p60 transit, not a
retimed video. The renderer reprojects each underlay sample to the new
camera pose. Run `render_smooth.py --verify-timeline` to compare the
central screen-motion variation without artwork or model weights.

### Rebuild the optional sharp transit from the cover

To reproduce the underlay too, run the transit program on the **same
cover** and the **unretimed** timeline. It makes a temporary Deep Zoom
pyramid and uses FrameRudiments’ timeline tile planner with the pinned SPAN
weights. It does not require SD-Turbo. Use its video as the `--underlay`
input to `render_smooth.py`; do not substitute the finished Snails video.

```sh
python examples/christmas-tat-continuous-pan/render_transit.py --source cover.jpg --span-file models/4xSPANkendata_fp32.onnx --output transit.mp4
python examples/christmas-tat-continuous-pan/render_smooth.py --assets snails-assets/manifest.json --underlay transit.mp4 --output snails-smooth.mp4
```

For a much shorter real-model check, add `--still 8.90` and use a PNG output.


### Extend the prompted depths along the whole camera path

The anchor ZIPs alone preserve the 32× close-ups, but don't cover the
outgoing side of the pan. Generate a set of prompt-conditioned depth
atlases from those anchors (or from the anchors generated directly from
the cover):

```sh
python examples/christmas-tat-continuous-pan/generate_atlases.py --assets snails-assets/manifest.json --span-file models/4xSPANkendata_fp32.onnx --sd-dir models/sd-turbo --output-dir pan-atlases --pixels-per-tile 1024
python examples/christmas-tat-continuous-pan/refine_atlases.py --assets snails-assets/manifest.json --draft-atlases pan-atlases/atlases.json --span-file models/4xSPANkendata_fp32.onnx --sd-dir models/sd-turbo --output-dir pan-atlases-final
python examples/christmas-tat-continuous-pan/render_smooth.py --assets snails-assets/manifest.json --atlas-manifest pan-atlases-final/atlases.json --underlay transit.mp4 --output full-pan.mp4
```

Use `--plan-only` to see which world rectangles it will synthesize. It
samples the same camera poses as the final shutter, allocates neighboring
coverage where a level is needed, and keeps the two deepest visits
separate. Each new atlas synthesizes a jointly prompted guide on a
RasterMoves-upscaled coarser parent. The anchor tiles still win at the
exact 32× endpoints. Generated atlases are checksummed and resumable.

With an atlas manifest the compositor uses the area of a **normal
unclipped tile** as opacity: `min(1, (camera_zoom / tile_zoom)^2)`. An atlas
can be larger than one normal tile without becoming more opaque. The
visible half of a tile at its design zoom is still fully opaque. Adjacent
images at the same depth blend into a single layer, so their overlap
does not double the depth opacity. Spatial clipping affects only which
pixels show, not opacity or when the level comes in.


### Match the extension to the original tile detail

The first command produces the **structure draft**. It establishes the
geometry and look but is not the final level of texture. The second command
rerenders the extension at the originals' native sampling rate: 1536
pixels across a normal tile, even where the atlas spans several tiles.
It applies the original 50% prompt detail pass, 800px model windows with
64px overlap, and the same 0.25–0.40 cycles/pixel residual band. Only that
band is added back to the draft so the coarse geometry and color stay in
place. It does not sharpen a low-resolution stand-in for a finished tile.

At each depth the fine-detail samples are registered to a single world
grid, across all atlas windows. A work tile is keyed by depth, world
coordinate, seed, model and the conditioning pixels, not the camera frame
or atlas name. This allows reuse across overlaps and rendering order.
Original anchors remain separate and unchanged. The existing opacity
and camera paths are unchanged.

Use `refine_atlases.py --plan-only` with the two manifests to count the
distinct model calls first. A complete refinement can be expensive on
CPU; work tiles are checkpointed. With the same arguments as the second
command, add `--preview-joins` to produce two native-detail seam samples
instead of a finished atlas set. Choose a separate output folder for the
preview. The video renderer refuses structure drafts by default. Use
`--allow-structure-draft` only for an intentional rough review.

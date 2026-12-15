# Christmas Tat: self-contained ping-pong zoom and pan

The full example starts on the cover, zooms to the original close-up at 32×,
then travels to the spark at the upper-right T and back twice. Both directions
use the same ease and camera path in reverse. Pan and zoom overlap throughout
each leg: the zoom pulls back to 8× mid-crossing and pushes in again, with no
mid-crossing hold. The shipped result is 1080×1080 at 60 fps (1,972 frames).

### Live generative image monitoring

Install RasterMoves with its workflow-aware tray (`pip install 'rastermoves[tray]'`
from the matching updated checkout), then start `rastermoves-tray` before the
build. Open **Workflow images**. The full build registers its anchor depth
chain, SD-Turbo detail windows, native pan windows, swept upscale chunks and
assembled guide/atlas outputs under one run ID. Verified checkpoint images
are published as cached outputs. Separate generator invocations can share the
same explicit `RASTERMOVES_WORKFLOW_ID` to join an existing tree; use a new ID
for a new render. The tray's provisional mosaics and world coverage are not
the final render's feathering, detail residual or camera blending. No model,
seed, camera path, image-cache validation or final-render pixels change.

| Time | Camera |
| --- | --- |
| 0 s | Full cover, 1× |
| 4.933 s | Original close-up, 32× |
| 8.90 s | First crossing midpoint, 8× |
| 12.25 s | Upper-right spark, 32× |
| 18.95 s | Original close-up, 32× |
| 25.65 s | Upper-right spark, 32× |
| 32.35 s | Original close-up, 32×, then a half-second hold |

## Build from the source

Install FrameRudiments, the model dependencies below and FFmpeg with libx264.
Then run this single command from the checkout:

```sh
python examples/christmas-tat-continuous-pan/build_flight.py --source cover.jpg --timeline examples/christmas-tat-continuous-pan/ping-pong.json
```

The only authored inputs are the uncropped square cover and the timeline
(the shipped timeline is also the default). No depth ZIP, pre-rendered
transit, tile manifest, external video, or manually stitched image is needed.
Missing pinned models download to the project-local `models/christmas-tat/`
cache and are checked against SHA-256 before use. Use `--model-dir` to
select an existing cache and `--offline` to forbid downloads. Review the
model licences before redistributing weights or derived assets. An installed
model runtime and several GB of disk space are needed; the full CPU detail
pass can take hours.

The program generates the shared full-cover upscale, both 32× depth chains,
the extra world coverage along the route and the matched-detail atlases.
The opening whole-cover tile and generated atlases supply the background,
including during the transit. The encoder uses the native-detail manifests;
there is no automatic draft-quality fallback. Back-and-forth trips share the
same generated world tiles. Pass `--plan-only` to inspect the pose and coverage
plan without the artwork or models. Repeat the command to reuse verified
checkpoints in `christmas-tat-ping-pong.work/`. Use a new `--work-dir` if you
change the cover, targets, prompt, or model recipe.

### Edit the timeline

In [ping-pong.json](ping-pong.json), times are in seconds on output frame
boundaries, and centres are source fractions from the top-left. The six keys
give the opening view, start and end of the intro zoom, the departure,
the midpoint of one crossing, and its arrival. Edit the two 32× target
centres and the middle view (which can specify a separate centre and
shallower zoom). The generator derives the crop anchors from those targets;
there are no separately maintained tile coordinates. `ping_pong.legs`
sets the number of one-way legs and `final_hold` controls the ending hold.
The same landmarks drive both the planner and the actual camera shutter
samples. The default is the Knot prompt; set `prompt` in the timeline to
use Snails or another prompt instead.

## Reference runtime and stage-by-stage debugging

The commands below retain the original one-way Snails example for debugging
individual stages. They are **not** prerequisites for the one-command build.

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

By default the atlas compositor uses the area of a **normal
unclipped tile** as opacity: `min(1, (camera_zoom / tile_zoom)^2)`. An atlas
can be larger than one normal tile without becoming more opaque. The
visible half of a tile at its design zoom is still fully opaque. Adjacent
images at the same depth blend into a single layer, so their overlap
does not double the depth opacity. Spatial clipping affects only which
pixels show, not opacity or when the level comes in.

The swept pan uses the same projected scale with a later handoff. At the 8×
detail level and finer, a layer is fully opaque once its normal tile is at
least half the frame width. From half to a quarter of frame width it eases
back to the default area curve; below a quarter it follows that curve.
For example, 32× detail stays opaque down to 16× camera zoom and eases back
to the ordinary 6.25% by 8×. Both directions use the same curve. The
opening zoom and the legacy per-visit compositor still use the default
area curve.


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

### Recovering strand-scale detail on long pans

Pass `--strand-detail` to `build_flight.py` (or `refine_atlases.py`) to enable a second
prompt-conditioned edit on the same native-resolution world grid. Only its signed
mid-frequency difference is feathered into the shared atlas, so it does not replace
the guide or the existing grain pass. A local contrast guard rejects changes that cancel
existing strands. Original camera anchors remain separate and
opacity is unchanged. Model work and refined-atlas caching are separate from the
original mode; leave the flag off to reproduce previous renders.

### Default local crossing refinement

New pan extensions use the local crossing pass by default in both the full build and standalone refiner. Overlapping 1,536-pixel windows share the registered atlas guide and a stable world grid. Each is edited at 768×768 using the prompt, six SD-Turbo steps and 0.67 strength, then scaled back with 2× RasterMoves SPAN. Only bounded strand-scale luminance is blended back. Broad lighting is filtered out of the difference; equal, clipped RGB changes preserve colour channel differences. Existing same-depth anchor footprints are left unchanged and the additional detail feathers in outside them. Crossing checkpoints are kept separately from the old modes.

For previous results, pass --fine-detail-only to restore the original recipe or --strand-detail to select the earlier guarded strand mode explicitly. These flags are mutually exclusive. Use a fresh --work-dir when you want to regenerate input depth images as well as derived atlases.

### Default swept depth generation

The builder now finds the padded footprint of the entire pan, including its
shutter samples and the enlarged final view during a zoom-out. It crops the
deepest existing ancestor that covers that footprint and runs successive
registered 2x model upscales on the same area. Intermediate guides come from
the unblended parent. Wide inference is split into overlapping chunks at
native resolution; the final atlas is not subject to the chunk size. Very large
footprints are split into overlapping registered atlas files, not shrunk.

The default local crossing pass then refines the required depth layers over
that shared layout. The introduction uses the original anchor chain and at
the handoff the registered anchor keeps its own pixels. The old per-visit
approach is available for the original project with --legacy-regions.

For the six-screen 4x zoom-out example, pass --timeline
examples/christmas-tat-continuous-pan/zoom-out-4x.json to build_flight.py.
Use --plan-only to inspect the chosen ancestor, shared footprint and actual
output depths, or --fresh-images to make a new generated-image folder while
retaining the pinned model weights. The original timeline remains the default.

SD-Turbo uses CUDA by default when PyTorch can see a GPU with enough free
memory. It keeps the full FP16 model on the GPU when it fits, or moves
components onto the GPU as needed when memory is tighter. RasterMoves
SPAN still uses the CPU. Pass `--device cuda` to require CUDA or
`--device cpu` to force CPU. The standalone generation commands also honor
`FRAMERUDIMENTS_DIFFUSION_DEVICE=auto|cuda|cpu`. Use a new work directory
when switching devices: their depth checkpoints are kept separate because
CPU and GPU inference can generate different pixels.

### Shared-parent 32× joins

Pass --shared-pan-joins to the swept ping-pong builder. The join recipe
takes one native crop of the 8× guide, generates a 16× parent, then prompts
one 32× child from the centre 768px of that parent. Each child's left and
right tiles share a lossless 384px overlap; the loader verifies it before
reassembling the original child. Only the outer boundary of the whole
join window feathers into the wider atlas. The opening and exact 32×
endpoint poses still use their original anchors. This is a local join
treatment, not a regeneration of every pan tile.

To generate just the join images, without starting a video render or rebuilding
the atlases, reuse a previous swept run's camera project, anchors and atlas
manifest with pinned weights already installed:

```sh
python examples/christmas-tat-continuous-pan/shared_pan_joins.py \
  --timeline examples/christmas-tat-continuous-pan/ping-pong.json \
  --anchors path/to/anchors/manifest.json \
  --atlas-manifest path/to/swept-matched-crossing/atlases.json \
  --model-dir models/christmas-tat --output-dir shared-pan-joins --device auto
```

Each join saves its 16× parent crop, the two overlapping 32× children,
checksums and world coordinates. Use shared_join_times in a timeline to
override the two local join centres. Existing sweeps without the flag
retain the previous rendering behaviour.

### Full shared-parent pan coverage (swept ping-pong default)

The default starts from one registered ancestor covering the full pan. Each
new stage uses overlapping native crops from the previous finished canvas,
reapplies the timeline prompt, and stitches before writing any atlas pieces.
Every overlapping output tile therefore refers to the same pixel values, not
to two separate generations. The loader rejects gaps, missing depths,
off-grid tiles, and disagreeing overlap pixels. During the pan it does not
paste the old anchors into those shared levels. The opening zoom and exact
32× holds still use the original anchors; the departure and arrival blend
the full view, not rectangular detail patches.

Use --legacy-pan-atlas to select the earlier wide guide and crossing detail.
The existing --shared-pan-joins option keeps the older local two-window
comparison available. The separate deep zoom-out example keeps its existing
wide-footprint renderer. New output and generation checkpoints are isolated
under shared-native-pan in the work directory.

### Persistent detail through the opening and the pan

The default native sweep covers the *whole shutter-sampled camera view* from
the first shared-depth reveal on the opening zoom, not just after the pan
starts. Each shared level has one registered, stitched canvas. Its opacity
comes from the strongest zoom reached so far: reveal it smoothly during the
approach, then leave it in the scene during pullbacks, pans and returns.
Normal texture sampling handles the apparent detail as the camera moves.
There is no alternate 32x image inserted at an endpoint and no sharp
standalone 32x crop surrounded by a lower-detail parent on the way in.
Old native manifests remain available for comparison, but do not have this
extra coverage; regenerate atlases for the new default.

### Fixed-point depth transitions

A cover followed by a single generated image per depth uses
`AtlasCompositor.fixed_zoom` in the no-atlas camera render. The next image
fades spatially into its parent near its exposed perimeter, instead of
showing a hard square as it approaches the viewport size. The centre keeps
the nominal zoom-based opacity and is unchanged once the tile interior
covers the view. The same pose uses the same blend in either direction;
at 1× the original cover is shown alone. This changes final rendering only:
use the unblended parent images for generation, and keep the existing atlas
compositor for stitched or extended pan areas.

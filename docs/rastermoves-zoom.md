# RasterMoves depth zoom

Enable `rastermoves_zoom` on a `viewport_camera` or `bitmap_camera` node.
The camera, keyframes and DanceRudiments/peak bindings keep their existing
timing. A planned, opaque 2× zoom with a fixed anchor uses integrated
detail by default. Tile streaming remains available for unrestricted pans
and projects with explicit tiled controls.

The `raster_detail` extra supports RasterMoves 0.8.1 through the 0.9 series.
Source-derived ControlNet selection requires **RasterMoves 0.9.1's tiled-refiner
API**; a runtime missing that API fails before inference. Check the matching
release before requesting a new source version from a package registry.
The legacy CPU release matrix retains 0.8.1 compatibility coverage; the new
guidance integration uses a pinned source revision until its stable release.
To run the separately marked `live_raster_weights`
checks, supply the matching local weights through
`FRAMERUDIMENTS_RASTERMOVES_TEST_MODEL` and select
`pytest -m live_raster_weights`.

## Registered overscan fast zoom

For a new fast AI zoom with actual generated overscan images, use the new
`AtlasCompositor.fast_zoom(plan, images)` restores the proven integrated display blend as default. `AtlasCompositor.overscan_zoom(plan, images)` or `fast_zoom(..., compositor="strict")` retains the previous adjacent-only full-viewport renderer explicitly. The original nominal-stack `AtlasCompositor.integrated_zoom` remains unchanged for compatible fixed-anchor image stacks. These native functions accept already-generated
registered images. They do not load weights or perform diffusion, and the
old graph-based renderer, integrated/tiled modes, and frozen jobs keep their
existing behavior. The compositor accepts actual `RegisteredTile` geometry as well as accepted
RGB images and rejects mismatched tile bounds or viewport aspect rather than
resampling a square camera as a rectangle. Use `camera_viewport` for the actual
output aspect. Use `RasterMoves` separately for actual generation; retain
the generation receipts, crop and model identities, and artist review.

The geometry planner doubles each nominal child's **linear world extent**
and native output size, not merely displayed pixels. Its full child world
bounds equal the previous accepted nominal rectangle. The new child nominal
rectangle is its centred half-width/half-height. Only extract the accepted
central crop after the generation/registration/quality gate and pass that
unblended image to the next depth. Never feed any display derivative, future detail or partial patch back to native generation. Integrated *display-only* copies statically match parent edges and carry filtered child detail backwards; root and accepted nominal parentage remain unchanged. The contract applies to the same centred
branch; a pan or shifted branch outside the real footprint must be replanned
with actual coverage, never silently clipped or faded.

For a reference 64× parent nominal 1536² (normalized world rectangle
`[.4921875,.4921875,.015625,.015625]` as x,y,width,height), the generated 128×
child has the same full bounds, 3072² pixels and nominal crop
`[768,768,2304,2304]` as left,top,right,bottom. A 256× child's full bounds
then equal the accepted 128× nominal rectangle. For a rectangular 16:9
display derivative the same geometry applies with actual rectangular world
bounds and doubled native width/height. Do not treat an unregistered legacy
crop as overscan.

```sh
framerudiments-overscan plan --parent-zoom 64 --parent-bounds .4921875 .4921875 .015625 .015625 --nominal-size 1536 1536 --doublings 1
```

The command emits JSON geometry only with explicit parent source dependency.
The equivalent module entrypoint is `python -m framerudiments.raster_overscan_zoom`.
The Python API uses the existing `Rect` type (x0,y0,x1,y1, not xywh):

```python
from framerudiments.raster_pan_atlas import AtlasCompositor, Rect
from framerudiments.raster_overscan_zoom import CameraPose, camera_viewport, plan_overscan_branch

plan = plan_overscan_branch(64, Rect(.4921875, .4921875, .5078125, .5078125),
                            (1536, 1536), 1)
# images is the accepted opaque root crop and actual accepted full-field
# child, both with the exact dimensions specified by plan.depths.
compositor = AtlasCompositor.fast_zoom(plan, images)
# For large stacks pass exact source paths instead of loaded images and
# display_workspace=... with max_display_bytes=... on a verified volume.

# The originating adapter supplies the authored continuous camera at any
# fractional frame time, including both scale and lateral position.
def pose_at(t):
    center, zoom = authored_camera(t)
    return CameraPose(camera_viewport(center, zoom, aspect=16/9), zoom)

proof = compositor.prepare_camera(pose_at, fps=60, first_frame=0, last_frame=252,
                                  apex_frame=120, hold_end_frame=132)
# Every contributing fractional viewport has now passed full-extent geometry
# checks. Render one frame at a time. Native 2× composite/downsample remains
# the owning adapter's output choice and doesn't change the camera clock.
for index in range(len(proof.frames)):
    frame = compositor.render_prepared(proof, index, (7680,4320))
    # stream the single planned high-quality 2× downsample to your encoder
```

For a new fast shot without authored boundaries, the native default entry
points are `compositor.prepare_fast_camera(output_size)` and
`compositor.render_fast_prepared(proof, index, output_size)`. The first uses
four beats push, half beat hold (32 pips, 8 ticks), and four beats pull
when a justified BPM or verified beat grid is available. A 120 BPM clock at
60 fps resolves to 120/15/120 frame intervals; only without a musical clock
it falls back to 2-second / 200 ms / 2-second intervals. At unusually slow
BPM a half-beat hold can exceed 500 ms; author an explicit shorter hold when
needed rather than silently truncating the beat clock. Easing uses an 8/60-second
raised-cosine acceleration/deceleration in log depth per leg. Fractional
exposure interpolates the sampled log-depth path. It uses strict full-viewport coverage and overlapping integrated physical-scale joins, without spin or independently animated patch fades. Static broad/fine edge taper and backward filtered display detail distinguish this restored route from the adjacent-only renderer. The second renders the actual complete viewport at twice the requested
output dimensions, then performs one Lanczos downsample. Pass the final
output dimensions (not the already supersampled dimensions); there is no
hardcoded preview or production resolution. Explicit authored durations,
pose and supersample factor override these defaults. Use `MusicalTiming`
and explicit beats/ticks/pips for music-synchronised boundaries. Existing
`prepare_camera` and `render_prepared` calls retain authored clocks and their
original size contract. The model-free CLI `framerudiments-overscan fast-plan`
accepts the same geometry arguments plus `--output-size W H`, explicit justified `--bpm`, and optional native unit overrides such as `--push-beats`, `--hold-pips` and `--pull-ticks`; it proves the new default camera. For a variable beat grid use the source-bound `MusicalTiming` API. It does not generate detail or qualify a new model.

The example clock is inclusive: 120-frame push, 12 additional held frames,
120-frame return; 253 endpoint-inclusive poses. Keep the actual authored
clock and use consistent camera paths with identical scale weights on both
directions. The integrated default uses the historical opening gate (default 1.25× relative to root), separate static broad/fine matching masks (.22–.93 and .48–.995), backward Gaussian(7,7,.78) residual transport, and overlapping depth intervals (-.93 to +.70 octave for normal levels; final level reaches full weight at the authored endpoint). The physical onset is constrained to the real full-field birth, using the same quintic domain rather than abruptly inserting a patch. Use explicit `handoff_zoom=1.0` for a source-authorized shared-prefix project recipe when applicable; there is no automatic preference change. For partial candidate evaluation declare the actual planned `declared_final_zoom`; do not treat the current candidate as final. The former single quintic adjacent-only ramp remains available via `compositor="strict"`. **Before any nonzero alpha** each
contributing image's real bounds must contain the entire viewport, including
every fractional exposure sample. A missing or clipped layer fails closed
instead of falling back to an invisible patch or background.

The exposure sampler applies 216° shutter (0.60 frame, 10 ms at 60fps),
three temporal subinterval weights 0.26/0.48/0.26, default three midpoint
quadrature evaluations per interval on the actual camera function, and
squared-RGB integration (an approximation, not calibrated colour management).
Gradual quintic sharp restoration takes nine frames at 60fps, rescaled at
other rates; at the exact apex and through the explicit hold only the exact
sharp pose is used. A subtle 16% wide-turn restoration lasts six frames at
60fps; by default it applies to the first/last frame, explicitly pass
`wide_turns=()` to turn that off for an authored alternate. At the first or
last frame, exposure outside the timeline samples the held endpoint. It never
averages already rendered neighboring frames, truncates a depth or adds a
hold. The same proof also validates still-frame draws before any sample.

Machine-readable coverage can be recorded from `proof.manifest()` (JSON
with exact normalized viewport, zoom, shutter times, weights, depth alphas,
geometry and coverage SHA-256). For external camera adapters, construct
`framerudiments.registered-overscan-camera/1` JSON with
`parent_zoom`, `parent_bounds` (xywh), `nominal_size`, `doublings`,
`clock` (fps, first_frame, last_frame, apex_frame, optional hold_end_frame,
samples_per_interval, wide_turns) and `frames` from actual authored poses:
each frame has `frame`, `samples` containing `time_frames`, `weight`,
`interval` (0–2 or null for sharp), `zoom`, `viewport` (xywh).
Run `framerudiments-overscan prove camera.json` to reject incomplete schedules,
wrong weights, or any uncovered positive-alpha view before encoding. This
is geometry-only preflight, not proof that an image generation run succeeded
or every rendered pixel is artist-approved. Bind exact generated assets and
actual native receipts in the owning workflow; verify representative encoded
crossings, apex and reversal afterwards.

For the separately approved generation recipe, use compatible whole-field
SD1.5 Canny structure conditioning with the native checker, registered
learned CPU SPAN and independent SD Turbo filtered-detail output. The model
parameters and generation gates belong to RasterMoves/WorkflowMoves; this
FrameRudiments module only plans and composes their accepted output. No
download, inference, model authorization or media distribution is implied.

## Keep the existing image structure

In the graph editor select an AI zoom camera with a configured refiner, then
open **Keep source structure**. The same panel is available on **AI detail
(no zoom)**. Choose **Source edges (Canny)** to condition denoising on edges from
the existing image. **Tile + source edges** adds a second ControlNet for RGB
detail guidance. **Existing Tile** restores the previous implicit Tile route.
Enabling guidance is explicit; old saved projects retain their original recipe.

The source-edge preset starts with weight **0.75**, denoising window **0–85%**,
and Canny thresholds **100/200**. The dual preset keeps an existing valid Tile
weight, or uses 0.5, through the full window. These are starting settings for
evaluation, not a visual-quality guarantee. Tile and Canny weights are separate;
the legacy `control_scale` does not multiply explicit guide weights.

Add this to a zoom's `rastermoves_zoom.refinement`, or an AI effect's
`rastermoves.refinement`, keeping the project's existing model, prompts, seeds
and other settings:

```json
{
  "refiner": "sd15-tile",
  "offline": true,
  "options": {
    "tile": 512,
    "overlap": 64,
    "controlnets": [
      {"model": "sd15-canny", "scale": 0.75, "start": 0, "end": 0.85,
       "preprocessor": "canny", "canny_low": 100, "canny_high": 200}
    ]
  }
}
```

`refiner` chooses the base family. Explicit `controlnets` replaces its default
Tile network; the example loads one Canny ControlNet. For SDXL use `sdxl-tile`
with `sdxl-canny`. To combine controls, insert
`{"model":"sd15-tile","scale":0.5,"start":0,"end":1,"preprocessor":"none"}`
before the Canny entry. Each selection uses weight 0–2 and
`0 <= start < end <= 1`. Thresholds are integers satisfying
`0 <= canny_low < canny_high <= 255`.

The guide follows the current image at each stage:

| Stage | Source used to derive the guide |
| --- | --- |
| Zoom structure | The current inherited parent crop, reduced to the structure pass size |
| AI reimagine structure | The complete upscaled base entering that pass |
| Fine detail | The shaped image entering the detail pass |
| Detail-only reseeding on a fixed plate | The same cached clean structure image used by the original detail pass |

RasterMoves computes Canny once over that complete working image, before
splitting it into overlapping diffusion tiles. Guide crops and edge padding
match source crops exactly. Source alpha, protection-mask polarity, prompt
interpolation and fractional noise seeds stay on the existing tiled path.
Changing a guide model rebuilds the resident model session; changing a guide
weight, timing or threshold invalidates generated pixels while retaining
compatible model weights.

The existing **5–75% structure ramp is denoising/change strength**. A larger
value permits more change. Guide weight is an independent constraint on the
shapes produced by that change. The 50–75% detail ramp and four extra peak
doublings stay as configured. A depth-tree keyframe that changes refinement
settings creates a new child branch and restarts its ramp as before. Include
the full desired selector list in that branch's refinement options. The guide
window is measured within denoising, not seconds, beats or zoom depth.

This anchors each generation to its immediate source. It cannot recover the
original geometry after an earlier level has already drifted. Strong edges
can restrict newly imagined forms; lower their weight or shorten their window
when the desired change is being suppressed. Source guidance does not guarantee
stable colour: keep or explicitly enable the existing colour-match/structure-lock
controls when appropriate.

Only source-derived Tile or explicit Canny preprocessing is accepted by this
bridge. Depth, pose and segmentation need prepared semantic maps; raw source
RGB is not such a map. The general RasterMoves API accepts those maps, but these
nodes do not introduce guide ports or repurpose mask inputs. Custom editor
recipes and active named profiles remain visible without being overwritten by
the preset form.

Use already provisioned model weights under the owning project's `models/`.
For an 8 GB device, one SD1.5 guide at 512 pixels with explicit CUDA CPU offload
is a useful initial qualification case. Tile + Canny loads two ControlNets;
SDXL and larger tiles need more memory. Automated checks cover geometry,
validation, caches and tiny CPU pipelines. They do not measure pretrained
image quality, render speed or GPU memory on Dragon.

<a id="default-locked-coverage-composited-zoom"></a>

## Locked zoom defaults

- **Whole frame first.** The original artwork is resized as a whole to the
  working parent size, then passes through a true RasterMoves upscale. Each
  subsequent parent is the registered crop of the **unblended** preceding
  generated depth. The step is 2× by default, so each crop is half the width
  and height. Every raster defaults to the viewport dimensions multiplied by
  the step. Set `lod_generated_size` to pin a different compatible size.
- **Structure and fine detail are separate.** A configured refiner first
  edits large forms from a whole-crop thumbnail. Inherited texture is aligned
  to the new structure. A separate prompt-driven pass adds fine detail just
  above the parent sampling limit, rather than replacing the whole image.
  Alpha follows the base. No model, refiner, prompt or weights are selected
  or downloaded automatically.
- **Generation defaults.** [Deep Plateau 75](#plan-a-plateau) ramps structure
  from 5% and detail from 50%, holding both at 75% after seven generations.
  Single-prompt conditioning defaults to 50%. Explicit values take precedence. Upscale
  tiles default to 192 pixels, overlap 20, padding 16 and forced tiling in
  this path. `lod_structure_strength` and `lod_detail_strength` can set a
  project-wide value or use FrameRudiments modulation. A stage-specific
  override takes precedence. Seeds are deterministic and can be authored
  per depth.
- **Integrated display.** Leave `lod_reveal` unset to blend detail across
  fixed-anchor `structure_detail` layers on eligible stacks. Supply a
  camera timeline, a `lod_target_zoom` or a `lod_depth_count` including
  the root. This fixes the final layer before the first frame. The
  renderer supports one to forty doublings and rectangular outputs.
- **Area coverage.** Set `"lod_reveal": "coverage"` to reproduce the
  previous display. A depth covering 25% of the frame is 25% opaque,
  reaching 100% exactly at full coverage. The renderer retains this
  behaviour for transparent layers, custom depth targets, fixed pan
  windows, other step sizes and interactive stacks with no planned end.
  Cadence and tiled rendering keep their own display policies.
- **Check the selected mode.** Read `graph.rastermoves_reports()[node_id]["lod_reveal"]`
  for a locked camera. The `raster_detail` extra now includes OpenCV.
  Older installations without it keep area coverage and report
  `lod_reveal_fallback`. Use `"lod_reveal": "integrated"` to require
  integration and receive an error for incompatible stacks.

These properties go inside `rastermoves_zoom`. For example:

```json
{
  "lod_depth_count": 16,
  "lod_generated_size": [1536, 1536],
  "lod_depth_settings": {
    "1": {"structure_strength": 0.05, "structure_prompt": "flame-lit artwork"},
    "6": {"structure_strength": 0.6, "detail_prompt": "fine copper filaments", "seed": 2033}
  }
}
```

Depth keys are **one-based**: depth 1 is the full cover. Each can override
`structure_strength`, `detail_strength`, `structure_prompt`, `detail_prompt`,
and `seed`. An omitted prompt inherits the configured refiner prompt.

`"strategy": "exact"` requires the locked path and may materialize a
same-aspect Deep Zoom asset; keep large streamed assets in tiled mode.
Integer steps from 2 to 4 require suitable model weights. The first nested
level normally fills the screen at the depth-step zoom; `lod_first_zoom`
can pin another value greater than 1. `lod_new_detail_gain` (default 1.35)
adjusts the fine-texture residual.

For the former screen-filling timed fade plus unprompted opening and exact
area recovery, use `"lod_reveal": "cadence"` and `"lod_generation": "exact_parent"`.
`"strategy": "tiled"` keeps the separate streaming behavior. Auto still
chooses it for moving cameras and explicit old tiled or display-blend knobs.

The [Christmas Tat example](../examples/christmas-tat-zoom/) reproduces the
approved 16-depth zoom from the verified lossless assets, without inference.

## Fixed zoom atlas edges

For a single chain of registered textures, use `AtlasCompositor.fixed_zoom(tiles)`
for display. Each level above the base blends over the outer 23.5% of each
side of its tile. The width stays fixed in tile coordinates as the camera
moves. This keeps the mask steady at a given feature when the tile fills
the frame. The centre still uses projected area to determine opacity.

The same rule applies when constructing an atlas with
`singleton_depth_edges=True`. It leaves stitched levels, expanded pan regions
and explicit join feathers alone. Generate the next depth from the unblended
parent crop so the edge mask never feeds back into the model.

## Integrate the levels of a fast zoom

The locked camera uses the same blend as `AtlasCompositor.integrated_zoom`.
The left view below uses the standalone `fixed_zoom` atlas. The right view
uses the same images and camera with integration enabled. The standalone
comparison is separate from the renderer's `"coverage"` setting.

![Two amber ornaments at 6.98× with the smaller central petals established earlier on the right](media/integrated-zoom.png)

[Watch the silent 60 fps comparison](media/integrated-zoom.mp4).
Follow the small petals in the centre as each ornament grows. The camera
visits amber, jade and then rose at the original amber position. Each visit
takes 0.8 seconds to reach 64× and another 0.8 seconds to return. The two
locations share a wide image. The
[example script](../scripts/render_integrated_zoom.py) constructs the
three stacks with synthetic artwork, so it needs no model weights.

### Prepare one stack per visit

Install the `effect_graph` and `motion_flow` extras for NumPy and OpenCV.
Pass the original 1× image followed by successive 2× crops, each upscaled
back to the same RGB dimensions. Generate every level from its
unblended parent. Keep the model inputs and cache keys separate from the
display copies. The method accepts up to 40 doublings.

```python
from framerudiments.raster_pan_atlas import AtlasCompositor, viewport

# root, child_2x, child_4x and child_8x are equal-sized RGB Pillow images.
anchor = (.29, .37)
atlas = AtlasCompositor.integrated_zoom(
    [root, child_2x, child_4x, child_8x], anchor, handoff_zoom=1.25
)

def draw(zoom, background):
    center = tuple(a + (.5 - a) / zoom for a in anchor)
    return atlas.draw(viewport(center, zoom), (512, 512), zoom, background)
```

The normalized anchor fixes one point of the source at every doubling. A
child's upper left corner in parent coordinates is half the anchor. For
independent pan use the camera's actual world centre in `viewport`. Keep
the view inside the root and travel between distant anchors at low zoom.
Use [continuous camera keys](#keep-the-flight-moving-through-a-tempo-change)
for a beat-timed path.

Set `handoff_zoom` to the wide turn, from 1 inclusive to 2 exclusive. Only
the root contributes there or farther out. Swap atlases at the same world
pose and reuse the **same root pixels**. For a different prompt on the next
push, prepare a separate branch using the
[depth tree](#branch-the-depth-tree-with-a-model-keyframe). Hold that branch
for its entire return. Keep prompts, seeds and parent crops in the generation
record. The atlas only needs the resulting images and anchor.

For a longer shared opening, pass `shared_depth=6` to keep the supplied
1× through 64× images byte-for-byte and start integrating at 128×. Use the
same fixed anchor throughout those inputs. The first child is invisible
through 64×. Prepare at least one child past the shared depth. When
different visits select different points inside a shared 64× image, use
that image as the new root, normalize each anchor to it and divide the
camera zoom by 64.

### How the blend works

At each child, colour eases into the parent's crop a little before fine
texture does. The elliptical blend follows the off-centre anchor. A second
pass works back from the finest image, filtering the new detail and
projecting its difference into the coarser display images with fractional
registration. This pass stops before the root. The native atlas samples
continuous image coordinates and eases opacity in log zoom. The final
level reaches full weight at the peak and follows the same curve in reverse.

To isolate the appearance of new detail, render the **same** current view
twice, with `detail_zoom` set first to the previous zoom and then to the
current zoom. This holds camera sampling fixed. In the
[checkerboard regression](../tests/test_raster_integrated_zoom.py), the
largest mean one-frame change fell from 11.50 to 7.66 channel levels out of
255. The test covers all 96 steps of a 1×–64×–1× move. It also probes both
sides of each doubling, including the last. These measurements describe
this synthetic test. Check the actual footage at the intended cadence too.

Keep `fixed_zoom` for an existing shot that must reproduce its original
appearance. For stitched regions, variable crop geometry or a moving
source, use the [planned camera](#plan-depth-coverage-from-a-keyframed-camera)
and check its coverage separately.

## Retarget depths and pan at a fixed zoom

In a same-aspect `viewport_camera` using coverage and structure/detail
generation, optionally set these properties inside `rastermoves_zoom`:

```json
{
  "lod_depth_targets": {"4": [0.36, 0.3], "6": [0.25, 0.40]},
  "lod_target_zoom": 32,
  "lod_pan_window": {"bounds": [-1, 0, 0, 0], "overlap": 0.25}
}
```

- **Depth targets are relative to the parent.** At each cropped depth, 0
  places that crop against the left/top edge of its immediate parent, 0.5
  centres it, and 1 places it against the opposite edge. Omitted depths use
  the camera anchor as before. Depth 1 always upscales the whole image; its
  target cannot be changed. The camera passes through each registered crop
  on the way in, interpolating position in reciprocal zoom so no pan key is
  needed to reach a different depth target.
- **Target zoom names the last generated level.** It must be a depth
  boundary, such as 32× with 2× steps, and replaces `lod_depth_count`.
  Without a pan window the ordinary nested coverage composite is used.
- **Pan bounds describe allowed viewport positions** relative to the
  original target, in target viewport widths/heights. `[-1, 0, 0, 0]`
  permits one screen left. The camera timeline still uses normalized
  **source** fractions: at 32× use `pan: [-0.03125, 0]` to go one screen
  left, holding `zoom: 32`. Stop changing zoom before changing pan.
- **The generator branches from the closest usable ancestor.** It first
  builds the original route to the target, then finds the deepest earlier
  image containing the entire swept viewport, including the viewport
  footprint at every allowed endpoint. From there it crops and upscales
  again at each depth, sharing intermediate crops where possible. There is
  no stretch, blank fill or switch to a shallower raster under the moving
  camera. Out-of-image requests and pans outside the authored window are
  reported as errors instead of silently clamped.
- **Overlaps use smooth, premultiplied weighting** with no second model
  pass per frame. The minimum requested overlap is 25% by default and can
  be set from 5% to 75%. This blends seams, but stochastic refinement can
  still make different structures in neighboring tiles. Spatial seeds are
  tied to crop position, never render order. The tile set is built ahead
  for the current input and model settings and reused on seeks. Large walks
  can be memory- and inference-intensive. Set optional `max_tiles` inside
  the pan window to reject a map that exceeds your chosen tile budget before
  inference, or split a large walk into shots.

The [32× left-pan example](../examples/raster-pan/) shows the full camera
timeline and inspectable generation report. This opt-in path isn't the
streaming Deep Zoom camera; keep using `tiled` for moving around an
unbounded or streamed source. Fixed zooms without the new options retain
their previous framing and display.

## Plan depth coverage from a keyframed camera

Use a [camera timeline](fractal-library.md#camera-flights-pan-and-zoom) with
absolute source coordinates, for example:

```json
"field_camera_timeline": {
  "clock": "output_seconds",
  "keyframes": [
    {"at": 0, "center": [0.45, 0.40], "zoom": 1},
    {"at": 4, "zoom": 32},
    {"at": 5, "center": [0.45, 0.40]},
    {"at": 8, "center": [0.41875, 0.40], "zoom": 32},
    {"at": 11, "center": [0.41875, 0.43125]},
    {"at": 13, "zoom": 16}
  ]
}
```

`center: [x, y]` is measured from the top left of the source in fractions
(`[0.5, 0.5]` is its midpoint; positive y looks down). A key can set
the centre, the zoom, or both. The tracks interpolate between their own
keys and hold their last value. Repeat a value at two times for a hold.
Here the 32× path moves one viewport left and one viewport down on a square
viewport. Legacy relative `pan` remains supported, but don't mix it with
absolute `center` keys in the same timeline.

With `rastermoves_zoom` enabled, `auto` uses the timeline strategy when
it finds a `center` key. Specify `"strategy": "timeline"` to opt in for
legacy relative-pan or zoom-only tracks too, without changing fixed-stack
defaults. Both viewport and bitmap cameras support this strategy.

The planner works out a conservative swept area in each generated zoom band
from the entire camera curve, including between-key positions and return
passes. It keeps separate regions for disconnected visits, including hard
cuts, and adds the parent tiles, model padding and stitching overlap each
region needs. No manual `lod_pan_window` is needed. Additional live
overrides of the camera geometry aren't supported in this mode; author
them as keys. Model controls remain separate. Each new tile uses the
unblended parent rather than the opacity currently on screen. Native pixels
are still displayed at or below the 1:1 sampling limit.

By default tiles are generated on demand within the planned path. Use
`"lod_prebuild": true` to generate the complete finite path for the current
source and model settings on the first render and keep its tiles resident,
which can use more memory. Inspect `timeline_depth_coverage` for the zoom
and normalized source bounds at each depth and `timeline_prebuilt_tiles`
for the eager tile count. For long or animated sources, prefer on-demand
generation or split the path into shots.

To use the structure/detail passes on these tiles, set
`"lod_generation": "structure_detail"` or supply the independent strengths
or `lod_depth_settings`, with an integer depth step and matching model output
scale. Depth 1 in this strategy is the first tile level above native, not
the full-frame pre-upscale used by the fixed-stack strategy.

See the [timeline example](../examples/raster-pan/timeline-graph.json). The [continuous Christmas Tat flight](../examples/christmas-tat-continuous-pan/) rebuilds a smooth ping-pong camera flight from the cover and camera keys, generating both endpoint depth stacks and the full transit coverage without a pre-rendered underlay.

## Choreograph the camera to the beat

![The same circuit-board flight with base keyframes at left and beat-driven pan and zoom at right](media/ai-zoom-on-the-beat.png)

[Play the 60 fps comparison with a beat click](media/ai-zoom-on-the-beat.mp4).
Both flights share the same camera keys and RasterMoves model. The right
camera pulses on each click and sways as the grid goes from 120 BPM to
100 BPM.

Use the project clock's BPM and source-time origin for a steady track, or
its saved source-bound beat grid for a track that changes tempo. Set the
camera timeline clock to `source_beat` to put camera keys on those beats
and replay the same shot when the source repeats. Use `beat` for a flight
that progresses across source repeats. Motion bindings can use either clock
independently. A camera authored in seconds defaults its motions to
`source_beat`.

On a planned RasterMoves camera (`strategy: timeline`, or `auto` with
absolute `center` keys), add up to three bindings to the timeline:

```json
{
  "clock": "source_beat",
  "keyframes": [
    {"at": 0, "center": [0.44, 0.51], "zoom": 2},
    {"at": 4, "center": [0.53, 0.49], "zoom": 4},
    {"at": 8, "center": [0.58, 0.48], "zoom": 8}
  ],
  "motions": [
    {"target": "zoom", "axis": "y", "amount": 0.25,
     "motion": {"kind": "named", "pattern": "beat_four_floor_bounce"}},
    {"target": "pan_x", "axis": "x", "amount": 0.08,
     "motion": {"kind": "named", "pattern": "sway", "rate": 0.5}}
  ]
}
```

Choose `pan_x`, `pan_y` or `zoom` once each. The selected native axis
is limited to ±1, then multiplied by the signed `amount` (−1 to +1).
For zoom this is measured in stops, so a +1 sample at amount 0.25
multiplies the base zoom by 2^0.25. Both pan axes use a fraction of the
corresponding source dimension divided by the base zoom, keeping the
excursion proportional to magnification. Interpolation between the
native 64-pip samples is enabled by default. Use `origin_beat`,
`phase_beats` and `rate` to align the pattern to the desired accent.

The tile planner covers the full authored motion range, including depths
just beyond the base flight. Keep the excursion small if prebuilding
tiles, and leave room near the source boundary to avoid transparent edges.
Model keyframes still take their parent depth from the base flight,
so a zoom pulse cannot move a branch point or restart
the strength ramp.

### Keep the flight moving through a tempo change

![The same flight through three coloured rings with standard interpolation at left and continuous motion at right](media/smooth-ai-camera.png)

[Play the 60 fps comparison with the variable-tempo soundtrack](media/smooth-ai-camera.mp4).
Both sides use the same camera keys, motion patterns, image and local model.
The right flight adds continuous camera and beat interpolation, smooth native
samples and hybrid detail blending. All eleven beat markers stay on the same
source frames.

On an absolute-centre flight, set `field_camera_timeline.easing` to
`"continuous"` for continuous per-axis velocity through neighbouring
continuous segments. Zoom is interpolated in log space. Each segment stays
between its authored endpoints, so the planned tiles still cover the path.
Holds and reversals come to rest. A key with `"easing": "step"` still cuts.

Set `"beat_interpolation": "smooth"` on the timeline to remove abrupt
velocity changes between irregular beat markers. The project clock still
places every saved beat at exactly the same source time. Between markers the
camera phase varies continuously, so unmarked subdivisions can move slightly.
This setting only affects the camera and its model keys. Use the default
`"linear"` if you want evenly spaced subdivisions within each beat interval
or need a tempo change to act as a sharp cut. A fixed BPM clock gives the
same phase with either interpolation.

For a more gradual accent, add `"interpolation": "smooth"` to a motion
binding. It keeps every native DanceRudiments sample while removing velocity
jumps at the 64-pip sample boundaries. The default is linear interpolation.
Choose `"step"` for deliberately held samples. On the same binding you can
set an intensity envelope in beats:

```json
{
  "target": "zoom",
  "axis": "y",
  "amount": 0.25,
  "clock": "source_beat",
  "interpolation": "smooth",
  "gain_keyframes": [
    {"at": 0, "gain": 0},
    {"at": 2, "gain": 1},
    {"at": 6, "gain": 1},
    {"at": 8, "gain": 0}
  ],
  "motion": {"pattern": "beat_four_floor_bounce"}
}
```

Gains range from 0 to 1 and multiply the signed amount. They ease between
keys and hold their endpoints. They follow the binding's beat clock before
the native pattern's rate and phase transforms. Give the first and last key
zero gain for an accent that enters and leaves gently; a source-beat envelope
repeats with the same audio section. The planner bounds the maximum gain.

### Avoid detail pops on rhythmic pullbacks

For a planned timeline that already uses a frame fade, set
`"lod_blend_mode": "hybrid"` in `rastermoves_zoom`. The frame fade still
spreads a reveal over `lod_blend_frames`, while `lod_blend` sets how
gradually the finest layer approaches zero near its zoom boundary. The
camera can reverse or revisit that boundary without a sudden drop in detail.
Existing projects use `"frames"` unless they opt in. With no frame fade,
the renderer already uses the current zoom to blend neighbouring depths.

## Standard workflow for prompted camera flights

Use the [native prompted cover flight](../examples/prompted-cover-flight/) for
prompt changes during zoom and pan. Its centred camera timeline plans swept
coverage, and its depth tree changes only new child detail. Do not composite
separate prompt crops over the base layer. Use the integrated renderer for a
locked camera and planned timeline coverage for a moving camera.

## Branch the depth tree with a model keyframe

Use `depth_tree` inside `rastermoves_zoom` when a model change should affect
only new zoom detail. This is different from `timeline`, which changes the
model settings for the whole stack evaluated on the current frame.

```json
{
  "depth_tree": {
    "clock": "output_seconds",
    "keyframes": [
      {"at": 3.0, "set": {
        "prompt_strength": 0.9,
        "refinement": {"options": {
          "prompt": "Celtic knot", "seed": 39, "strength": 0.55, "steps": 12
        }}
      }},
      {"at": 7.5, "set": {
        "refinement": {"options": {"prompt": "fractal copper filaments", "guidance": 4.0}}
      }}
    ]
  }
}
```

Define the base session and refiner as usual. Sparse settings accumulate:
the second key above changes the prompt and guidance, keeping seed 39 and
12 steps. A bare `prompt_strength` in a depth-tree key targets **structure**:
it is shorthand for `lod_structure_strength`, the amount of large-shape
change. It does not override `refinement.options.prompt_strength`, the
native model's prompt-conditioning setting, or `lod_detail_strength`.
Use per-depth `structure_strength` values for a ramp across the first few
generated images, then set `lod_structure_strength` as the value to hold.
Each effective model-setting change restarts the strength ramp. For example,
after a prompt change at 64× with 2× depth steps, 128× takes strength row 1,
256× takes row 2 and 512× takes row 3. The shared 64× parent keeps its old
settings. A repeated identical setting or a camera reversal alone does
not restart the ramp. Seeking resolves the same settings in either direction.

Both the built-in structure ramp and authored `structure_strength` and
`detail_strength` rows use this local position. Fixed strengths stay fixed.
Seeds and per-depth prompt overrides keep their absolute depth. Custom
generators should use `lineage.settings(depth)` for the resolved stages and
`lineage.config(depth)` for the model session and native refiner options.
Use `lineage.key(depth)` to validate cached images.
Keys can also change model or refiner IDs, model file/pin, device,
precision, scheduler, tiling options, and per-depth structure/detail
settings. A nested `null` clears an inherited option (for example an old
`session.model_file` when switching to a catalogue model; clear its
`model_sha256` pin too). Explicit per-depth overrides still take precedence.

The key uses the current depth required by the authored camera at `at`.
That depth and its ancestors remain unchanged; each deeper crop takes the
actual unblended pixels from its parent and uses the new model settings.
While holding the same zoom, the key does not swap the picture. Integrated
zoom plans all shared depth boundaries before playback. Each section
keeps its finer detail on its own side of the shared parent. On the
fixed coverage path, already-visible lookahead detail blends into the new
branch as the camera reaches the next depth. Once that blend completes,
pulling back does not undo it. Seeking reconstructs the same tree for the
requested time. Cache identity includes the full sequence of ancestors.

Both fixed zooms and the on-demand tile path support this. Use an authored
`field_camera_timeline` on the same clock, in `hold` mode (you can keyframe
an out-and-back or a ping-pong explicitly). Live overrides of that camera
or its RasterMoves settings, the separate model `timeline`, eager tile
prebuild, a manual `lod_pan_window`, and regional fade are not supported in
branch mode. For pan coverage use `strategy: "timeline"` instead of a
manual window. Switching models must not change the effective upscale
geometry; choose matching scale and compatible model weights. For
stage-specific overrides on the tiled path, enable
`lod_generation: "structure_detail"` on the base timeline configuration.
Use a stable source image when you want unchanged parent pixels across
frames. Reports list the active keyframes' parent depths in `depth_tree`.

## Tiled strategy

**Tiled RasterMoves is not initialized at or below native 1:1.** Frames on this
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
    "strategy": "tiled",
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

### Depth spacing versus model scale

Set `rastermoves_zoom.depth_step` (1.25–4, default 2) to control the
geometric spacing of generated depths. A smaller step creates more genuine
model passes over the same zoom range after the native 1:1 cutoff. For
example, 64× beyond the cutoff spans three 4× levels, six 2× levels, or
eleven 1.5× levels. The authored camera path and frame count do not change.
Denser levels cost more inference and can make more of the fades overlap.

These settings are independent:

| Setting | What it controls |
| --- | --- |
| `session.model` | Choose the model, including its actual native factor. `session.native_scale` describes custom weights; do not use it to relabel a 4× checkpoint as 2×. |
| `depth_step` | How much each generated level increases pixel density. Static per camera so seeks and caches all use the same grid. |
| `upscale.scale` | RasterMoves output factor per crop. Defaults to `depth_step`. RasterMoves runs its native model first, then uses Lanczos if its output needs resizing. |

For a 4× model running at native scale but supplying 2× intermediate levels:

```json
{
  "depth_step": 2,
  "session": {"model":"4x-SPANkendata", "backend":"onnx"},
  "upscale": {"scale":2},
  "lod_blend_frames":15,
  "lod_feedback_mode":"full"
}
```

For a native 2× model use the same 2× depth and output settings, and select
an installed 2× model, or point `session.model_file` to 2× ONNX weights
with `session.native_scale: 2`. Set both step and output scale to 1.5 for
even more intermediate levels. A different sizing control
(`width`, `height`, `long_edge`) must still return at least the requested
step on both axes (rounded to whole pixels); a larger output is normalized
onto the depth grid after refinement. A model weaker than the requested
step requires a refiner, as does a 1× model.

`lod_feedback_mode: "full"` uses the previous generated level at full
strength as model input without changing its on-screen fade. The default
`"visible"` still feeds back the visible composite during overlapping
fades. RasterMoves' GUI catalogue controls and CLI batch, tracing, output
format and comparison actions are not per-tile inference controls.

`tile_size` is the graph's even tile size, `context_pad` is parent-pixel
inference context, `seam_blend` is child-pixel overlap, and `lod_blend`
is the fraction of a depth interval to crossfade (an octave at the default 2× step). These differ from native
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

## Keyframe the model settings or drive them with music

The camera timeline still owns zoom, pan, anchor and drift. Add a separate
`timeline` inside `rastermoves_zoom` for the inference settings:

```json
{
  "mix": 0.35,
  "upscale": {"scale": 2},
  "refinement": {
    "refiner": "sd15-tile",
    "options": {"strength": 0.18, "steps": 36, "seed": 42}
  },
  "profiles": {
    "clean": {"refinement": null},
    "ink": {
      "refinement": {"options": {"prompt": "fine engraved lines", "seed": 20}}
    }
  },
  "timeline": {
    "clock": "source_beat",
    "mode": "hold",
    "keyframes": [
      {"at": 0, "set": {"profile": "clean", "mix": 0.25, "upscale.scale": 2}},
      {"at": 8, "easing": "smoothstep", "set": {"profile": "ink", "mix": 0.4}},
      {"at": 16, "set": {"mix": 0.72, "upscale.scale": 4, "refinement.options.strength": 0.35}}
    ]
  },
  "quantize": {"mix": 0.05, "upscale.scale": 0.25}
}
```

The four clocks are `beat`, `source_beat`, `source_seconds` and
`output_seconds`, with hold, loop or ping-pong. Properties form independent
sparse tracks: before the first key, use the authored setting; between keys,
interpolate numeric values and hold categorical ones. Model profiles are
atomic choices, not text interpolations. A profile can override the
RasterMoves model, local weights and checksum, backend, prompts, all the
refinement controls, and the alpha behaviour. `base` refers to the authored
settings outside `profiles`. A profile may remove refinement with
`"refinement": null`; its refinement tracks are inactive while it is selected.
If a profile changes a pinned model or mask, supply the matching new
checksum (or explicitly remove the inherited optional pin with null).
No parameter or profile change can start inference before native 1:1.

Add ordinary `effect_graph_controls` bindings using the same property paths
with the `rastermoves_zoom.` prefix. For instance, when the saved peak pulse
is high, add up to 0.25 to the current keyframed contribution:

```json
{
  "node": "zoom",
  "property": "rastermoves_zoom.mix",
  "axis": "level",
  "range": [0, 0.25],
  "combine": "add",
  "motion": {
    "kind": "analysis",
    "file": {"path": "verified-peaks.json", "sha256": "…"},
    "axes": ["kick"],
    "response": "pulse",
    "threshold": 0.25
  }
}
```

For a named DanceRudiments motion, use e.g.
`"motion":{"kind":"named","pattern":"sway"}` and `"axis":"x"`.
Combine rules still mean set, add or multiply. A binding to
`rastermoves_zoom.profile` takes `choices` such as `["base","ink"]`
rather than a numeric range. Timeline values are resolved before music
bindings. A selected profile supplies the base for any parameter not
specified by the timeline. Combinations must stay within the parameter
range. In particular, leave room above a keyframed blend before adding a
peak. Integer options are rounded after combination; diffusion tile
size rounds to an eight-pixel step.

The discoverable motion paths cover generated contribution, upscaler output
size (the active sizing mode), tile/overlap/pad and alpha options, plus
refiner strength, steps, guidance, control scale, seed, tiling, blending,
colour match, protection-mask feather, scheduler and VAE tiling.
Use profiles for changing filenames, prompt text or backend/runtime
settings; these are not numeric tracks. File and plugin checks remain
unchanged.

### When a new stack is needed

The stack identity is derived from the effective inference settings,
including model and refinement settings, not the frame number. A tile
also depends on the source pixels and its coordinates in that stack.
Changing pan or zoom alone can request different tiles without making
new copies of ones already generated. Changing an inference setting
builds tiles on demand in a separate stack; previously visited settings
can reuse their cached tiles, including after a reverse seek. Optional
`quantize` steps bucket a continuously varying setting after modulation
to reduce render work and shimmer. With no quantization, distinct values
are kept distinct. Real inference can still be expensive, and
pixel-changing controls on every frame can produce visibly changing
generated detail. Keep seeds stable or use held settings where needed.

`mix` is how much of the generated tile replaces the corresponding
plain enlarged parent tile. It is useful even without diffusion. Zero
bypasses RasterMoves. Intermediate values blend in premultiplied RGBA.
`EffectGraph.rastermoves_reports()` reports the active stack identity,
added tiles, model calls and tile cache hits for the current sample.
The music study uses a pinned ONNX upscaler and audibly timed **synthetic**
clicks; it does not require diffusion weights.

```sh
python integration/render_rastermoves_motion_study.py --config zoom.json \
  --font /path/to/font.ttf --output reactive-zoom.mp4
```

## Independent seeds and structure lock

In each profile, use `upscale.seed` for a stochastic super-resolution
backend and `refinement.options.seed` for the post-diffusion workflow.
Both are unsigned 63-bit integers. They are independent: changing one
does not change the other's root seed. In graph bindings, the paths are
`rastermoves_zoom.upscale.seed` and
`rastermoves_zoom.refinement.options.seed`. The settings timeline uses
the equivalent paths without the prefix. Use `"easing":"step"` on a seed
key to keep an exact seed until the next key; use continuous keys or
peak/rudiment bindings intentionally when you want the seed to change
as the music progresses. The graph retains full integer precision for
seed offsets, even near the upper limit. Use a JSON editor that preserves
63-bit integers when authoring those unusually large values.

The companion RasterMoves seed patch adds the native upscaler hook.
Apply it to RasterMoves and install that checkout before requesting
an **upscaler** seed in FrameRudiments. Existing projects without the new
upscaler seed, including projects that only set the diffusion seed,
still work with the previous RasterMoves runtime. The standard ONNX and
Spandrel adapters do not consume an external seed. The report says it
didn't apply; with built-in backends and external plugins off, changing
that unused seed does not rebuild tiles. A seed-aware external backend
uses a local generator; FrameRudiments never sets process-global RNG state.

```json
{
  "seed_scope": "spatial",
  "structure_lock": 0.85,
  "structure_radius": 4,
  "upscale": {"seed": 407},
  "refinement": {
    "refiner": "sd15-tile",
    "options": {"seed": 823, "strength": 0.15, "steps": 40}
  }
}
```

`seed_scope: "shared"` preserves the previous behaviour. For
`"spatial"`, each enabled stochastic stage derives its seed from its
root, octave and integer zoom-tile coordinates, without the frame
number. The same tile gets the same seeds when panning away and back
or seeking in reverse. Moving a root seed changes that stage's noise
pattern. Deterministic rendering can still depend on model, precision,
device and tile geometry; a seed is not a guarantee across those changes.

**Structure lock** is optional and off by default. It keeps generated
fine detail but pulls broad colour and shape toward the parent image,
reducing drift over repeated enlargement. `structure_lock` ranges
from 0 to 1, and `structure_radius` is in child-tile pixels. It respects
the alpha selected by RasterMoves and uses an extra filter halo to
reduce seams. Drive these with the same keyframes or motions if desired.
This is a constraint on synthesis, not a claim of real recovered detail.
The original pixels below and at native 1:1 remain untouched.

To compare unlocked and locked generation with the same model, pass
the unlocked settings as `--comparison` to
`integration/render_rastermoves_zoom_study.py` and the locked settings
as `--config`.

## Prompt and embedding choreography

Use the RasterMoves prompt-morph update with the bundled SD1.5 Tile or SDXL Tile
refiner. Set `refinement.options.prompt` and `refinement.options.prompt_to`
(e.g. `"fractal"` and `"knot"`) and animate
`refinement.options.prompt_mix` from `0` to `1`. Mix is a numeric track:
it can use the timeline clocks, easing, quantization and ordinary peak or
DanceRudiments motion bindings. For a hard change, keyframe the prompt text
directly. Text tracks hold their last value rather than interpolating
characters. The same applies to `negative_prompt` and `negative_prompt_to`.

Keep the seed and other settings fixed to isolate a prompt morph. Each
sample uses the selected model's text conditioning, not a pixel crossfade.
No external embedding files are loaded. A changed mix may rebuild generated
tiles; nothing changes the native bitmap before the 1:1 cutoff.

### Drive independent strengths from music

`prompt_strength` drives the starting text; `prompt_to_strength` drives its
target. An unset strength follows the ordinary crossfade: `1 − prompt_mix`
for the first and `prompt_mix` for the second. Explicit strengths do not
renormalize. Both zero use an empty positive prompt; both one apply both
positive contributions. The separate negative prompt still follows
`prompt_mix`; neither strength changes sampler denoising or CFG.

Example project bindings for the `zoom` node, assuming it has
`refinement.options.prompt: "fractal"` and `prompt_to: "knot"`:

```json
{
  "effect_graph_controls": [
    {
      "node": "zoom",
      "property": "rastermoves_zoom.refinement.options.prompt_strength",
      "motion": {"kind": "named", "pattern": "sway"},
      "axis": "x",
      "range": [0.3, 0.9],
      "combine": "replace"
    },
    {
      "node": "zoom",
      "property": "rastermoves_zoom.refinement.options.prompt_to_strength",
      "motion": {"kind": "analysis", "file": {"path": "peaks.json", "sha256": "…"}, "axes": ["peak"]},
      "axis": "level",
      "range": [0.05, 1.0],
      "combine": "replace"
    }
  ]
}
```

Both controls also accept timeline keys and quantization. Keep the seed
fixed if you want to hear and see how each input affects the prompt, rather
than introducing a new noise realization every frame.

The refiner runs after the upscaler on **every newly generated child tile**,
not once on the final camera image. Its result, after optional structure
preservation and mix, becomes the parent data for deeper levels. This applies
both to fixed prompts and to prompt strengths resolved for the current frame.
At or below the native cutoff, neither model is initialized. Cache hits reuse
previously refined tiles without rerunning the refiner.

For diagnostics, depth `1` is the first 2× generated grid beyond the
original pixel grid. Reports include `new_tiles_by_depth`,
`new_refined_tiles_by_depth` (actual non-bypassed generative refinement
in this sample), and `total_refined_tiles_by_depth` (all rendered samples
and profiles in this graph, including any regenerated tiles).

For direct text conditioning on the evolving source tiles, configure a native
refiner in the same `rastermoves_zoom` node as the upscaler. For example:

```json
{
  "session": {"model": "4x-SPANkendata", "offline": true},
  "refinement": {
    "refiner": "sdxl-tile",
    "device": "cuda",
    "precision": "fp16",
    "offload": "model",
    "offline": true,
    "options": {
      "prompt": "fractal",
      "prompt_to": "knot",
      "prompt_strength": 0.5,
      "prompt_to_strength": 0,
      "strength": 0.3,
      "seed": 2027
    }
  },
  "seed_scope": "spatial",
  "residency": "resident"
}
```

Change the two strengths for the opposite variant, or animate them with
timeline or motion controls. The fixed upscaler supplies the resized pixels;
the selected diffusion model receives **those pixels and the prompt**
together on each pass. There is no separate prompted reference image or
overlaid video track. If a model rejects a tile, the native path propagates
the error instead of silently substituting an unprompted tile.

The camera requests all intersecting generated tiles and sampling halos before
reading any region beyond native 1:1. An uncovered pixel inside the grid is an
error, not a black sample or a reason to stretch a neighboring tile. This is
distinct from intentionally transparent pixels and from the transparent border
outside the original image bounds.

## Fade new depths over output frames

Set `"rastermoves_lod_blend_frames": 12` at the project root for a 12-frame
reveal of every new generated depth. An individual camera can override it
with `"lod_blend_frames": 12` inside its `rastermoves_zoom` settings. Both
allow 0–120. Zero keeps the previous zoom-distance fade (`lod_blend`); one
selects the requested depth immediately.

The fade uses the encoded project frame clock, not preview speed or the
temporary motion-blur subframe rate. It resolves past camera requests from
the project rather than from playback history, so rendering or seeking out
of order produces the same result. If the camera crosses more than one new
depth during a fade, their reveals overlap; older and newer levels are all
aligned to the **current** camera pose. When zooming out it never requests
extra depth from a previous close-up. At or below native 1:1 this still
uses only the original source pixels, with no model calls.

Standalone graph callers using a multi-frame fade supply
`lod_history(node_id, count)`: return the previous `count` absolute zooms,
newest first, excluding the current sample. Use zoom 0 for frames before
the project begins. The compositor supplies this automatically.

Each newly reached depth starts its **own** reveal. In the default
`lod_feedback_mode: "visible"`, if another depth becomes available before
the first reveal finishes, the next upscaling pass uses the previous
output frame's **visible blend**, sampled in the new
tile's world coordinates. It does not jump to the still-hidden fully
generated tile. For example, if the parent was showing 35% of depth 2 and
65% of depth 1 just before depth 3 appeared, those are the weights in the
pixels supplied to the model for depth 3. This is an internal tile
composite, not a screenshot, a separate generated image, or an overlay. Use `lod_feedback_mode: "full"`
to keep those same fades for display but feed the full preceding level
back into RasterMoves.

The compositor resolves first-entry weights from the camera timeline and
uses them again when seeking. Returning to a generated depth does not
reroll its imagery. `lod_feedback_depth_weights` in the report shows the
parent blend recorded for each depth. Standalone callers using a frame
fade with visible feedback or regional reveal must provide history back
to output frame zero (or a precomputed `lod_feedback` provider accepting
the keyword `depth_step` when it differs from 2). A full-frame fade with
full feedback only needs the recent frames for display.

### Let new detail appear inside the frame first

On a locked camera, set `"lod_region_pixels": 512` in `rastermoves_zoom`
alongside the project-level 15-frame fade. New detail then begins in a
feathered region around the fixed anchor as soon as that region spans at
least 42% of the larger view dimension, rather than waiting for it to fill
the frame. The rest of the frame keeps the coarser image. Each region has
its own fade clock and expands on screen as the camera zooms. With visible feedback, overlapping regions feed exactly their visible
opacity and footprint into the next depth's parent crop. `visible_depth_opacity` reports the regional strengths
before applying the pixel-by-pixel feather.

This mode needs at least two fade frames, a fixed in-image anchor and no
pan or drift. It never starts generation at or below native 1:1. Leaving
`lod_region_pixels` unset retains the full-frame blend.


### Add detail without replacing the underlying view

Set `"lod_composite": "detail_only"` and `"lod_feedback_mode": "full"`
in `rastermoves_zoom` to retain the existing frame and add only fine
luminance variations from each depth. This works with regional reveals,
frame-timed fades and the zoom-distance fade. `lod_detail_gain` sets
the amount (0–4, default 1.65); 0 returns the original view. The default
`"lod_composite": "replace"` is the existing colour/alpha crossfade.

Detail is extracted in the generated layer's own pixel grid before
projection, with preserved underlying coverage and reduced contribution
where a new edge would cancel a strong existing edge. The mode does not
carry the new layer's broad colour, change the fade clock, or change any
model inputs. It leaves native pixels untouched until the native cutoff.
Depending on the source, preserving the older texture and colour can
look quite different from a replacement fade.

Set `"lod_composite": "overlay"` (also with full feedback) for the
standard RGB Overlay blend. It multiplies where the underlying channel
is dark and screens where it is light; incoming mid-grey is effectively
neutral. The incoming layer's footprint and fade control where and how
strongly it applies. Set `lod_overlay_opacity` (0–1, default 1) to cap
each depth’s Overlay opacity; lower values reduce colour buildup across
many levels. Unlike detail-only, this can change the underlying
colour and contrast and is not guaranteed to preserve every fine edge.


For Overlay without most of the colour drift, also set
`"lod_overlay_detail": true`. That keeps the same Overlay blend math but
feeds it a neutral-grey luminance band instead of the full colour tile.
`lod_detail_gain` controls the input texture contrast for this variant.

## Plan a plateau

The default schedule applies to structure/detail generation. Fixed stage
strengths, explicit refiner strength for detail, and per-level overrides
retain their precedence. Seeds remain tied to the physical depth.

| Generation | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8–11 and later |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Default structure | 5% | 15% | 25% | 37.5% | 50% | 62.5% | 75% | 75% |
| Optional curved structure | 5% | 26.4% | 43.9% | 57.5% | 67.2% | 73.1% | 75% | 75% |
| Detail for either curve | 50% | 55% | 60% | 65% | 70% | 75% | 75% | 75% |

```python
from framerudiments.raster_depth_generation import plateau_profile, plateau_target

zoom = plateau_profile()  # or plateau_profile(curved=True)
zoom.update(strategy="exact", refinement={"refiner": "sd-turbo",
                                          "options": {"prompt": "painted glass"}})
end_zoom = plateau_target(parent_zoom=64)  # 131072
```

Use `zoom` as the camera's `rastermoves_zoom` and `end_zoom` as the last
camera key's zoom. A 64× shared image leads to a first child at 128×,
peak structure at 8,192× and four more generations ending at 131,072×.
Each doubling needs a new image. With no parent, the 1× root counts as
generation one and the endpoint is 1,024×. The planner accepts a longer
hold via `extra_levels`. It leaves explicit camera paths, durations and
reversals under author control. The curved option uses quadratic ease-out
rounded to 0.1 percentage points. Only the structure values change.

To reproduce the previous implicit schedule on an older project, set
`lod_structure_strength` to 0.55 and `lod_detail_strength` to 0.50, with
one-based `lod_depth_settings` structure values of 0.05, 0.175, 0.30,
0.425, 0.55 and 0.60. Keep any original overrides and refiner settings.
Rebuild implicitly configured stacks when moving between versions.


### Native output monitoring

RasterMoves publishes accepted generated depth crops; FrameRudiments does not
republish these source images. The native compositor publishes completed
rendered camera previews (first, at most once per second thereafter, and last)
using its own producer socket. Each prepared coverage proof and output size
tracks distinct successfully rendered frame indices in one measured progress
card. Repeated indices are not counted twice; partial sequences remain partial.
A failed frame does not emit a completed preview or advance the count.
Geometry `plan` and `prove` commands do no model or image work and do not
publish generated-output notifications.

VibeFlow 0.3.4+ provides native progress cards; older source environments retain
bitmap/file delivery and log a clear missing-progress diagnostic. Producer
and running tray must use a compatible local registry and version: an older
0.3.0 tray does not discover a newer producer simply because both run on the
same desktop. In headless environments set `VIBEFLOW_AUTOSTART=0` to suppress
tray startup without disabling the producer socket. No workflow automatically
installs or restarts the tray. Notifications are best-effort and not evidence
of delivery, rendering correctness, encoding completion or artist approval.


For authored camera holds and push/pull boundaries, prefer beats when BPM
or an actual beat map is available. The native compositor accepts
`timing=project.timing` in `prepare_camera`, explicit unit objects at
`first_frame`, `apex_frame`, `last_frame`, `hold_end_frame`, and optional
`hold_duration={"beats":"1/2"}` in place of `hold_end_frame`. Explicit
positions round once at the actual output clock; the hold span resolves at
the apex. Keep the physical shutter at its specified frame/exposure
interval. Native proof manifests retain the resolved integer boundary clock
and actual fractional camera samples. Use the timing CLI to derive and
record those resolved boundaries when authoring standalone proof JSON.


## Generic reviewed recursive image pyramid

For arbitrary images and new recognizable structures at each deeper level,
use RasterMoves' `semantic-pyramid-*` planner, bounded native layer and review
entry points. Each whole-field child is generated from its exact previous
accepted unblended nominal crop with authored semantic prompts and explicit
structure/detail settings, not an accumulated UV texture or localized image
patch. A technical receipt alone is insufficient; actual semantic and
registration review is required before the next depth.

Validate a complete reviewed chain and prove the camera without generation:

```
python -m framerudiments.semantic_pyramid --root accepted-root.png --workspace reviewed-pyramid --output-size W H --bpm KNOWN_BPM
```

Use the public `framerudiments.semantic_pyramid.open_reviewed_pyramid`
context manager to render the same actual reviewed registered images:

```python
from framerudiments.integrated_full_field import open_reviewed_integrated_pyramid
with open_reviewed_integrated_pyramid(root_path, workspace, display_workspace,
                                     max_display_bytes=verified_disk_budget) as compositor:
    proof = compositor.prepare_fast_camera(final_output_size, timing=verified_timing)
    for index in range(len(proof.frames)):
        frame = compositor.render_fast_prepared(proof, index, final_output_size)
        # deliver/encode the frame using the owning renderer and its notifications
```

The consumer verifies exact root, native layer/plan/structure/tile receipt
hashes, reviewed motif acceptance, full/nominal pixel identity and immediate
parent lineage. A bounded two-layer cache loads actual RGB overscan images,
not all deep layers at once. The restored integrated display uses the same strict full-viewport geometric proof and physical exposure. Static parent-matched display preprocessing is not an independently timed patch mask; raw reviewed source and generation parentage remain immutable. `open_reviewed_pyramid` remains the strict raw-chain geometry/provenance proof route. The beat-first fast clock, actual 2x composite
and single downsample apply; explicit authored clocks, output size and camera
pose can instead use existing native preparation APIs. Missing/rejected
layers, changed bytes, clipped geometry or a forged review fail closed. This
is a verified source contract, not a claim that native generation produced
recognizable structures or that full-resolution production resources permit
any requested depth.

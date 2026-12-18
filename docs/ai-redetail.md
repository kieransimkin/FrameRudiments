# AI detail without zooming

Choose **AI detail (no zoom)** in the graph editor’s **Node template** menu.
Connect the image you want to change, such as a scene, a layer, a composite
or the whole frame. The effect keeps the input dimensions, framing and alpha.
For legible text, put captions on a separate branch after this effect.

[Watch the four-second 60 fps comparison](media/ai-redetail.mp4)

![Original skyline on the left, a separate AI pass on each frame in the middle and motion-tracked detail on the right](media/ai-redetail.png)

Actual output from the [comparison script](../scripts/render_ai_redetail_demo.py).
The silent clip moves one pixel per frame. Watch the small windows and stars,
then the centres of the flowers after the cut at two seconds. A post crosses
each scene before the image holds. Both AI views use the same model and
settings. Only the right view carries detail forward.

## Set up a shot

Install the `raster_detail` and `motion_flow` extras plus the selected
RasterMoves backend in the renderer's Python environment. For example, for
the CPU ONNX comparison use
`python -m pip install "framerudiments[raster_detail,motion_flow]==1.13.0" onnxruntime`.
Keep model files in the project's ignored models directory. The editor
template expects the checksum-verified 4x-SPANkendata ONNX weights in the
RasterMoves cache. The example below points directly to the same local file.
Change the relative path to suit your project. The renderer defaults to
offline operation and reports a missing model instead of faking an upscale.

```json
{
  "effect_graph": {
    "nodes": [
      {"id": "frame", "type": "source"},
      {
        "id": "print", "type": "ai_redetail", "inputs": ["frame"],
        "ai_passes": 1, "ai_structure": 1, "ai_detail": 1,
        "ai_promote": 0.3, "ai_stability": 0.86, "ai_mix": 1,
        "rastermoves": {
          "depth_step": 4,
          "session": {
            "model": "4x-SPANkendata", "backend": "onnx",
            "model_file": "models/4xSPANkendata_fp32.onnx",
            "strict_checksums": true, "device": "cpu", "offline": true
          },
          "model_sha256": "7478c40953a5902efd785ef1fe8e07a8bb7e7ee9b1977273550813ceefae6348"
        }
      }
    ],
    "output": "print"
  }
}
```

The example reduces each dimension by four, then reconstructs the frame
with one 4× pass. A 336 × 192 input becomes 84 × 48 and returns to
336 × 192. If the dimensions do not divide evenly, the smaller rectangle
rounds up and the last image is fitted to the exact original size. The whole
image survives. The operation never samples a camera viewport.

For stronger reinterpretation, raise `ai_passes` or choose a larger
`rastermoves.depth_step`. Each generated image feeds the next pass. For
example, three 2× passes start at one eighth of the width and height.
The defaults for a bare node are two 2× passes. Use one to four passes
with integer steps of 2, 3 or 4 up to a total reduction of 64×. Choose
a model with a native scale at least as large as the step. Keep the
reduced dimensions large enough for your model and for recognisable faces
or features. Do not set output sizes or alpha in `rastermoves.upscale`.

## Limit the change to a moving region

Connect the image first. Add one to eight mask inputs from any upstream graph
outputs. A [SAM matte](sam-matte.md) can follow a named subject. Use
`matte_channel: "alpha"` for cutouts and `"luminance"` for opaque greyscale
images. Luminance is weighted by the mask's alpha. White applies the effect.
Set `invert` to true to keep a white subject untouched.

![Editor wiring with a shared scene, a SAM tracker and a masked AI detail node](media/sam-wiring.png)

Use the existing [matte operations](effect-graph-m3-mattes-and-keying.md)
to combine, expand, feather, invert and fade the selection. Modulate
`expand` (−64 to 64 pixels), `feather` (0 to 128 pixels) or `mask_opacity`
(0 to 1) through graph controls. At zero mask opacity the effect covers the
whole image. Set `ai_mix` to zero to turn the effect off. A fully closed mask
bypasses inference and clears history. Partial masks preserve scene context
for reconstruction, so the model still sees the entire frame. Only the final
RGB correction is masked. The original alpha survives, including soft edges.
The next moving frame rejects history from fully protected pixels.

## Reimagine a background

For a dramatic change on a locked camera, connect the scene and an inverted
subject mask to AI detail. In **Generation and background**, choose
**Reimagine shapes and colour** and **Fixed background**. Describe the
scenery, then apply. Keep the subject on its own side of the matte. Check
the fur or hair against both a bright and a dark background.

![The editor set to reimagine a fixed forest background with a scene prompt](media/ai-generation.png)

Add the following settings to the image node from the first example. A
second input named `animal` here comes from a [SAM matte](sam-matte.md) with
`sam_target` set to `squirrel`. Keep the original `rastermoves.session`
and model checksum. Merge the new RasterMoves settings into that object.

```json
{
  "inputs": ["frame", "animal"], "invert": true, "expand": 3, "feather": 0.85,
  "ai_mode": "reimagine", "ai_reference": "plate",
  "ai_mix": 1, "ai_structure": 1, "ai_detail": 1, "ai_promote": 0,
  "rastermoves": {
    "lod_structure_strength": 0.87, "lod_detail_strength": 0.42,
    "refinement": {
      "refiner": "sd15-tile", "offline": true, "strict_checksums": true,
      "options": {
        "prompt": "An enchanted forest with luminous mushrooms and blue ferns",
        "seed": 1842, "steps": 24, "guidance": 7.5, "control_scale": 0.24,
        "tile": 512, "overlap": 64
      }
    }
  }
}
```

Use a RasterMoves install with the selected diffusion backend and its
verified local model cache. The editor adds offline SD 1.5 Tile settings
when you first select Reimagine without a refiner. It preserves existing
refiner, seed and per-depth settings. A depth's explicit prompt overrides
the general scene prompt. A rejected generation stops the render.

* **Enhance** (`ai_mode: "enhance"`) keeps the existing zoom reconstruction
  behaviour. **Reimagine** runs the structure prompt on the enlarged image
  and keeps its whole result. The detail pass can then add higher frequencies.
  Use a nonzero structure strength for a visible change of scene. Equal
  structure and detail gains of 1, full mix and zero promotion reveal the
  complete generated RGB where the mask and source alpha are opaque.
* **Each frame** (`ai_reference: "frame"`) follows moving footage and uses
  `ai_stability` for motion compensation. **Fixed background** (`"plate"`)
  excludes protected pixels when preparing a reduced background, fills holes
  with OpenCV and generates once on the first visible frame. The plate stays
  in screen space. The mask, live input and gains continue changing. No flow
  or stability control moves this image. A fade to zero preserves the plate.
* Render a plate shot sequentially from its start. Set `ai_reset_frames` at
  cuts. A seek, rewind, dimension change, explicit reset or new renderer
  starts a fresh reference. A single-frame preview or independent chunk can
  therefore use different scenery. Use Each frame for a moving camera.

## Crossfade two masks or images

Choose **Crossfade (images or masks)**, connect any two equal-size graph
outputs, then route the result to a downstream layer, mask or effect.
For two tracked subjects, connect both SAM outputs and use alpha on the
receiving node. For two opaque black and white images choose luminance.
The same node blends two full-colour branches with premultiplied alpha.

![Crossfade keyframes in seconds with a smooth rise from zero to 100 percent](media/crossfade-ui.png)

```json
{
  "id": "selection", "type": "transition", "inputs": ["first", "second"],
  "transition_style": "dissolve",
  "progress_ramp": {"keys": [
    {"time": 0, "value": 0, "ease": "smoothstep"},
    {"time": 1, "value": 1}
  ]}
}
```

Zero returns the first input exactly and one returns the second. Halfway
between disjoint masks each subject has 50% coverage. If a subject must
always be protected, exclude it from both candidate masks or apply its
holdout after the crossfade.

Use either `progress_ramp` for output seconds or the usual transition
`timing` for beats. A live `progress` binding takes precedence over both.
For example, this entry in the project's `effect_graph_controls` uses the
horizontal component of the native circle motion.

```json
{
  "id": "swing", "node": "selection", "property": "progress",
  "motion": {"kind": "named", "pattern": "circle", "interpolate": true},
  "axis": "x", "range": [0, 1]
}
```

## Ramp detail and structure

![Editor with gold strength, turquoise structure and purple detail curves](media/ai-curves.png)

Set the start and duration and choose **Detail first**, **Structure first**
or **Plateau 75**. The first two reach full gain on one band halfway through
the fade. Plateau 75 uses the seven zoom strength pairs as time multipliers,
holding the final 75% on each band. All three presets raise overall strength
from zero to full. To adjust one curve, select it, edit the keys and apply.
The percent values scale the current controls. Keep the underlying gains
at 1 for the indicated percentages.

Give each control its own clock if needed. The following node fragment uses
a four-beat strength fade, a slower structure fade and a quick detail rise.
Beat ramps use the renderer's clock and the same presets, keys, repeat and
source-clock rules as transition timing. Supply the appropriate beat clock
when calling the graph directly.

```json
{
  "ai_ramps": {
    "ai_mix": {"timing": {"duration_beats": 4, "preset": "smoothstep"}},
    "ai_structure": {"timing": {"duration_beats": 6, "preset": "smoothstep"}},
    "ai_detail": {"timing": {"duration_beats": 2, "preset": "smoothstep"}}
  }
}
```

On an AI detail node, these output-time envelopes bring up fine detail first.
Values are multipliers from 0 to 1 on the current controls, including motion
bindings. Each ramp accepts 1–128 increasing times in seconds. Use `linear`,
`hold` or `smoothstep` on the starting key of each segment. The endpoints
hold outside the interval. The first key is used without a frame clock.

```json
{
  "ai_ramps": {
    "ai_structure": {"keys": [
      {"time": 0, "value": 0.12, "ease": "smoothstep"},
      {"time": 0.4, "value": 1}
    ]},
    "ai_detail": {"keys": [
      {"time": 0, "value": 0.3, "ease": "smoothstep"},
      {"time": 0.2, "value": 1}
    ]}
  }
}
```

The same envelope format works on `ai_promote`, `ai_mix` and `ai_stability`.
Keep a fixed seed through the shot. To ramp actual diffusion strengths across
successive enlargements, set `ai_passes: 2` and use the following fields inside
`rastermoves` alongside a configured refiner. The first enlargement restores
the source before diffusion sees the larger image. A nonzero structure strength
below 0.20 blends in a proportion of a 0.20-strength inference.

```json
{
  "depth_step": 2,
  "lod_depth_settings": {
    "1": {"structure_strength": 0, "detail_strength": 0, "seed": 2971},
    "2": {"structure_strength": 0.05, "detail_strength": 0.51, "seed": 2972}
  }
}
```

## Control the look

| Graph control | Bare default | What it changes |
| --- | ---: | --- |
| `ai_structure` | 0.85 | Amount of broad shape and colour change. Reduce it to keep the source layout. |
| `ai_detail` | 1 | Fine detail gain from 0 to 2. Values above 1 can accentuate noise. |
| `ai_promote` | 0.6 | Restores texture from the current input lost in reduction. Try 0 for a more painterly result. |
| `ai_stability` | 0.82 | Maximum share of the previous tracked correction. Set to 0 for independent frames. |
| `ai_mix` | 1 | Wet/dry mix. Zero passes the input through without inference and clears history. |
| `opacity` | 1 | Normal graph output opacity applied after reconstruction. |

All except `ai_detail` use 0 to 1. The editor template starts with the
settings from the comparison. Use `effect_graph_controls` to vary the
mix, structure, promotion or detail on the beat. These controls are applied
after tracking so there is no smoothing delay on an accent. For example,
add this fragment alongside `effect_graph` in a project with a beat clock.

```json
{
  "effect_graph_controls": [
    {"id": "accent", "node": "print", "property": "ai_mix",
     "motion": {"kind": "named", "pattern": "circle"}, "axis": "x",
     "range": [0.25, 0.9]}
  ]
}
```

For prompted generation, add a supported RasterMoves `refinement` within
`rastermoves`. The existing [structure and detail stages](rastermoves-zoom.md)
run on each pass. Keep the seeds fixed for the shot. The one-based
`lod_depth_settings` can supply `structure_prompt`, `detail_prompt`,
`structure_strength`, `detail_strength` and `seed` per pass. Without a
refiner, only the upscaler runs. The demonstration uses this faster path.
A refiner can change the scene more strongly and cost much more per frame.
Check a short moving sample at the intended resolution before committing to a film.

## Keep a shot coherent

The graph estimates forward and backward motion from the original input.
Only the generated RGB difference follows the motion. Local colour and alpha
disagreement, inconsistent flow and out-of-frame samples reject history.
Clusters of mismatches also suppress nearby generated outlines so a
passing object is less likely to leave a trail in the background.
Unchanged frames can reuse a result without inference. A large mismatch
resets the shot. For a subtle edit, set `"ai_reset_frames": [120, 360]`
on the node to start fresh at those zero-based native sample indices.
With temporal supersampling multiply the output frame number by the
sampling factor.

Render in order to review tracking. A standalone call without a frame
context is a still. A seek, a change of size, a backwards source clock or
a nonconsecutive sample starts fresh. For exact reproduction replay the
shot from its start, as chunked rendering does for effect graphs. An isolated
preview or an effect that reads historical or future samples can differ from
a continuous render. Fast reveals, repetitive texture and low-contrast cuts
can still confuse motion estimation. Lower stability or mark a reset if
detail sticks to the wrong object.

Use the CPU or auto graph backend. RasterMoves chooses its own inference
device. Each active node keeps one previous guide and correction in memory
as well as its model session. Inspect `graph.rastermoves_reports()` or
`compositor.evidence()["ai_redetail"]` for input and reduced dimensions,
upscaler calls, model provenance and the latest tracking decision.
Close the compositor or graph to release the session.

## Repeat the comparison

```sh
python scripts/render_ai_redetail_demo.py new-run --model models/4xSPANkendata_fp32.onnx --font /path/to/font.ttf
```

Use an empty destination name. Add `--probe` for a six-frame cost check.
The script uses original synthetic pictures and the
[4x-SPANkendata model by crustaceous-d](https://openmodeldb.info/models/4x-SPANkendata)
([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)).
It records model and output hashes. The measurements compare the inner RGB
area after undoing the known one-pixel pan, excluding the foreground, holds
and cut. With RasterMoves 0.5.0 on CPU, 148 frame pairs averaged 5.38 levels
of change per channel without tracking and 1.12 with tracking on a 0–255
scale. Both views made 210 upscaler calls. These figures describe the two
synthetic scenes before encoding. They measure flicker during translation,
without establishing performance on arbitrary footage.

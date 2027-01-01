# Track a subject and reuse its matte

Choose **SAM matte** under **Add a node or source**. Pick an input and enter
a short description such as *grey squirrel*, *red guitar* or *blue cup*.
You can select a source, an isolated layer, a filtered branch, a composite
or any other earlier graph output. The tracker sees the pixels at that point.

![FrameRudiments graph editor with grey squirrel in the Subject to track field](media/sam-target.png)

Grounding DINO Tiny finds the highest-scoring match. SAM 2.1 Tiny uses that
box to segment the subject and propagates its silhouette through subsequent
frames. This is open-vocabulary detection. The phrase needs to describe
something visible. Small targets, several similar subjects, occlusion or a
change of pose can produce missed detections or a switch to another subject.
Inspect the mask at the start, during fast motion and on reappearance.

## Local setup

Install in the Python environment that actually runs the render. Choose a
PyTorch build for your machine. Run the setup command once from the project
directory. It downloads about 846 MB into the ignored `models/` folder.
You can set `FRAMERUDIMENTS_MODELS` to the owning project's absolute models
directory for both setup and rendering.

```sh
python -m pip install "framerudiments[tracking]==1.12.0"
python -m framerudiments.tracking_models --download
python -m framerudiments.tracking_models
```

The last command verifies the local files. Use `--sam-only` with point
prompts to omit the detector. Rendering uses pinned local configuration,
tokenizer and safetensors files. Loading a graph never downloads a model.
The sources are [SAM 2.1 Tiny](https://huggingface.co/facebook/sam2.1-hiera-tiny)
and [Grounding DINO Tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny),
both under Apache 2.0. The [model list](../src/framerudiments/tracking_models.py)
pins exact revisions and SHA-256 digests. Weights stay out of the package.

## Treat only the background

![The scene feeds a SAM matte and an AI detail node, with a second wire from the tracker into mask 1](media/sam-wiring.png)

This example uses a copy as the intermediate scene. Replace it with your
own upstream effect. Install the [AI detail dependencies and local model](ai-redetail.md)
as well. The five-pixel expansion protects the outer fur before feathering
and inversion. Adjust both distances to the working resolution.

```json
{
  "effect_graph": {
    "nodes": [
      {"id": "frame", "type": "source"},
      {"id": "scene", "type": "copy", "inputs": ["frame"]},
      {"id": "animal", "type": "sam_matte", "inputs": ["scene"], "sam_target": "squirrel"},
      {"id": "detail", "type": "ai_redetail", "inputs": ["scene", "animal"],
       "matte_channel": "alpha", "invert": true, "expand": 5, "feather": 1.5,
       "ai_mix": 0.86, "ai_structure": 0.63, "ai_detail": 0.8, "ai_stability": 0.93,
       "ai_passes": 1, "rastermoves": {"depth_step": 4, "session": {
         "model": "4x-SPANkendata", "backend": "onnx", "offline": true, "strict_checksums": true
       }}}
    ],
    "output": "detail"
  }
}
```

For a second branch, add the isolated source `layer:titles` for an existing
layer named `titles`. Connect that image and the same tracker to a regular
matte. This reveals the title design inside the moving silhouette. The node
can also feed a matte transition. The existing compositor evaluates the
tracker once per sample even when several branches read it.

```json
{"id": "cutout", "type": "matte", "inputs": ["layer:titles", "animal"], "matte_channel": "alpha"}
```

The mask is a white RGBA surface with subject coverage in alpha. Downstream
images must share canvas dimensions and coordinates. If you transform a
branch after tracking, apply the same transform to its mask or track after
the transform. Graph cycles remain invalid. During setup, preview the mask
by setting its node as the graph output.

## Selection and continuity

- Set `sam_threshold` between 0 and 1 to adjust detector confidence. The default is 0.30.
  The strongest box wins. For precise selection add `"sam_points": [[0.53, 0.58, 1], [0.2, 0.4, 0]]`.
  Points use normalized x and y from the top left. Use 1 inside and 0 outside.
  You can omit the text when supplying at least one positive point.
- The default `sam_region` is `"subject"`. Choose `"background"` for the
  inverse mask. In that case leave downstream inversion off.
- The default `sam_missing` is `"error"`. A missing target stops the render
  before an inverted empty matte can expose the whole frame. With
  `"sam_missing": "empty"` the tracker outputs zero alpha and retries on
  the next frame. Use `"sam_region": "background"` with this policy to keep
  missing frames clear. Downstream inversion would reverse that safeguard.
- Use `sam_device` of `"auto"`, `"cpu"` or `"cuda"`. Detection runs on CPU.
  SAM uses CUDA when available in auto mode. The graph needs host surfaces.
  Strict GPU-only rendering rejects this node.
- Use one sequential compositor per shot. A seek, a changed image at the
  same index, a size change, reverse source time, a large cut or a frame in
  `sam_reset_frames` starts a new selection. Use zero-based native sample
  indices. On each restart the same description and points are applied at
  the new position. Single-frame previews can therefore differ from a
  continuous render. Within a shot the tracker limits memory by starting
  a fresh session from the preceding image and its raw mask every 64 model
  samples. Identical consecutive images reuse the mask.
- Inspect `Compositor.evidence()["sam_matte"]` for acquisition, tracking,
  held frames, missing targets, detection and segmentation counts and bounds.
  Check the actual masks before using them in a final render.

[Compare independent and tracked detail at 60 fps](media/ai-redetail.mp4).
That synthetic scene demonstrates texture tracking. The screenshots above
show how to add a separate subject mask.

## Use segmentation like chroma keying on a native clip

The same tracked matte is available directly in the source-effect chain of an image clip, video clip or timeline group. For example, add this to a native clip's usual asset, timing and geometry fields:

```json
{
  "source_matte": {
    "encoding": "sam",
    "sam_target": "person",
    "sam_region": "subject",
    "sam_device": "auto",
    "expand": 1,
    "feather": 2
  },
  "source_effect_order": ["source_matte"]
}
```

Subject selection removes the background just like a colour key; `sam_region: "background"` instead removes the subject. The source matte multiplies existing alpha exactly once before clip placement, so transparency, scaling and panning remain consistent. The optional expand and feather use source pixels. Existing native source-key, grade and alpha-derived style operators can be composed in an explicit `source_effect_order`; for example, add `source_style` with `style_type: "outline"` after `source_matte`. Each occurrence gets its own lazy tracker from the existing pinned local model setup, with source-frame/seek-aware history. Static stills reuse their mask; scene cuts, nonsequential video source frames and reverse seeks reacquire. Source render reports include live tracking evidence. Stateful source mattes bypass shared layer-surface caches. No implicit model download occurs. Use the ordinary graph SAM node when the goal is to retain the original scene and branch multiple effects through the same matte, rather than to key the source itself.

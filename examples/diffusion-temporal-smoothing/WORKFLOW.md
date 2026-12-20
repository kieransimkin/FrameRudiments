# End-to-end AI Fill workflow

Use the opt-in offline example `workflow.py` to turn a timed guide and prompt or seed path into a finished clip. It pulls together the same building blocks as the individual smoothing and interpolation examples without changing the native editor or render defaults.

1. Author any number of guide keyframes (a static guide also works for a seed-only shot). Give them absolute frame numbers at the requested base rate. `ai_prompt_mix` crossfades matching embeddings in the graph; never change the prompt strings mid-shot to simulate a mix.
2. At each frame, optionally morph named polygons using matching vertex order and count. This changes the **guide geometry**, rather than asking a crystal prompt to fit a mushroom silhouette. Use `guides_at` when you have exact hand-authored guide artwork for an intermediate.
3. Run the native effect at 2× width and height by default, then Lanczos-downsample **before** compositing the original fixed foreground. Choose `"scale": 1` for a quick look. An explicit 2× job over the raster budget is rejected rather than quietly falling back.
4. Try native in-betweens at the largest jumps in **adaptive** mode, or render **every** inserted frame in **native** mode. Select **guide-flow** for a motion-warp-only finish, or **linear** as a crossfade baseline. Adaptive mode measures whether a native sample actually lowers the larger background jump before retaining it. Rejected or unattempted slots get a guide-aware motion morph.
5. Stabilize broad lighting and chroma with guide-aware deflicker. The correction leaves the finest spatial band alone; the fully protected foreground and clip endpoints stay unchanged before encode. Deflickering uses overlapping blocks to bound memory, and can be turned off with `"deflicker": false`.

## Example manifest

Paths resolve relative to the manifest. The two PNGs here can be the same woodland background if you want only the vector forms to change. With **named shapes**, place corresponding vertices in the same order; a pointed polygon should not be paired with an unordered list of points. The optional matte is white where the fixed subject should be untouched. This example does not composite a moving subject automatically; stabilize/render the background first and composite live footage afterwards.

```json
{
  "graph": "ai-fill-graph.json",
  "output_size": [448, 256],
  "fps": 24,
  "scale": 2,
  "subdivisions": 2,
  "intermediates": "adaptive",
  "jump_threshold": 10,
  "minimum_gain": 0.05,
  "native_budget_per_interval": 1,
  "deflicker": true,
  "hold_start": 10,
  "hold_end": 14,
  "protect": "subject-matte.png",
  "foreground": "original-frame.png",
  "keys": [
    {
      "frame": 0,
      "guide": "base.png",
      "ai_prompt_mix": 0,
      "ai_structure_seed": 1842,
      "shapes": {
        "left-form": {
          "points": [[0.10,0.57],[0.14,0.48],[0.21,0.48],[0.25,0.57],[0.20,0.61],[0.14,0.61]],
          "fill": [235,107,47]
        }
      }
    },
    {
      "frame": 47,
      "guide": "base.png",
      "ai_prompt_mix": 1,
      "ai_structure_seed": 1842,
      "shapes": {
        "left-form": {
          "points": [[0.11,0.55],[0.16,0.34],[0.22,0.42],[0.25,0.56],[0.18,0.70],[0.14,0.67]],
          "fill": [93,131,241]
        }
      }
    }
  ]
}
```

The graph is the same `effect_graph` template described in [INTERPOLATION.md](INTERPOLATION.md): one output node `fill` of type `ai_redetail`, taking `source` and optionally `animal` for background-only fill. To blend two prompts, put `prompt` and `prompt_to` in the graph’s refinement settings. For seed-only animation omit both `ai_prompt_mix` keys and vary the seed instead. You can also animate `ai_detail_seed` when the graph enables a detail pass. Supply model paths and your existing offline RasterMoves setup in the graph.

`hold_start` and `hold_end` count base-rate frames. `subdivisions: 2` at 24 base fps gives 48 fps. Ease for each segment comes from its left key; values are `linear` or `smoothstep` (default). To provide an exact PNG at base-frame position 10½, use `"guides_at": {"21/2":"authored-half.png"}`. The sample must land on the output time grid.

```sh
python examples/diffusion-temporal-smoothing/workflow.py --self-test
python examples/diffusion-temporal-smoothing/workflow.py --manifest shot.json --output render
```

Outputs: `ai-fill-sequence.mp4`, `sequence-evidence.json`, and checkpointed frames. Rerun the same command to resume the same recipe without recomputing existing native samples. Use a new output folder if you change an input. No output crossfade is used in forced native mode. Adaptive mode reports both accepted and rejected native attempts; motion-only intervals are not reported as generated diffusion frames.

The example assumes one shot, a fixed foreground matte if present, and compatible locally installed FrameRudiments and RasterMoves dependencies. It uses FFmpeg for output and verifies playback decode before replacing the final clip. Model loads, timings and sampling are deterministic for the same configured backend and inputs; reproducibility across different GPU stacks is not promised.

# Interpolate diffusion frames

This opt-in example adds frames **between** existing AI Fill renders. It does not change FrameRudiments defaults. Run the existing temporal smoothing example instead if you want to keep the original sample count. Use a separate shot at each real cut and do not interpolate across cuts.

| Mode | What it adds |
| --- | --- |
| `linear` | Linear-light crossfade reference. |
| `flow` | Bidirectional motion warp with cycle and visibility tests. In doubtful regions it falls back to the crossfade. |
| `guide-flow` | The same motion morph, guided by the moving edge/layout plates where provided. Static guidance falls back to motion estimated from rendered frames. |
| `diffusion` | A fresh native AI Fill sample at every inserted time, using intermediate prompt weights, seeds and an intermediate guide. |
| `adaptive-diffusion` | Tries true diffusion only on large jumps, keeps a sample only if both transitions have a lower peak, and uses guide-flow/flow for the remaining positions. |

The midpoint itself is not a guaranteed bridge: a model can switch designs even when its controls change continuously. On the squirrel test, real midpoint generation lowered the peak of all three tested structure-seed jumps by 19–26%. Three of six tested prompt/shape jumps improved by 5% or more; one got worse. Use adaptive diffusion if you want to avoid retaining weaker generated midpoints.

## Input and example

Use a JSON manifest beside your rendered anchors and optional guides. Keys are equally spaced at `fps`, and each original anchor keeps its exact position and RGB samples before encoding. For a nonuniform authored timeline, resample to an even anchor grid first. Every inserted frame has a corresponding output time, and the output rate is `fps × subdivisions`.

```json
{
  "fps": 12,
  "graph": "ai-fill-graph.json",
  "protect": "white-is-protected-matte.png",
  "foreground": "untouched-subject.png",
  "keys": [
    {
      "image": "render-a.png",
      "guide": "mushroom-guide.png",
      "intermediate_guides": {"1/2": "authored-halfway-guide.png"},
      "ai_prompt_mix": 0,
      "ai_structure_seed": 1842.09,
      "ai_detail_seed": 1842
    },
    {
      "image": "render-b.png",
      "guide": "crystal-guide.png",
      "ai_prompt_mix": 1,
      "ai_structure_seed": 1842.12,
      "ai_detail_seed": 1842
    }
  ]
}
```

Paths are relative to the manifest. Every image and matte must share a canvas. The matte is a **fixed**, white-is-protected matte; if the subject or camera is moving, first stabilize or isolate the background, generate/interpolate it, then composite the live subject outside this example. If the foreground image is omitted, the first anchor supplies those fixed protected pixels. The exact anchors are never modified.

- `graph` is required only for diffusion modes. Supply a regular FrameRudiments project JSON with `effect_graph`, an `ai_redetail` node named `fill` as output and inputs `["source"]` or `["source","animal"]`. When using the second input, set its intended background-only inversion/matte properties. Use your own valid offline RasterMoves configuration and model cache. If changing prompts, `prompt` and `prompt_to` live in the graph, while the manifest supplies their relative mix. Use the same semantics for endpoints and inserted samples. The callable asks AI Fill for a fresh plate with each guide rather than dissolving a cached plate.
- For seed-only changes, use the same guide at both endpoints and include the structure and/or detail seed values you want to vary. Leave `ai_prompt_mix` absent unless the prompt is configured. Set fractional seeds below 2⁵². If your graph has no detail pass, omit `ai_detail_seed`.
- An authored intermediate guide at the matching fraction takes precedence. Use this for changing topology such as mushroom-to-crystal. If only the endpoints are supplied, the program estimates an intermediate guide using bidirectional flow. Fractions must land exactly on the chosen output grid.
- Native render errors are surfaced, not hidden by an accidental frame drop. Adaptive mode rejects a valid generated sample if the measured split peak does not improve by the requested amount; fallback handles that output time. This score is mean absolute sRGB change in the unprotected region, not a guarantee of perceptual quality.

```sh
python examples/diffusion-temporal-smoothing/interpolate.py --self-test
python examples/diffusion-temporal-smoothing/interpolate.py --manifest shot.json --mode guide-flow --subdivisions 2 --output guide-morph.mp4
python examples/diffusion-temporal-smoothing/interpolate.py --manifest shot.json --mode adaptive-diffusion --subdivisions 4 --budget 2 --threshold 10 --minimum-gain 0.05 --output adaptive.mp4
python examples/diffusion-temporal-smoothing/interpolate.py --manifest shot.json --mode diffusion --subdivisions 2 --output native-midpoints.mp4
```

The sidecar JSON records the total output frame count, accepted/rejected diffusion attempts and peak measurements. Use a short representative shot first before running a long GPU batch.

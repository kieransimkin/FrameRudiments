# Painted lettering with native texture overlays

FrameRudiments already textures text through `layer_style` /
`pattern_overlay`. The saved **painted text** recipe combines that method
with fixed seeded uneven edges and rich-subtitle relief. It uses the existing
renderer available in 0.4.44. No package upgrade is required for these recipe files.

![Actual native painted-lettering comparison](media/textured-lettering.png)

*Actual native RGBA lettering, before and after the material recipe, with a
larger detail below. The original generated paint map supplies pigment grain;
this image is an executed example, not a generated mockup. This static material
comparison makes no motion or encoded-frame-rate claim.*

## Reuse the treatment

Save [the graph](../examples/text-materials/painted-4k.json) and
[the lettering appearance](../examples/text-materials/painted-effects-4k.json).
The graph accepts an ordinary RGBA text surface as `text` and an RGBA material
image as `paint`. Any supported font or a composited group of text surfaces
can supply the silhouette.

```python
import json
from pathlib import Path
from framerudiments.effect_graph import EffectGraph

spec = json.loads(Path("painted-4k.json").read_text())
graph = EffectGraph(spec)
painted_rgba = graph.render({"text": text_rgba, "paint": paint_rgba})
```

Use the appearance JSON as `captions.effects` or an identity text block's
`style.effects` before applying the graph. It supplies five-pixel bevel,
two-pixel emboss, shaded ivory pigment and a seven-by-nine-pixel drop shadow.
Keep the font and exact source words in their usual checksum-pinned project
references. The material supplies appearance; it does not generate or edit words.

In a Project, own the material through a pinned sprite/input surface, combine
the desired `caption` and `identity:N` surfaces, then adapt the two source IDs
in this fragment to those existing graph nodes. Composite the painted output
over the scene. The paint-provider surface itself stays outside the visible
final composite. This prevents an opaque material rectangle covering the picture.

The [original generated demonstration material](../examples/text-materials/paint-grain.png)
is optional. Supply a different pinned paint, chalk, ink, stone or metal
material to keep each video's art direction independent.

## Parameters and timing

| Control | 4K recipe | Purpose |
| --- | --- | --- |
| Pattern blend / strength | multiply / .92 | Grain shades the existing pigment inside its alpha. |
| Pattern scale | 1228 × 691 pixels | Sets physical material size; independent of font size. |
| Edge displacement | 3 × 5 pixels | Breaks perfectly uniform vector edges. |
| Edge wavelengths | 37 × 83 pixels | Gives small, irregular contour variation. |
| Seed / phase | 41 / 0 | Fixed material placement, with no accumulated clock. |
| Bevel / emboss | 5 / 2 pixels | Gives paint a raised surface. |
| Shadow offset / blur | 7 × 9 / 6 pixels | Gives restrained depth and separation. |

These are physical-pixel settings for 3840×2160. At 1920×1080 start with half
the pattern and edge dimensions, then inspect the actual font at delivered size.
Font fit, stroke weight and material readability still need visual review.

Keep phase and seed fixed for a stable painted surface. Native source-time
controls may deliberately animate them, but should not be added merely to make
texture move. Normal lyric changes continue to use the canonical song clock.

`pattern_overlay` retains current alpha; transparent letter holes stay open.
Zero edge displacement keeps exact input coverage. The spatial warp resamples
the contour in premultiplied RGBA, avoiding colour from hidden transparent pixels.

## Rendering route and evidence

Pattern overlays use the CPU reference. Strict `gpu` currently rejects
`layer_style`; `auto` can use supported GPU nodes and retain the CPU style
fallback. Inspect the actual report and measure the intended graph rather than
assuming a GPU module means the complete recipe runs on the GPU.

The recipe adds no clock, shader loader or file loader. It composes the existing
[masked overlays](effect-graph-m6-4-overlays-and-blending.md),
[spatial warps](effect-graph-m7-3-spatial-warps.md) and rich subtitles.

Render the comparison with your own licensed font:

```powershell
python scripts/render_painted_text_example.py OUTPUT --font FONT.ttf
```

The example creates a synthetic fixture and exports a still. No artist audio,
song words, fonts or private scene artwork are bundled. The material map is
original generated artwork; the native comparison uses that map as an actual
shader/effect input. Video production keeps the ordinary 60 fps target,
source-clock, preflight, ownership and encoded-verification workflow.

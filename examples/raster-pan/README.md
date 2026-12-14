# Pan left at 32×

This graph is the recipe for a full-frame zoom, a hold at 32×, then a pan
exactly one viewport to the left. Supply a square image as the `art` source.
The example uses an offline SPAN upscaler installed locally; artwork and model
weights are not included. Add your own RasterMoves `refinement` settings to
drive structure and detail with a prompt. The graph alone does not reproduce a
custom model adapter's exact outputs.

Generate the end pose (the same graph and source can be reused for every frame):

```python
import json
from pathlib import Path
from types import SimpleNamespace
from contextlib import closing

from PIL import Image
from framerudiments.effect_graph import EffectGraph

spec = json.loads(Path("examples/raster-pan/graph.json").read_text())
with Image.open("artwork.png") as art, closing(EffectGraph(spec)) as graph:
    source = art.convert("RGBA").resize((1080, 1080), Image.Resampling.LANCZOS)
    graph.render({"art": source}, context=SimpleNamespace(output_seconds=8.3)).save("pan-left.png")
    print(graph.rastermoves_reports()["camera"]["pan_ancestor_zoom"])  # 8
```

`pan_target_tiles` reports the three tile origins in target viewport units:
`(0, 0)`, `(-1, 0)` and `(-0.5, 0)`. The two neighbors share the shifted
16× parent, itself cropped from the original 8× image. All three 32× images
have the same pixel density. Overlap is blended only for display; synthesis
always uses the preceding depth's full, unblended image.


## Plan a complete camera path

Use [timeline-graph.json](timeline-graph.json) in the same code above to
zoom to 32×, pan one viewport left and then down, and pull back to 16×.
Supply a square image and sample `output_seconds` from 0 to 14.3. Instead
of `pan_ancestor_zoom`, inspect `timeline_depth_coverage` and
`timeline_prebuilt_tiles` in the camera report. The project declares no
pan window; changing its camera keys changes the generated coverage.

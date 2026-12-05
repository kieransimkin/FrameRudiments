# Layer shatter with gravity

`layer_transition` breaks one straight-RGBA input into seeded, irregular triangular
shards. Each shard retains the original pixels and alpha, rotates as a rigid
piece, and follows analytic gravity. Use it for editable text, cutout sprites,
signs or another isolated layer. Composite its output over the existing scene.

![Actual native shard phases on transparent lettering](media/layer-shatter.png)

*Actual native reference output using generic demonstration words.*
[Watch the actual silent 60 fps demonstration](media/layer-shatter.mp4).

```json
{"nodes":[
  {"id":"ink","type":"source"},
  {"id":"exit","type":"layer_transition","inputs":["ink"],
   "transition_style":"shatter","progress":0.35,
   "shard_columns":16,"shard_rows":3,"shard_seed":41,
   "shard_duration":0.55,"shard_gravity":10,"shard_scatter":0.22,"shard_spin":180}
],"output":"exit"}
```

Progress 0 copies the input exactly; progress 1 is fully transparent. Intermediate
frames split the input's alpha bounds into at most 512 triangles. Every source
texel has one owner, including shared triangle edges. Empty pixels and glyph
counters remain transparent; premultiplied rotation prevents hidden RGB fringes.
The last 20% may fade pieces that have not already left the canvas.

Elapsed seconds are `progress * shard_duration`. Gravity is positive downwards
in canvas-heights/second²; scatter is canvas-widths/second and spin is degrees/
second. Position includes `0.5 * gravity * time²`. Resolution changes preserve
the normalized trajectory. There is no integrated simulation history: a seek,
out-of-order frame request or resumed prefix produces the same result.

Use the ordinary native `effect_graph_controls` progress target or the existing
beat `timing` envelope. Entry animation can use an existing two-input wipe from
transparent to the painted layer. Scheduling successive captions, keeping the
previous line's cutout alive during its exit, and selecting complete-scene
transition windows belong to the programme adapter. A two-input full-frame
scene transition is still the existing `transition` node, not this unary effect.

The implementation is a CPU reference. `auto` reports its fallback; strict GPU
execution rejects it. GPU execution of a surrounding supported graph does not
mean the shards use a GPU kernel. Install the `effect_graph` extra for NumPy.
The public `render_layer_transition(image,
config)` API runs the same implementation directly.

Bounds: 2–64 columns, 1–64 rows, at most 256 grid cells/512 triangles; duration
0.05–4 seconds, gravity 0–40, scatter 0–4 and spin 0–1440. Inputs are bounded to
33,177,600 pixels and each source tile to 4,194,304 pixels. Small geometry masks
use an eight-entry cache, with at most 1,048,576 source pixels per entry; larger
geometry is not retained. These are payload limits, not a complete RSS bound.

Reproduce the illustration and native encoded example with
`scripts/render_layer_transition_example.py --font PATH --output NEW_DIRECTORY --ffmpeg PATH_TO_FFMPEG`.
The font must be cleared and is checksum-pinned in the generated project.
Only the generic resulting PNG/MP4 are documentation assets; keep local project,
font paths, runtime receipts and temporary audio outside public distributions.

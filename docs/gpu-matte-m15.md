# M15.5 — Pinned matte reveals on offline Vulkan and WebGPU

In the shared `framerudiments.rgba-transition.v1` manifest, add a top-level
`matte` reference with `path` and `sha256`, in the same form as `from` and `to`.
It is required when at least one frame uses `matte`, and rejected otherwise.
The file must be a single RGBA8 PNG beneath the manifest directory, the same
size as both sources. All matte cases in a batch share this one pinned image;
other cases in the batch ignore it. The 16-case and 32 MiB decoded output
limits remain unchanged.

```json
{"transition_style":"matte", "progress":0.46, "matte_channel":"luminance", "threshold":0.31, "feather":0.2, "invert":false, "mask_gamma":2}
```

The default channel is `alpha`. `luminance` uses RGB luma weighted by the matte
alpha so that hidden RGB under transparent pixels does not reveal the incoming
image. `invert` reverses mask strength; `threshold` (default 0.5) sets the cutoff
at progress 0.5 and `feather` (default 0) softens it. Both range from 0 to 1.
Optional `mask_gamma` raises the normalized mask strength to the specified
power after inversion and before thresholding. It accepts 0.1–8 and defaults
to 1 (no change). Values below 1 make intermediate mask values reveal sooner;
values above 1 make them reveal later. This affects the mask, not image colour.
The offline subset does not accept chroma key or arbitrary shaders. At progress
0 and 1 the output retains the exact outgoing and incoming
RGBA bytes, respectively, regardless of the mask.

Receipts include `source_sha256.matte`. The additional GPU buffer is counted
only for matte batches (four frame-sized buffers on Vulkan; five plus the
32-byte uniform on WebGPU). The adapter re-checks the pin before publication.
Each backend runs the same 129×73 synthetic mixed batch in CI and compares
native readback with the existing CPU matte implementation. The batch checks
unchanged pixels at gamma 1, both exponent limits, and a hard threshold with
nondefault gamma. This proves
software parity within one code value per channel and exact endpoints, not
physical GPU qualification. The production graph and project/audio clocks
are unchanged. The CPU reference and generated PNGs are sufficient here;
no additional DanceFlow tools or media analysis are required.
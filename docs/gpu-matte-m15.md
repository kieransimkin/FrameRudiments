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
At progress 0 and 1 the output retains the exact outgoing and incoming
RGBA bytes, respectively, regardless of the mask.

## RGB chroma mattes

Set `matte_channel` to `chroma` to reveal where the pinned mask matches a
colour. `key_color` accepts one `#RRGGBB` colour. Use `key_colors` for a list
of 1–8 colours. If both fields are present, `key_color` is prepended to the
list and counts toward the same limit of eight. With neither field, the key
is `#00ff00`. Each mask pixel is compared with its nearest supplied key.
`tolerance` and `softness` are normalized values from 0 to 1, both defaulting
to 0.1. Set `softness` to 0 for a hard colour key. The selected colour
contributes only where the matte has alpha; the rule applies to the mask, not
the outgoing or incoming image. Inversion, gamma, threshold and feather still
operate on the extracted matte. `key_space` defaults to `rgb`; set it to
`oklab` to compare perceptual distance after converting the mask and key from
sRGB to OKLab, using the same rule as the CPU graph. The numeric tolerance and
softness describe distance in the chosen space and aren't interchangeable
between the two modes. An OKLab key with zero tolerance and zero softness
matches exact RGB bytes without relying on floating-point colour conversion.
Arbitrary shaders are not accepted offline. Chroma-only settings are rejected for other channels and
transition styles.

Receipts include `source_sha256.matte`. The additional GPU buffer is counted
only for matte batches (four frame-sized buffers on Vulkan; five plus the
80-byte uniform on WebGPU). Chroma uses the same matte buffer. The adapter
re-checks the pin before publication.
Each backend runs the same 129×73 synthetic mixed batch in CI and compares
native readback with the existing CPU matte implementation. The batch checks
unchanged pixels at gamma 1, both exponent limits, and a hard threshold with
nondefault gamma. The separate chroma batch compares RGB and OKLab on the same
mask, with single-colour and multi-colour cases, transparent and partially transparent
pixels, near-black and exact colour matches, hard and soft keys, inversion, and
exact endpoints. This proves
software parity within one code value per channel and exact endpoints, not
physical GPU qualification. The production graph and project/audio clocks
are unchanged. The CPU reference and generated PNGs are sufficient here;
no additional DanceFlow tools or media analysis are required.
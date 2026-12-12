# M15.5 — Directional wipe parity on WebGPU and Vulkan

Both [WebGPU](webgpu-m15.md) and [native Vulkan](vulkan-m15.md) qualification
commands now accept `--profile wipe`. The same fixed 19×11 straight-alpha RGBA8
fixture runs ten cases: hard and feathered wipes in all four directions, plus
the two exact endpoints. Asymmetric pixels and a non-square canvas expose
reversed directions, row-origin mistakes and alpha errors. The dimension, case
count and parameter ranges are checked before dispatch. The shaders still accept
no project or user-authored source code.

Use either qualifier's existing setup and append `--profile wipe`. On WebGPU,
`--gl-reference` additionally compares against the existing OpenGL wipe. No
technology is substituted if the requested device cannot run. Intermediate
cases permit one code value of error per 8-bit channel; endpoints require exact
source bytes, including RGB beneath zero alpha. CI runs both profiles and retains
separate PNGs and checksum receipts. The wipe receipt includes direction,
progress and feather for each picture.

This is qualification for one more graph operation, not a production Vulkan
or WebGPU renderer. Project parsing, backend selection and audio clocks do not
change. The fixture uses generated pixels and the existing reference renderer;
no media-analysis or authoring integration is required.
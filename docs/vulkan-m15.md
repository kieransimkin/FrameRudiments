# M15.5 — Native Vulkan transition qualification

To render pinned local artwork instead of the fixed fixtures, use the
[offline Vulkan transition adapter](vulkan-transition-m15.md).

The native fixture runs the same 19×11, five-progress-value RGBA8 test used by
the [WebGPU qualifier](webgpu-m15.md). It compiles only the checked-in GLSL to
SPIR-V, dispatches it through a small C Vulkan host, and checks all returned
bytes against the existing CPU dissolve. The endpoint pictures must match
exactly; the intermediate tolerance is one code value per 8-bit channel.

On little-endian Linux, provide a C compiler, Vulkan headers and loader,
`glslangValidator`, an installed Vulkan driver, and the FrameRudiments `[dev]`
dependencies. Use the [device inventory](vulkan-transition-m15.md) under the
same ICD environment if the device ordinal or class is not known. Select both
explicitly:

```sh
VK_ICD_FILENAMES=/path/to/lvp_icd.x86_64.json \
  python integration/qualify_vulkan_m15.py --output ./vulkan-proof \
  --device-index 0 --device-class software
```

`software` requires Vulkan's reported CPU device class. `hardware` requires a
reported integrated or discrete GPU; a class mismatch or missing device is a
failure, not a reason to try a different device. The CI run selects Mesa
lavapipe and verifies the reported renderer. It is not physical GPU acceptance.

Add `--profile wipe` for the [shared directional wipe cases](gpu-wipe-m15.md).
Use `--profile radial` for the [radial reveal cases](gpu-radial-m15.md).
Use `--profile zoom` for the [geometric zoom cases](gpu-zoom-m15.md).
The default remains five dissolve cases.

Verified PNGs and `qualification.json` are published after success. The
receipt keeps device/vendor and version data, native and shader source hashes,
SPIR-V and fixture binary hashes, per-picture pixel errors, and logical versus
allocated **buffer** bytes. Those allocations do not measure driver memory,
total VRAM, or production performance. Native tool invocations and fence waits
are bounded. Build products stay in scratch space and are not distributed.

This is a development fixture, not a production renderer or an API for loading
arbitrary shader code. It changes no effect-graph backend defaults, project
schema, source or audio clock. No further DanceFlow tool is needed for this
generated test: the existing shared pixel fixture and CPU renderer are the
reference, and no media analysis or authored content is involved.
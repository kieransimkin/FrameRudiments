# M15.5 — WebGPU transition qualification

To render your own checksum-pinned local PNGs instead of the fixed fixture, use
the [offline WebGPU transition adapter](webgpu-transition-m15.md).

This **developer qualification route**, not a compositor backend, runs a fixed
two-source RGBA8 dissolve in a local Chromium browser. It compiles the checked-in
WGSL, dispatches on the requested WebGPU adapter, and compares every read-back
byte against the existing FrameRudiments CPU dissolve. With `--gl-reference`,
the existing ModernGL/EGL dissolve is a second independent reference. Progress
0 and 1 must preserve the original pixels exactly, including RGB under zero
alpha; intermediate cases allow one 8-bit code value per channel.

```sh
# Explicitly provision the existing pinned Puppeteer dependency.
framerudiments effects-setup butterchurn ./browser-runtime
python integration/qualify_webgpu_m15.py --browser /path/to/chromium \
  --runtime ./browser-runtime --mode swiftshader --gl-reference \
  --output ./webgpu-proof
```

Use an installed, trusted Chromium binary and Node runtime. Install FrameRudiments
with `[gpu]` for the EGL reference. The qualifier does not download a browser,
support custom WGSL, open a public listener, or render authored media.
`swiftshader` explicitly requires the browser's fallback adapter and is intended
for synthetic qualification; `default` rejects a reported fallback adapter.
If no matching adapter is available, the command fails rather than substituting
a CPU or other backend result. The browser version and binary hash, WebGPU
adapter information, WGSL worker and package-lock hashes, output PNG hashes,
pixel error and cleanup status are retained in `qualification.json`.

Add `--profile wipe` for the [shared directional wipe cases](gpu-wipe-m15.md).
Use `--profile radial` for the [radial reveal cases](gpu-radial-m15.md).
The default remains five dissolve cases.

The dissolve output includes five actual GPU-readback PNGs when all comparisons and
cleanup checks pass. Their 19×11 pixels cover opaque, semi-transparent and
fully transparent sources. The reported buffer bytes are logical payloads,
not driver allocation or VRAM usage. Dispatch/readback time is illustrative, not
a general performance benchmark. CI uses Chrome/SwiftShader and Mesa llvmpipe;
a passing software run does not certify a physical GPU, Vulkan, cross-vendor
drivers, or graph operations outside these fixtures. No project schema or source/audio clock changes.

The fixture reuses the existing renderer contracts and browser driver. StemLab,
DanceRudiments, timeline authoring and other ecosystem tools do not need new
interfaces for this generated, time-independent pixel comparison.
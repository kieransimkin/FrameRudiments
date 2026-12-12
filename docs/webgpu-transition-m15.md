# M15.5 — Render pinned local images with WebGPU

`framerudiments-webgpu` is an opt-in offline adapter. It renders a finite batch
of dissolves, directional wipes, radial reveals, [geometric zooms](gpu-zoom-m15.md),
and [matte reveals](gpu-matte-m15.md) between two same-size, checksum-pinned
RGBA8 PNGs. A matte reveal uses a third pinned PNG. It runs the checked-in WebGPU kernel in an owned
Chromium process and returns PNGs with a receipt. It does not change
`effect_graph_backend`, open either source in the browser, or retime audio.

Provision the existing pinned browser driver with `framerudiments effects-setup
butterchurn ./browser-runtime`. Use an installed Chromium binary and explicit
adapter mode as described in the [WebGPU qualifier](webgpu-m15.md).

Create `transition.json` beside the two input images. Replace the example hashes
with the SHA-256 values of the exact PNG bytes:

```json
{
  "schema": "framerudiments.rgba-transition.v1",
  "from": {"path": "outgoing.png", "sha256": "OUTGOING_SHA256"},
  "to": {"path": "incoming.png", "sha256": "INCOMING_SHA256"},
  "frames": [
    {"transition_style": "dissolve", "progress": 0},
    {"transition_style": "wipe", "direction": "left", "progress": 0.4, "feather": 0.15},
    {"transition_style": "radial", "center": [0.3, 0.7], "progress": 0.75, "feather": 0.2},
    {"transition_style": "radial", "progress": 1}
  ]
}
```

The original `framerudiments.webgpu-transition.v1` identifier still works. The
same manifest also runs through the [offline Vulkan adapter](vulkan-transition-m15.md).

```sh
framerudiments-webgpu ./transition.json --output ./webgpu-render \
  --runtime ./browser-runtime --browser /path/to/chromium --mode default
```

`default` requires a non-fallback WebGPU adapter. `swiftshader` explicitly asks
for the software adapter and never substitutes CPU rendering for WebGPU. Use
only a trusted local browser and driver installation. The browser receives
decoded RGBA bytes, not source paths or user-supplied shaders.

The adapter accepts up to 16 cases, a maximum image size of 1920×1080, and a
total of 32 MiB of returned RGBA pixels. Sources must be single-image 8-bit RGBA
PNGs beneath the manifest directory. Progress, feather, and center coordinates
are normalized. An ordered output index is not a timestamp; any subsequent
encoding or use in a project must supply its own existing clock.

The output directory must be new. It is published only after every result is
read back, exact endpoints are checked, browser cleanup succeeds, and input
pins still match. Receipt paths are relative to the output. No partial batch,
model download, private-media fixture, or public deployment is involved. CI
compares a generated 129×73 batch with the existing CPU transition code and
retains the actual PNGs and hashes. Fixed-fixture parity, physical device
qualification, and integrating this adapter into the production compositor are
separate gates. No other DanceFlow component is needed for the image-only path.
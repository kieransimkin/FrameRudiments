# M15.5 — Geometric zoom on offline Vulkan and WebGPU

Both offline adapters accept `transition_style: "zoom"` in the shared
`framerudiments.rgba-transition.v1` manifest. The existing offline adapters'
input hashes, image-size limits, readback budgets and transaction rules still
apply. Add a case such as:

```json
{"transition_style":"zoom", "progress":0.43, "center":[0.23,0.81], "direction":"right", "strength":1, "zoom":4, "feather":0.22}
```

This matches the CPU graph zoom: it scales both samples about the authored
center, then mixes them through a radial reveal. `right` (default) and `down`
reveal outward; `left` and `up` invert the radius. `strength` ranges from 0 to 1
(default 0.75); `zoom` ranges from 0 to 4 (default 1). `center`, `feather` and
`progress` are normalized; the default center is `[0.5, 0.5]`. The reveal uses
at least one pixel of feather even when `feather` is zero. Sampling is bilinear
in premultiplied colour, with transparent borders. Endpoints return the exact
source RGBA, including RGB under zero alpha.

The [Vulkan](vulkan-transition-m15.md) and [WebGPU](webgpu-transition-m15.md)
adapters use the same manifest. The fixed `--profile zoom` and the pinned odd-size
artwork fixture compare real readback with the existing CPU graph operation.
The allowed error is zero at endpoints and at most one 8-bit code value per
channel elsewhere. The OpenGL qualifier is unchanged and is not used as a
reference for this profile. This is software qualification, not physical GPU
acceptance, a production backend change, or a project/audio clock change. The
existing CPU reference and synthetic artwork suffice; no audio analysis, models,
or additional DanceFlow components are needed.
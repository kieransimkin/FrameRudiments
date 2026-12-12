# M15.5 — Render pinned local images with Vulkan

`framerudiments-vulkan` runs dissolve, directional wipe, radial reveal, and
[geometric zoom](gpu-zoom-m15.md), and [matte reveals](gpu-matte-m15.md) through
native Vulkan. It accepts the same
ordered list of cases and pinned RGBA8 sources as the
[offline WebGPU adapter](webgpu-transition-m15.md). Both commands accept
`framerudiments.rgba-transition.v1` (recommended) and the original
`framerudiments.webgpu-transition.v1`. No project or timeline schema changes.

Install FrameRudiments and provide a trusted little-endian Linux Vulkan host:
an installed loader and driver, development headers, a C compiler, and
`glslangValidator`. The command compiles the packaged C and shader sources
into temporary files. It neither downloads dependencies nor loads arbitrary
shader source from the manifest. Use explicit tool paths if needed.

Discover the device ordinals before choosing one. The inventory needs only the
C compiler, Vulkan development headers and loader, and an installed driver;
it does not need `glslangValidator` or any source images. `--work-dir` must
already exist and is used only for disposable build files.

```sh
framerudiments-vulkan --list-devices --work-dir .
```

The JSON inventory reports the driver-visible ordinal, device name and IDs,
API version, raw driver version, accepted class (`software`, `hardware`, or
`null` for an unsupported class), and whether the renderer can find a compute
queue within its limits. Use the same loader/ICD environment for inventory and
rendering. Ordinals can change when this environment or the driver changes; they
are not persistent device identifiers. Inventory creates no logical device and
does not verify buffer admission, shader execution, pixel parity, or VRAM use.

```sh
framerudiments-vulkan ./transition.json --output ./vk-render \
  --device-index 0 --device-class hardware
```

Choose the device ordinal in your Vulkan runtime. `hardware` rejects CPU
devices; `software` requires a device reported as CPU by Vulkan. For a local
software check, select an installed Mesa lavapipe ICD using the route described
in the [Vulkan qualifier](vulkan-m15.md). There is no implicit fallback to a
different device or to CPU compositing.

The shared limit is 16 ordered cases, 1920×1080 per source, and a maximum of
32 MiB of decoded RGBA8 output across the batch. Sources must be same-size,
single-image, straight-alpha PNGs beneath the manifest directory, with exact
SHA-256 pins. All inputs are checked before drawing and revalidated before the
new output directory is published. Exact endpoints preserve the original RGBA
values, including RGB under zero alpha. Output indices are not timestamps.

`receipt.json` records the device, raw driver version, measured buffer
allocation and logical payload bytes, compiled program hashes, input pins and
each output PNG hash. Buffer bytes are not total VRAM usage. CI qualifies a
generated 129×73 batch against the existing CPU implementation, including all
the supported effects and exact endpoints. Software parity does not certify physical
devices, perceptual approval or a production compositor backend. Audio and
retiming are unchanged; no further DanceFlow tools are needed for this
image-only path.

## Pin the selected device

Use `framerudiments-vulkan --list-devices --work-dir . --include-device-uuids`
to include `device_uuid` in the inventory. Copy the selected device's value
into `--device-uuid` on the render command, in addition to `--device-index`
and `--device-class`. The pin is exactly 32 lowercase hexadecimal digits,
without separators. The loader and selected device must support Vulkan 1.1 and
the driver must return a nonzero UUID. Otherwise the inventory shows `null`.

The renderer rejects a mismatch or unavailable UUID before creating the logical
device or dispatching a shader. It does not look for a matching UUID at another
index. Recheck the inventory if the driver configuration changes. A successful
pinned render includes the observed `device.device_uuid` in its receipt. The
UUID is a local device identifier: it is omitted without an explicit request,
and UUID-bearing inventories and receipts should not be shared by default.
An identity match is not a hardware qualification or a guarantee of pixel parity.

## Optional driver memory snapshot

Append `--memory-budget` to a render command to request one sample from
`VK_EXT_memory_budget` on the explicitly selected device, after batch readback
and before the native host frees its buffers. It does not apply to
`--list-devices`. Without the flag the receipt is unchanged.

`receipt.json` adds `memory_budget` with `status: "available"`, the sample
point, and one row per heap: `heap_index`, `size_bytes`, `budget_bytes`,
`usage_bytes`, and `device_local`. These driver-reported budgets and usage
estimates can change with system activity. Usage is an estimate for the native
process, not the whole system or an estimate of free VRAM. The numbers are not
used to pick a device, admit a render, or cap allocation. The existing
`device.allocated_buffer_bytes` still records the exact sum of buffer allocations.

If the runtime cannot query the extension, the receipt instead records
`status: "unavailable"`, a `reason`, and an empty `heaps` array. No values are
fabricated and no other device is tried. Invalid or incomplete telemetry does
not get published as a successful receipt.
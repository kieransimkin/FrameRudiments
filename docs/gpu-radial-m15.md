# M15.5 — Radial reveal parity on WebGPU and Vulkan

Append `--profile radial` to the existing [WebGPU](webgpu-m15.md) or
[Vulkan](vulkan-m15.md) qualifier to run seven radial reveal cases on the shared
19×11 RGBA8 fixture. The test uses hard and feathered reveals at the center and
an off-center position, a feathered reveal from a corner, and exact endpoints.
The asymmetric source images and non-square viewport expose origin flips and
wrong normalization. The reveal measures distance in normalized image
coordinates and divides by the distance to the farthest corner; it does not
assume a centered origin or a radius measured in pixels.

Each qualifier compares every read-back channel against the existing CPU
renderer and preserves PNGs and a checksum receipt. WebGPU's `--gl-reference`
also checks against the existing OpenGL radial transition. Intermediate cases
allow at most one 8-bit code value of error per channel. Both endpoints must
preserve all original bytes, including RGB where alpha is zero. The receipt
records each center, feather, and progress. A regression replaces an off-center
result with a plausible centered one and requires it to be rejected.

This completes this parity increment for the three existing basic transition
styles: dissolve, directional wipe and radial reveal. It does not expose new
project options or make WebGPU or Vulkan a selectable production backend. This
generated fixture uses the existing renderer and does not need source audio
analysis, authored timeline changes, or other DanceFlow tools.
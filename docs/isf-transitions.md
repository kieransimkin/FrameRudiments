# Timed ISF transitions

Transition between independently pinned artwork or prepared footage using
[ISF's `startImage`, `endImage` and `progress` convention](https://docs.isf.video/ref_json).
[Watch eleven native transitions on the same cut](https://kieransimkin.github.io/FrameRudiments/isf-transitions/):
dissolve, diagonal shutter, prism iris, persistent echo ribbons, Scanline Tune,
Phosphor Sweep, Prismatic Smear, Magnetic Tear, Copper Mosaic, Honeycomb Glass
and Amber Zoom.
Prism Iris uses typed helpers for the hexagonal aperture and returns early
when the chromatic rim would not be visible. It also demonstrates a legacy
local precision hint, spare semicolon and local `distance` name, handled by the
[desktop adapter](isf-audio.md#desktop-directives-and-fixed-vertex-profiles).
Copper Mosaic sends a wave of bright copper seams across staggered glass
tiles. It demonstrates the restricted repeated-product macros used by the
unchanged upstream Mosaic transition. Honeycomb Glass carries the hue and
position of each glass cell through a checked local record.

Scanline Tune adds a blue-tinted band of TV static that rolls through the cut.
It uses qualified numeric helpers and a checked 3×3 neighbourhood sampled
with legacy float counters. Set `interference` from 0 to 1 (default 0.85)
to soften or remove the noise without changing the cut timing or its endpoints.

Phosphor Sweep carries a fading RGB afterimage behind the moving slit of light.
It uses a bounded, half-resolution persistent buffer and two vector forms of
the same clamping helper. The `trail` control ranges from 0 (no history) to 0.96
(default 0.86); both source endpoints stay exact.

Prismatic Smear uses a fixed 6 × 6 blur grid. The outgoing and incoming
plates shear in opposite directions, and `spread` controls the distance. The
two exact texture-forwarding helpers are inlined without changing the
number of samples or the cut endpoints.

Magnetic Tear offsets moving strips with split colour channels. Set
`strength` to zero for a clean dissolve or turn it up for tape-like
horizontal jumps. The first and last frames stay on the source plates.

Amber Zoom demonstrates the checked 41-tap radial reduction. It replaces
the loop counter with literal float values but preserves tap order, coordinate
arithmetic and weight arithmetic. Every sample and helper call is still
charged. The same profile accepts unchanged upstream CrossZoom with an explicit
`strength` control (for example, `0.35`).

Use a `sonic-visualiser` layer in `isf-audio` mode:

```json
{
  "id": "two-plates",
  "type": "sonic-visualiser",
  "mode": "isf-audio",
  "bounds": [0, 0, 1280, 720],
  "isf_audio": {
    "shader": {"path": "diagonal-shutter.fs", "sha256": "<shader SHA-256>"},
    "trusted_shader": true,
    "controls": {"softness": 0.025},
    "transition": {
      "start_image": {"file": {"path": "intro.png", "sha256": "<PNG SHA-256>"}},
      "end_image": {
        "footage": {
          "manifest": {"path": "outro/frames.json", "sha256": "<manifest SHA-256>"},
          "offset_seconds": 0,
          "edge": "hold"
        }
      },
      "start_seconds": 2,
      "duration_seconds": 1.5
    }
  }
}
```

The start and positive duration are measured from the beginning of the
selected source excerpt, not from zero in the original song or from when the
incoming plate first becomes visible. The window must fit within that excerpt.
The host supplies linear `progress` from 0 to 1, clamped outside the window;
it cannot be overridden under `controls`. All passes see the same progress
for a given source time. Shader authors should explicitly output their intended
endpoint images at 0 and 1; the runtime does not bypass a shader at the ends.

Either binding can be a still or a clip. Declare an extra image and bind it
via [named image inputs](isf-filters.md#bind-additional-declared-images) for a
matte, luma map or displacement map. Each clip uses its own native clock,
offset and edge policy. Both clocks start with the excerpt; the incoming clip
does not start playing only at the cut. Both bindings are evaluated throughout
the excerpt, so `edge: "error"` requires full coverage even while a plate is
not visible. Persistent targets use the same deterministic source-frame replay
as filters, including cold seeks and excerpt repeats. Samplers keep native
dimensions; use normalized texture coordinates for differently sized plates.

See [image sources and preparation](isf-filters.md) and
[trusted execution limits](isf-audio.md). Both image samplers are included in the
render’s texture-memory estimate. A shader without audio uses
`framerudiments[gpu]`; one declaring waveform or FFT additionally needs
`scope`. Run `python -m framerudiments.isf_catalogue examples/isf-transitions`
for static compatibility checks before reviewing and pinning sources. This
is a composited layer with explicit file bindings, not an automatic transition
between existing compositor layers or a replacement for the separate
[GL Transitions adapter](gl-transitions.md).

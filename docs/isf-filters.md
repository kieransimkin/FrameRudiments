# ISF image and footage filters

Trusted ISF generators can still draw from audio, and a reviewed ISF filter can
now sample a pinned `inputImage` texture. [Compare four footage treatments](https://kieransimkin.github.io/FrameRudiments/isf-filters/):
untreated footage, a stereo FFT-driven colour split, halftone, and a ten-pass
feedback prism. The original two-pass afterimage is still available. The halftone example builds its ink colour component by component. The four panels use the same prepared original animation and
an unchanged excerpt of *Star Lights Glow (Mystery Liquid Kick)*.

## Configure a still or a clip

Use the same `sonic-visualiser` layer and `isf-audio` mode as a generator.
A shader declaring `{"NAME":"inputImage","TYPE":"image"}` must also have
one explicit, pinned input:

```json
{
  "id": "print",
  "type": "sonic-visualiser",
  "mode": "isf-audio",
  "bounds": [80, 80, 1000, 760],
  "isf_audio": {
    "shader": {"path": "print-halftone.fs", "sha256": "<shader SHA-256>"},
    "trusted_shader": true,
    "controls": {"cells": 40},
    "input_image": {
      "file": {"path": "cover.png", "sha256": "<artwork SHA-256>"}
    }
  }
}
```

A still must be a single-frame RGB or RGBA PNG. To use a clip, first decode
it to a contiguous fixed-rate RGB PNG sequence, then pin the sequence with
`python -m framerudiments.sonic_club_footage frames --fps 24`. See
[prepared Club Lens footage](club-lens.md) for the frame manifest.
Replace the `file` binding above with:

```json
{
  "footage": {
    "manifest": {"path": "frames/frames.json", "sha256": "<manifest SHA-256>"},
    "offset_seconds": 0,
    "edge": "error"
  }
}
```

Both sources retain their native texture dimensions and orientation. In the
[ISF sampling convention](https://docs.isf.video/ref_functions.html),
`IMG_NORM_PIXEL` and `IMG_THIS_NORM_PIXEL` work across differing dimensions.
`IMG_PIXEL` and `IMG_THIS_PIXEL` use pixel coordinates; they do not implicitly
rescale between source and layer. The afterimage example uses read-only `gl_FragCoord` at each pass’s actual resolution.
The filter controls whether input alpha
is preserved in its output. The ordinary compositor places the returned RGBA
layer over the project background.

Footage follows elapsed time within the source excerpt, independent of the
export frame rate. `edge` supports `error` (coverage required), `hold`
(default), and `loop`. Persistent passes sample the correct prepared frame
at each historical step, including a cold seek. Excerpt repeats restart
both footage time and feedback. The input texture is limited to 2048 pixels
per side and 2,097,152 pixels total; it counts against the pass texture budget.

Install `framerudiments[gpu]` for a shader with no audio texture, or
`framerudiments[gpu,scope]` for waveform or FFT inputs. No live camera,
compositor-image auto-injection or imported textures are admitted.
Use [timed ISF transitions](isf-transitions.md) for an explicit pair of pinned images or clips. The local compatibility scanner reports whether a shader
needs a pinned input image:

```sh
python -m framerudiments.isf_catalogue examples/isf-filters
```

Every shader still needs review, explicit trust and an exact file hash.
The validator and catalogue are not a driver sandbox.

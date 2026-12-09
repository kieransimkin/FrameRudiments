# Trusted ISF audio generators

Render a **reviewed local** [ISF 2 audio generator](https://docs.isf.video/primer_chapter_8.html)
as a compositable layer. The [Signal Prism gallery](https://kieransimkin.github.io/FrameRudiments/isf-audio/)
renders the bundled shader with audio response on and off using the same
*Star Lights Glow (Mystery Liquid Kick)* excerpt. Install
`framerudiments[gpu,scope]` and use a working OpenGL 3.3 context.

```json
{
  "id": "prism",
  "type": "sonic-visualiser",
  "mode": "isf-audio",
  "bounds": [60, 60, 960, 960],
  "isf_audio": {
    "shader": {"path": "isf-audio-prism.fs", "sha256": "<full shader SHA-256>"},
    "trusted_shader": true,
    "controls": {"response": 1.0}
  }
}
```

Use an original, pinned two-channel source at its native sample rate. Audio
textures have two rows, left then right in ISF coordinates. A waveform samples
the most recent declared number of source samples in chronological order,
with zero at 0.5. The FFT uses a 2048-sample Hann window and linear frequency
bins, excluding Nyquist. Reduced texture widths pool each frequency interval
by peak amplitude; one waveform column, by contrast, represents one sample,
not RMS. At an excerpt start, the missing history is silent. The visual inputs
are taken before encoded output fades. No beat estimation or stem separation
is needed by the shader.

The host exposes `TIME` (source seconds relative to the excerpt),
`FRAMEINDEX` (source elapsed time at project FPS), `RENDERSIZE` and
`isf_FragNormCoord`. Excerpt repeats reset the source clock and PCM history.
It supports up to four `audio`/`audioFFT` inputs and up to 16 total declared
inputs, including fixed typed controls. Supply values for controls without
defaults. ISF `IMG_NORM_PIXEL`, `IMG_PIXEL`, `IMG_SIZE` and their two
current-coordinate helpers use only the declared audio textures.

**Trust boundary:** review every shader and pin the exact byte hash before
enabling it. The straight-line source validator is **not** a driver sandbox.
No downloaded or untrusted asset should be marked trusted. This first subset
accepts only a single pass, one `void main()`, a final `gl_FragColor` assignment,
initialized local values, and bounded expressions. No loops, imports,
persistent buffers, image inputs, additional functions or wall-clock variables
are supported. Shader files are limited to 64 KiB and targets to 2048 pixels on
either side and 2,097,152 pixels in total. Use separate renders for other GL
effects; this feature does not qualify cross-driver pixel parity. Native
layer-cache reuse is disabled for ISF pixels.

`framerudiments inspect-isf` still only reads the metadata.
The gallery runs a real desktop GL render on Mesa, checks the causal waveform
and FFT with known signals, verifies the output changes when only response is
enabled, and preserves the same decoded soundtrack across both aspect ratios.

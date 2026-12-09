# Phosphor Scope

A native, compositable XY oscilloscope drawn from the paired samples of the
pinned stereo master. This is neither the existing rudiment XY view nor Stereo
Silk's window-level summary. [Watch the gallery](https://kieransimkin.github.io/FrameRudiments/phosphor-scope/):
*Star Lights Glow (Mystery Liquid Kick)* in stereo and mono-fold view, plus
a known-phase reference tone.

Install the optional `framerudiments[scope]` extra. Use an original two-channel
file readable by libsndfile. The configured sample rate must match the source,
and the excerpt is limited to 192 kHz and 128 MiB of decoded stereo PCM.
Multiple scopes in one project share the read-only excerpt.

```json
{
  "type": "sonic-visualiser",
  "id": "scope",
  "mode": "phosphor-scope",
  "bounds": [80, 196, 1000, 1116],
  "palette": ["#73ffd2", "#4db9ef", "#78a6b2", "#d4ffef"],
  "scope": {
    "channels": "stereo",
    "window_ms": 24,
    "persistence_ms": 105,
    "gain": 1.45,
    "trace_width": 2,
    "grid": true
  }
}
```

- `stereo`: horizontal is left, vertical is right (positive is up).
- `mono-fold`: both axes use `(L + R) / 2`. The displayed trace collapses to a
  diagonal; it **does not** alter the encoded soundtrack.
- `mid-side`: horizontal is `(L + R) / 2`, vertical is `(L - R) / 2`.
- The 5–40 ms active window ends just before the current source sample.
  Set persistence to 0–240 ms to retain earlier, fading strokes. No sample is
  borrowed from before the excerpt, after the current sample, or from the
  previous repeat. Source PCM is shown before output fades.
- Gain is fixed (0.125–12) rather than normalised per frame. The beam clips
  at the square display limits; receipts count clamped pairs. Trace width
  is 1–8 pixels on the phosphor raster, which is capped at 1024 pixels per side.
  Turn the grid off for transparent compositing over footage.

Frame reports include the exclusive-end sample range and active sample count.
The scope evidence contains the decoded excerpt hash and input provenance.
The gallery uses the pinned StemLab demo master; no separated stems or
frequency summaries are needed. It tests exact sample positioning and compares
the encoded soundtrack across aspect ratios. In the reference video, the
same-frequency left/right tones show positive diagonal, negative diagonal and
circle. Out-of-order renders and excerpt repeats are tested separately.

```sh
python integration/qualify_phosphor_scope.py --output scope-gallery
```

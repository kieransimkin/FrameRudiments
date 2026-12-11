# Living Ink

A source-timed Gray–Scott reaction–diffusion layer. A selected peak plants ink;
the two simulated concentrations then interact and diffuse, so the pattern keeps
moving after the hit rather than fading out like a particle. Use
`framerudiments[materials]` for the optional NumPy renderer.

The [gallery](https://kieransimkin.github.io/FrameRudiments/living-ink/) compares
coral and marble treatments of the same low-band peaks from the pinned StemLab
demo *Star Lights Glow (Mystery Liquid Kick)*. The two panels plant the same
seeds at the same positions and times. The gallery uses a filtered master
recording, not an isolated drum stem. The original stereo soundtrack plays
in both independently rendered aspect ratios.

```json
{
  "type": "sonic-visualiser",
  "id": "liquid",
  "mode": "living-ink",
  "bounds": [0, 0, 1080, 1080],
  "seed": 145,
  "palette": ["#251c3d", "#963b79", "#ff8c67", "#fff0bb"],
  "peaks": [
    {"name": "Kick", "axis": "low_peak", "threshold": 0.72,
     "minimum_gap_seconds": 0.46,
     "file": {"path": "stemlab.json", "sha256": "<recording hash>"}}
  ],
  "living_ink": {
    "preset": "coral",
    "peak_lanes": ["Kick"],
    "resolution": 160,
    "radius": 6,
    "seed_gain": 1,
    "relief": 0.65
  }
}
```

- Select `coral` or `marble`. Optional `feed` (0.018–0.075) and `kill`
  (0.037–0.075) override the preset. Changes affect how the pattern grows,
  not when a peak is detected.
- `resolution` (64–256) sets the longest side of the simulation, independent
  of output resolution. The short side is at least 24 cells. The mesh wraps
  at its edges. `radius` (2–12 cells), `seed_gain` (0–2) and `relief` (0–1)
  shape seed size/strength and visual shading. Empty/zero seeds produce a
  transparent layer. `peak_lanes` defaults to all configured peaks.
- Optional `band_drive` accepts `feed` and/or `kill`, each a three-element
  low/mid/high weight list (−0.012 to 0.012). Nonzero weights require the
  layer's usual pinned `spectrum` recording. This changes existing growth at
  the simulation clock without inventing peaks or altering audio.
- Steps run at 360 Hz in **source** time. Each selected peak retains its
  recording timestamp and is applied at the first simulation step on or after
  it, at most ~2.8 ms later. Up to eight seeds may be planted on one step.
  Excerpts are bounded to ten minutes; replays reset at the excerpt start.
  Bounded in-memory checkpoints accelerate backward seeks; a cold seek
  reconstructs from the source start. The result does not depend on render FPS,
  render order or the time spent previewing a prior frame.

The gallery records source hashes, peak/activation pairs, and sample
concentration/coverage reports. Tests check physical-grid bounds, unchanged
seed positions between treatments, growth without new events, and identical
pixels after seeking and repeating. See [Karl Sims’s visual explanation of the
Gray–Scott model](https://www.karlsims.com/rd.html) for background.

```sh
python integration/qualify_living_ink.py --output living-ink-gallery
```

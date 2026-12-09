# Music-reactive fluid visualisers

For glass droplets, fountains, mergers and splash contacts on the beat, see [beat-synced droplets](beat-synced-droplets.md).

Four transparent [sonic visualiser layers](sonic-visualisers.md) use saved StemLab
signals, without reanalysing the soundtrack at render time:

| Mode | Motion | Required input |
| --- | --- | --- |
| `ripple-pool` | Every peak sends a signed wave packet across a shaded water surface. Packets reinforce or cancel where they meet. | Peak tracks; spectrum optional |
| `droplet-crowns` | Peaks release falling droplets. Each reaches the surface after a chosen fall time, then raises a crown and scatters small beads. | Peak tracks; spectrum optional |
| `ink-eddies` | Peaks inject pigment that curves, expands and dissipates. Several coloured plumes can coexist. | Peak tracks; spectrum optional |
| `laminar-currents` | Fine parallel lines form a continuous flow. Band energy bends that flow and optional peaks disturb it. | Master spectrum; peak tracks optional |

These effects paint fluid-like motion. They are not fluid simulations or the
existing [refractive rain warp](raindrop-ripples.md), which distorts an image
the user supplies. The bounded analytical motions are computed from source
time and the current saved inputs, so seeking and excerpt repeats don't carry
a pool or a flow state from the previous frame. The pool shades a bounded
signed field; ink retains the 12 strongest visible plumes and currents use
up to four disturbances for a readable image.

```json
{
  "id": "drops",
  "type": "sonic-visualiser",
  "mode": "droplet-crowns",
  "bounds": [0, 0, 1920, 1080],
  "peaks": [
    {
      "name": "Kick",
      "axis": "kick_peak",
      "file": {"path": "music-analysis.json", "sha256": "<recording hash>"},
      "threshold": 0.3
    }
  ],
  "lifetime_seconds": 1.2,
  "fluid": {"speed": 1.0, "damping": 1.0, "spread": 1.0, "drop_seconds": 0.22}
}
```

- **Speed** (0.25–3) controls wave propagation, flow speed or motion after impact.
- **Damping** (0.2–4) controls how quickly motion or injected detail fades.
- **Spread** (0.25–2) controls spatial reach.
- **Drop seconds** (0.06–0.7, drops only) is measured in source seconds after
  the hit and must be shorter than the hit lifetime. It changes splash timing,
  not the recorded hit. A drop does not appear before its triggering peak.
- The shared `palette`, `seed`, `opacity`, `lifetime_seconds`, source pins
  and peak threshold/gap controls work as in the original sonic views.

The [fluid gallery](https://kieransimkin.github.io/FrameRudiments/fluid-visualisers/)
compares all four on the same 60 fps **Arcadians** excerpt from StemLab’s
bundled demo. Its peak inputs are filtered and full-mix master audio, not
separated instrument stems. Run
`python integration/qualify_fluid_visualisers.py --output fluid-proof` with
the gallery workflow’s pinned StemLab version and FFmpeg.

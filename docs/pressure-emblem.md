# Pressure Emblem

A release-art visualiser built around a fixed, legible silhouette. Low-band
energy breathes along the rim, selected saved peaks send out short pressure
waves, and high-band energy lights small details. A matching source cue can
open the surrounding star field or tighten the whole look without moving
the mark. The artwork, soundtrack and actual peak times are never retimed.

```json
{
  "id": "release-mark",
  "mode": "pressure-emblem",
  "type": "sonic-visualiser",
  "bounds": [0, 0, 1920, 1080],
  "spectrum": {"file": {"path": "analysis.json", "sha256": "<analysis hash>"}},
  "peaks": [{
    "name": "Kick", "axis": "kick_peak",
    "file": {"path": "analysis.json", "sha256": "<analysis hash>"}
  }],
  "emblem": {
    "asset": {"path": "emblem.png", "sha256": "<image hash>"},
    "scale": 0.48, "position": [0.5, 0.5], "reactive": true,
    "kick_lanes": ["Kick"], "beat": {"subdivision_beats": 1, "release": 0.18}
  },
  "stage_track": {
    "default": {"rim": 0.55, "field": 0.25, "spread": 0.8, "pressure": 0.55},
    "cues": {
      "Build": {"transition_seconds": 0.55, "state": {"field": 0.7}},
      "Drop": {"transition_seconds": 0.28, "state": {"field": 1.6, "spread": 1.55}}
    }
  }
}
```

Use a static pinned PNG or WebP. Transparent artwork gives the rim a
silhouette to follow; opaque artwork treats the full image as its shape.
The mark's longest dimension is `scale` times the viewport's shorter
dimension. Its centre must stay inside a protected normalized margin. The
size and position are independent of the spectrum, beat and cue settings.
That keeps the hero shape stable through both wide and portrait layouts.

Use the [existing saved-spectrum and peak inputs](sonic-visualisers.md).
The project beat clock sets a separate pulse for accents; it does not
change which timestamps trigger the measured peak waves. Named
`kick_lanes` select the peaks that produce echoes. Passing `[]`
disables the echoes without disabling spectrum or beat reactivity.
Set `reactive: false` for an A/B: it zeroes the spectrum, peak and beat
drives, while retaining the artwork, soundtrack and authored scene track.

## Source cue scene track

Map cue labels from the project's pinned LRC or CUE file to scene states.
Unmapped labels don't change the look. Each state extends the default,
not the preceding target. Numeric settings blend smoothly from their
current value over `transition_seconds` (0–8). If another cue arrives
before a transition finishes, it starts from that intermediate state
without a jump. The stage label changes at the exact source timestamp,
not a video frame rounded in advance. Source repeats and cold seeks
reconstruct the same state.

`rim`, `field`, `spread` and `pressure` range from 0 to 2.
They control the distinct local rim enhancement, surrounding field
density, field expansion, and pressure-echo strength. The renderer
does not pulse the full background or flash the artwork.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/pressure-emblem/)
uses released StemLab analysis of the pinned *Star Lights Glow*
(Mystery Liquid Kick) demo master, an original star emblem, and
authored Build/Drop cues. It compares widescreen, portrait and
reactivity off without using any UKF artwork.

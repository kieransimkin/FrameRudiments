# Beat-synced droplets

Set `drop_timing` on any of the four droplet modes in a
[`sonic-visualiser` layer](sonic-fluid-visualisers.md):

| Mode | Motion |
| --- | --- |
| `droplet-crowns` | Falling water hits a pool, throws up a crown and scatters small beads. |
| `droplet-glass` | Drops strike a pane, catch highlights and leave trails. |
| `droplet-fountain` | Water rises in arcs and splashes back into its catch. |
| `droplet-merger` | Falling drops join a viscous pool, stretching and rebounding at contact. |

```json
{
  "id": "beat-drops",
  "type": "sonic-visualiser",
  "mode": "droplet-fountain",
  "bounds": [0, 0, 1920, 1080],
  "lifetime_seconds": 1.0,
  "fluid": {"drop_seconds": 0.22, "spread": 1.1},
  "drop_timing": {
    "mode": "beat-impact",
    "grid": {"subdivision": 2, "swing": 0.14, "accents": [1, 0.55, 0.8, 0]},
    "lanes": ["Left", "Centre", "Right"]
  }
}
```

- **`beat-impact`** calculates the exact contact time from the project beat
  clock and starts the flight `drop_seconds` earlier. This is an offline
  visual lead, not early audio. At an excerpt boundary you can see an
  already airborne drop or a splash; the pre-excerpt part isn't rendered.
- **`beat-launch`** starts the drop on the beat. Contact follows after the
  configured flight, so don't use this mode for on-beat splashes.
- **`peak-to-beat`** selects actual peaks from the existing `peaks` tracks
  and places their contacts on an eligible beat cell. Set `snap` to
  `nearest` (earlier on a tie), `previous`, or `next`. A peak outside
  `window_beats` (0–2, default half a grid cell) is ignored. The strongest
  peak per lane/cell wins; frame reports keep the original peak timestamp.
  This too is offline scheduling: flight or contact can precede the raw peak.
- **`peak-launch`** is unchanged by default. The measured peak launches a
  drop, which lands after its flight. Existing projects need no edits.

The beat modes use the project's fixed BPM, saved beat grid or variable
StemLab beat timeline. `grid` shares the native particle grid's
`every_beats`, `subdivision`, `phase_beats`, `swing` and `accents`.
A zero accent skips a cell. Periodic modes cycle the 1–8 named `lanes`;
peak modes retain the source channels instead. A timing choice changes the
gesture, never the audio, beat grid or StemLab peak recording.

To vary drop size on the beat, supply a pinned master `spectrum` and set
`spectrum_mix` to 0–1. It blends the configured accent (and raw peak strength
in peak modes) with the normalized band activity at the timing anchor. Lanes
cycle through low, mid and high bands. A setting of 1 makes silent bands
suppress their drops. Flight time and contact time are independent of strength.

The frame ledger records launch, impact, original peak (if any) and beat
coordinate. At a non-frame-aligned beat, the impact becomes visible on the
first scene sample at or after contact. Normal temporal supersampling can
blend samples around that boundary; it doesn't shift the scheduled impact.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/beat-droplets/)
compares the four effects at 60 fps on one *Arcadians* excerpt with estimated
phase. Use `python integration/qualify_beat_droplets.py --output beat-drops-proof`
with the gallery's pinned StemLab environment and FFmpeg.

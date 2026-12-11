# Peak- and spectrum-driven visualisers

For a full-song comparison of recurring harmony and rhythm, see [Song Echo Map](song-echo-map.md).

For an audio-driven trail that follows actual image motion, see [Motion Paint](motion-paint.md).

For a reaction–diffusion layer that continues growing between peaks, see [Living Ink](living-ink.md).

For a true sample-by-sample stereo trace rather than saved band or motion summaries, see [Phosphor Scope](phosphor-scope.md).

For a footage pass with beat-timed light and protected regions, see [Club Lens](club-lens.md).

For authored patchbay routes and peak-driven signal pulses, see [Circuit Atlas](circuit-atlas.md).

For a responsive depth tunnel with a true motion hold, see [Infinity Shutters](infinity-shutters.md).

For a release artwork preset with authored scene changes, see [Pressure Emblem](pressure-emblem.md).

To compare calibrated frequency profiles across sections, see [Spectral Fingerprints](spectral-fingerprints.md).

To compare actual audio onset timing with the beat grid, see [Peak Phase Compass](peak-phase-compass.md).

For an entire-song overview with exact cue boundaries, see [Section Energy Map](section-energy-map.md).

For exact cross-lane onset timing, see [Stem Conversation](stem-conversation.md).

See also [Standing-Wave Sand, Stereo Silk, Spectral Tides and Stem Weather Map](sonic-mix-visualisers.md).

For ripple interference, drops, ink and currents, see the [fluid modes](sonic-fluid-visualisers.md).

A `sonic-visualiser` layer paints into its own transparent viewport. It reads
pinned, saved StemLab recordings on the original source clock. It does not
compute an FFT while rendering, quantize hit times, separate stems, or change
the soundtrack. Seeking and repeating an excerpt reconstruct the same frame
from source time rather than replaying previous video frames.

| `mode` | What the sound changes |
| --- | --- |
| `spectral-caustics` | Low, mid and high bands bend, braid and sharpen light ribbons. The first configured peak track can snap them into focus. |
| `frequency-weather` | Bass drives low clouds, mids build rising plumes and highs break up their edges. Peaks open holes through the weather. |
| `band-braid` | Each band owns a coloured strand. Energy changes its width and which strand crosses in front. |
| `stem-relay` | Up to eight independently named peak tracks send pulses to a meeting point. Peaks on different tracks that arrive within the rendezvous window create a shared flash. |
| `transient-shadow-theatre` | Each peak stamps a distinct silhouette. Age displaces the stamp, so close hits can leave separate traces; strength scales it. |
| `resonant-glass` | Peaks strike separate panes. The matching band's current energy shapes how strongly and how long the glass rings. |

## Example

```json
{
  "id": "glass", "type": "sonic-visualiser", "mode": "resonant-glass",
  "bounds": [0, 0, 1920, 1080],
  "spectrum": {
    "file": {"path": "master-fourier.json", "sha256": "<recording file hash>"},
    "bands": [[35, 180], [180, 1500], [1500, 9000]],
    "gain": 1.4
  },
  "peaks": [
    {
      "name": "Bass", "axis": "bass_peak", "threshold": 0.22,
      "file": {"path": "bass-analysis.json", "sha256": "<recording file hash>"},
      "source_sha256": "<bass stem audio hash from the recording>",
      "source_offset_seconds": 0.0,
      "minimum_gap_seconds": 0.025
    }
  ],
  "lifetime_seconds": 0.65,
  "palette": ["#55e4cd", "#b49aff", "#ffab75", "#70bbff"],
  "seed": 12,
  "opacity": 1.0
}
```

- **Spectrum:** required for Caustics, Weather, Braid and Glass. Use exactly
  three non-overlapping low/mid/high Hz ranges ascending against the project
  master’s Fourier recording. Overlapping recorded band contributions are
  weighted by covered Hz and RMS-reduced in normalized envelope units, not dB.
  Silent axes do not drive the colours or geometry. `gain` is 0.01–8.
- **Peaks:** required for Relay, Shadows and Glass, and optional otherwise.
  Select 1–8 unique named channels from rectified bipolar StemLab peak,
  average, moving-average or Fourier recordings. The layer takes the first
  native sample of each local-maximum plateau above `threshold` (0.001–1)
  with its original sampled timestamp. `minimum_gap_seconds` (0–2) gives
  the earliest retained hit precedence. Close flams require both a small
  enough gap and enough native samples to resolve the two maxima.
- **Identity and time:** spectrum axes must reference the project's master
  audio hash. Peak axes default to that same hash unless an explicit stem
  `source_sha256` is supplied. Use a separately aligned recording for each
  actual stem; a positive `source_offset_seconds` delays events by that
  amount on the master (±30 s). This is an authored alignment, not a
  verification that the donor stem was separated from that master. Recordings
  must cover the project excerpt. No hits before the excerpt bleed into a
  repeat. Peak scans are bounded to 262,144 native pips per axis; at most 96
  recent hits are rendered per frame, with omissions reported.
- **Look:** `lifetime_seconds` is 0.1–3. For Relay, set `travel_seconds`
  (0.05–0.8, shorter than lifetime) and `rendezvous_seconds` (0–0.12).
  Supply 4–8 CSS colours, an optional integer seed and an opacity from 0 to 1.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/sonic-visualisers/)
renders all six on one 60 fps comparison using the same short **Arcadians**
excerpt from StemLab's bundled examples. The peak tracks in that demo are
low/mid/high filtered master audio and full mix, **not** isolated
instrument stems. The gallery's evidence JSON records the source and analysis
hashes, observed hit times, pixel differences, deterministic seek and decoded
video cadence.

Run `python integration/qualify_sonic_visualisers.py --output sonic-proof`
with the gallery workflow's pinned StemLab version and FFmpeg. Pass
`--master PATH` to use a byte-identical local StemLab example master.

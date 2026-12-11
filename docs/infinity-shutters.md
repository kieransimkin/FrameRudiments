# Infinity Shutters

A receding tunnel of polygonal apertures. Low-band energy opens the
aperture, selected transient peaks twist the frames, and high-band energy
and the project beat add localized highlights. Timed section cues can
build speed, hold the whole tunnel still, and release it on the drop.

```json
{
  "id": "tunnel",
  "type": "sonic-visualiser",
  "mode": "infinity-shutters",
  "bounds": [0, 0, 1920, 1080],
  "spectrum": {"file": {"path": "master-analysis.json", "sha256": "<file hash>"}},
  "peaks": [
    {
      "name": "Drums",
      "axis": "drum_peak",
      "file": {"path": "drum-analysis.json", "sha256": "<file hash>"},
      "source_sha256": "<aligned drum stem audio hash>"
    }
  ],
  "shutters": {
    "sides": 6, "layers": 15, "position": [0.5, 0.5],
    "twist_lanes": ["Drums"], "beat": {"subdivision_beats": 1, "release": 0.18}
  },
  "stage_track": {
    "cues": {
      "Breakdown": {"transition_seconds": 0.18, "state": {"travel": 0, "response": 0}},
      "Drop": {"transition_seconds": 0.30, "state": {"travel": 1.5, "aperture": 0.66}}
    }
  }
}
```

## Clock and inputs

The [scene track](pressure-emblem.md#source-cue-scene-track) uses exact
source cue times. Camera position is the integral of the blended travel
rate, not the number of frames rendered so far. A hold reached with
both `travel: 0` and `response: 0` is a true pixel hold: new drum
and spectrum events do not move or relight it. Playback, scrubbing
and repeated excerpts reconstruct the same position.

- `travel` (0–4, default 0.65) is forward movement in tunnel layers per
  source second. `aperture` (0.10–0.85) sets the base opening;
  `twist` (−1.5–1.5) sets the base torsion. `haze` (0–0.9) and
  `response` (0–1) control depth fog and the audio contribution.
- `sides` (3–12) and `layers` (5–30) set geometry. Set `reactive: false`
  to keep cue and camera motion but remove audio-driven changes.
- The spectrum is pinned to the master. To drive the twist with drums,
  save a peak axis from a time-aligned **StemLab drum stem**, pin its
  independent audio hash in `source_sha256`, and select its name in
  `twist_lanes`. FrameRudiments consumes that recording without separating
  stems or replacing the master soundtrack. A correctly labelled filtered
  master peak track is an alternative when no separated stem is available.

The [CI gallery](https://kieransimkin.github.io/FrameRudiments/infinity-shutters/)
compares native widescreen and portrait on the same *Star Lights Glow*
excerpt. The portable build uses filtered master peaks, estimated beat
phase and authored demonstration cues. The verifier checks a bit-identical
hold, resumed movement, arbitrary seeks and matching audio.

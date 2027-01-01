# Motion and peak inputs for audio-reactive effects

Clip optics retain their existing ordered native effect-graph execution.
Their existing `audio_drive` control binding now also accepts
`clock: "motion"` with any existing native DanceRudiments motion source:
named movement, table, recording, match, composite, beat envelope, analysis,
or the two peak signals below. The selected named or numeric axis maps its
bipolar value to the existing endpoint, input-range and response-power
controls. The selected motion's source/continuous clock remains authoritative.
The existing `clock: "programme"` audio-graph RMS/peak and pinned StemLab
analysis bindings are unchanged.

Example: a native figure-eight axis drives blur instead of microphone level:

```json
{
  "optic": "pulse_blur",
  "optic_amount": 0,
  "audio_drive": {
    "clock": "motion",
    "motion": {"kind": "named", "pattern": "figure_eight"},
    "axis": "x",
    "channels": {"optic_amount": [0, 0.8]}
  }
}
```

For authored musical peak positions, use `peak-envelope`. Peaks can be
expressed in beats, ticks or pips, with optional strength from 0 to 1:

```json
{
  "kind": "peak-envelope",
  "repeat_clock": "continuous",
  "events": [
    {"at": {"beats": "1/2"}, "strength": 1},
    {"at": {"ticks": 16}, "strength": 0.7},
    {"at": {"pips": 96}}
  ],
  "hold": {"pips": 4},
  "release": {"beats": "1/4"}
}
```

For peaks **derived from the actual native motion samples**, use
`motion-peaks`. It reads native integer-pip samples (recordings keep
their own BPM/origin), uses positive, negative or absolute axis peaks,
and confirms a peak on the falling edge, never looking ahead into the
recording. Flat tops are counted once if preceded by a genuine rise.
The chosen hold/release are musical durations; narrow peaks do not
depend on video frame rate or prior render history.

```json
{
  "kind": "motion-peaks",
  "motion": {"kind": "named", "pattern": "circle"},
  "axis": "x",
  "polarity": "absolute",
  "threshold": 0.25,
  "hold": {"ticks": 1},
  "release": {"beats": "1/4"}
}
```

Both peak sources expose the named axis `peak`. They can drive any
existing `effect_graph_controls` binding as well as clip optical drivers,
parameter modulation and rudiment layers. For audio graph band displays,
the motion can be substituted directly in the rudiment layer when the
desired input is a DanceRudiments gesture or peak sequence rather than
measured frequency-band RMS. This is a different data source, not a
claim of Fourier analysis. Explicit audio graph peak ports and captured
audio analysis remain available independently.
